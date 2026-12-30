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
from app.pipeline.review import ReviewError, apply_review_decisions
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
    return await _apply_choice(thread_id, body, surface, run, db)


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
    answer_message, resume_run = _new_answer(thread_id, ", ".join(labels))
    run.status = RunStatus.COMPLETED
    db.add_all([answer_message, resume_run,
                _choice_action(body, thread_id, surface, selected, labels, resume_run.id)])
    return _Resume(resume_run.id, "The user selected: " + ", ".join(labels), answer_message.id)


async def _apply_review(thread_id: str, body: ActionBody, surface: A2uiSurface,
                        run: AgentRun, db) -> _Resume:
    decisions = _validate_review(surface, body)
    labels = _decision_labels(surface, decisions)
    await _claim(db, surface, labels)
    summary = await _write_back(surface, decisions)
    answer_message, resume_run = _new_answer(thread_id, summary)
    run.status = RunStatus.COMPLETED
    db.add_all([answer_message, resume_run,
                _review_action(body, thread_id, surface, decisions, resume_run.id)])
    return _Resume(resume_run.id, f"{summary} Continue the runbook.", answer_message.id)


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


def _choice_action(body: ActionBody, thread_id: str, surface: A2uiSurface,
                   selected: list[str], labels: list[str], resume_run_id: str) -> Action:
    return _action_row(body, thread_id, surface, resume_run_id,
                       {"selected": selected, "labels": labels})


def _review_action(body: ActionBody, thread_id: str, surface: A2uiSurface,
                   decisions: dict[str, str], resume_run_id: str) -> Action:
    return _action_row(body, thread_id, surface, resume_run_id, {"decisions": decisions})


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