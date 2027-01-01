import json
from dataclasses import dataclass
from pathlib import Path

from pydantic import BaseModel
from sqlalchemy import update
from sqlalchemy.exc import IntegrityError

from app.core.config import settings
from app.db.database import SessionLocal
from app.db.models import (
    Action,
    A2uiSurface,
    AgentRun,
    Message,
    RunStatus,
    SurfaceKind,
    SurfaceStatus,
    new_id,
)
from app.pipeline.manipulation import ProposalError, apply_proposal
from app.pipeline.review import ReviewError, apply_review_decisions
from app.pipeline.scripts import write_atomic
from app.protocols.a2ui.validator import (
    ActionRejected,
    resolve_labels,
    validate_choice_action,
    validate_review_action,
)
from app.services.run_service import execute_run, spawn_run


class ActionBody(BaseModel):
    action_id: str
    surface_id: str
    action: dict


class ActionOutcome(BaseModel):
    duplicate: bool
    run_id: str | None
    thread_id: str
    events_url: str | None


@dataclass
class _Resume:
    run_id: str
    text: str
    message_id: str


async def submit_action(thread_id: str, body: ActionBody) -> ActionOutcome:
    async with SessionLocal() as db:
        existing = await db.get(Action, body.action_id)
        if existing is not None:
            return _duplicate(thread_id, existing)
        surface, run = await _load_claimable(db, body, thread_id)
        resume = await _apply(surface, run, thread_id, body, db)
        try:
            await db.commit()
        except IntegrityError:
            await db.rollback()
            existing = await db.get(Action, body.action_id)
            if existing is None:
                raise
            return _duplicate(thread_id, existing)
    spawn_run(execute_run(resume.run_id, thread_id, resume.text, resume.message_id))
    return ActionOutcome(
        duplicate=False,
        run_id=resume.run_id,
        thread_id=thread_id,
        events_url=_events_url(resume.run_id),
    )


async def _apply(surface, run, thread_id, body, db) -> _Resume:
    if surface.kind == SurfaceKind.REVIEW:
        return await _apply_review(thread_id, body, surface, run, db)
    if surface.kind == SurfaceKind.MANIPULATION:
        return await _apply_proposal(thread_id, body, surface, run, db)
    return await _apply_choice(thread_id, body, surface, run, db)


async def _apply_proposal(thread_id: str, body: ActionBody, surface: A2uiSurface,
                          run: AgentRun, db) -> _Resume:
    selected = _validate_choice(surface, body)
    if len(selected) != 1:
        raise ActionInvalid("a proposal card takes exactly one decision")
    await _claim(db, surface, resolve_labels(surface, selected))
    summary = await _settle_proposal(surface, selected[0])
    return _finish(thread_id, body, surface, run, db, summary,
                   f"{summary} The run stays COMPLETED; tell the user the outcome and stop.",
                   {"selected": selected})


async def _settle_proposal(surface: A2uiSurface, decision: str) -> str:
    try:
        return await apply_proposal(_run_dir_of(surface), _proposal_id_of(surface), decision)
    except ProposalError as exc:
        raise ActionInvalid(str(exc)) from exc


def _proposal_id_of(surface: A2uiSurface) -> str:
    items = surface.items or []
    if len(items) == 1 and isinstance(items[0], dict) and items[0].get("proposal_id"):
        return str(items[0]["proposal_id"])
    raise ActionInvalid("manipulation surface carries no proposal binding")


async def _load_claimable(db, body: ActionBody, thread_id: str) -> tuple[A2uiSurface, AgentRun]:
    surface = await db.get(A2uiSurface, body.surface_id)
    if surface is None:
        raise SurfaceNotFound(f"surface {body.surface_id} not found")
    run = await db.get(AgentRun, surface.run_id)
    if run is None or run.thread_id != thread_id:
        raise SurfaceNotFound(f"surface {body.surface_id} does not belong to thread {thread_id}")
    return surface, run


async def _apply_choice(thread_id: str, body: ActionBody, surface: A2uiSurface,
                        run: AgentRun, db) -> _Resume:
    selected = _validate_choice(surface, body)
    labels = resolve_labels(surface, selected)
    await _claim(db, surface, labels)
    text, record = _choice_resume(surface, labels)
    if record:
        _record_pipeline_decision(surface, labels)
    return _finish(thread_id, body, surface, run, db, ", ".join(labels), text,
                   {"selected": selected, "labels": labels})


def _record_pipeline_decision(surface: A2uiSurface, labels: list[str]) -> None:
    decision = _run_dir_of(surface) / "review" / "needs-review-decision.json"
    write_atomic(decision, json.dumps({"choice": ", ".join(labels)}, ensure_ascii=False))


def _choice_resume(surface: A2uiSurface, labels: list[str]) -> tuple[str, bool]:
    if not surface.pipeline_run_id:
        return "The user selected: " + ", ".join(labels), False
    if _manifest_state(surface) != "NEEDS_REVIEW":
        return (f"The user chose: {', '.join(labels)} for "
                f"{surface.pipeline_run_id}. Continue the runbook."), False
    return (f"Review decision recorded for {surface.pipeline_run_id}. "
            "Call record_review_decision."), True


def _manifest_state(surface: A2uiSurface) -> str:
    path = _run_dir_of(surface) / "manifest.json"
    return json.loads(path.read_text(encoding="utf-8"))["status"]


async def _apply_review(thread_id: str, body: ActionBody, surface: A2uiSurface,
                        run: AgentRun, db) -> _Resume:
    decisions = _validate_review(surface, body)
    await _claim(db, surface, _decision_labels(surface, decisions))
    summary = await _write_back(surface, decisions)
    return _finish(thread_id, body, surface, run, db, summary,
                   f"{summary} Continue the runbook.", {"decisions": decisions})


def _finish(thread_id: str, body: ActionBody, surface: A2uiSurface, run: AgentRun, db,
            message_content: str, resume_text: str, extra: dict) -> _Resume:
    answer_message, resume_run = _new_answer(thread_id, message_content)
    run.status = RunStatus.COMPLETED
    db.add_all([answer_message, resume_run,
                _action_row(body, thread_id, surface, resume_run.id, extra)])
    return _Resume(resume_run.id, resume_text, answer_message.id)


async def _write_back(surface: A2uiSurface, decisions: dict[str, str]) -> str:
    try:
        return await apply_review_decisions(_run_dir_of(surface), decisions)
    except ReviewError as exc:
        raise ApprovalFailed(str(exc)) from exc


def _run_dir_of(surface: A2uiSurface) -> Path:
    if not surface.pipeline_run_id:
        raise ActionInvalid("review surface has no pipeline_run_id")
    return settings.runs_dir / surface.pipeline_run_id


def _decision_labels(surface: A2uiSurface, decisions: dict[str, str]) -> list[str]:
    return [f"{item['item_id']} {q['question_id']}: {decisions[q['question_id']]}"
            for item in (surface.items or [])
            for q in item["questions"]]


async def _claim(db, surface: A2uiSurface, labels: list[str]) -> None:
    claim = await db.execute(
        update(A2uiSurface)
        .where(A2uiSurface.id == surface.id,
               A2uiSurface.status == SurfaceStatus.AWAITING_INPUT)
        .values(status=SurfaceStatus.ANSWERED, answer_labels=labels)
    )
    if claim.rowcount == 0:
        raise SurfaceNotAwaiting(f"surface {surface.id} is not awaiting input")


def _new_answer(thread_id: str, content: str) -> tuple[Message, AgentRun]:
    return (Message(id=new_id(), thread_id=thread_id, role="user", content=content),
            AgentRun(id=new_id(), thread_id=thread_id, status=RunStatus.RUNNING))


def _action_row(body: ActionBody, thread_id: str, surface: A2uiSurface,
                resume_run_id: str, extra: dict) -> Action:
    return Action(
        id=body.action_id,
        thread_id=thread_id,
        run_id=surface.run_id,
        surface_id=surface.id,
        action_name=body.action["name"],
        payload={"context": body.action.get("context"), "resume_run_id": resume_run_id, **extra},
        status="processed",
    )


def _validate_choice(surface: A2uiSurface, body: ActionBody) -> list[str]:
    try:
        return validate_choice_action(surface, body.action)
    except ActionRejected as exc:
        raise ActionInvalid(str(exc)) from exc


def _validate_review(surface: A2uiSurface, body: ActionBody) -> dict[str, str]:
    try:
        return validate_review_action(surface, body.action)
    except ActionRejected as exc:
        raise ActionInvalid(str(exc)) from exc


def _duplicate(thread_id: str, existing: Action) -> ActionOutcome:
    run_id = existing.payload.get("resume_run_id")
    return ActionOutcome(
        duplicate=True, run_id=run_id, thread_id=thread_id, events_url=_events_url(run_id)
    )


def _events_url(run_id: str | None) -> str | None:
    return None if run_id is None else f"/api/runs/{run_id}/events"


class ActionError(Exception):
    status_code = 400

    def __init__(self, detail: str) -> None:
        super().__init__(detail)
        self.detail = detail


class SurfaceNotFound(ActionError):
    status_code = 404


class SurfaceNotAwaiting(ActionError):
    status_code = 409


class ActionInvalid(ActionError):
    status_code = 422


class ApprovalFailed(ActionError):
    status_code = 500