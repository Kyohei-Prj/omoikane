import asyncio

from pydantic import BaseModel
from sqlalchemy import update
from sqlalchemy.exc import IntegrityError

from app.db.database import SessionLocal
from app.db.models import Action, A2uiSurface, AgentRun, Message, RunStatus, SurfaceStatus, new_id
from app.protocols.a2ui.validator import ActionRejected, resolve_labels, validate_choice_action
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


async def submit_action(thread_id: str, body: ActionBody) -> ActionOutcome:
    async with SessionLocal() as db:
        existing = await db.get(Action, body.action_id)
        if existing is not None:
            run_id = existing.payload.get("resume_run_id")
            return ActionOutcome(duplicate=True, run_id=run_id, thread_id=thread_id, events_url=_events_url(run_id))

        surface = await db.get(A2uiSurface, body.surface_id)
        if surface is None:
            raise SurfaceNotFound(f"surface {body.surface_id} not found")
        run = await db.get(AgentRun, surface.run_id)
        if run is None or run.thread_id != thread_id:
            raise SurfaceNotFound(f"surface {body.surface_id} does not belong to thread {thread_id}")

        selected = _validate(surface, body)
        labels = resolve_labels(surface, selected)
        answer_text = "The user selected: " + ", ".join(labels)

        claim = await db.execute(
            update(A2uiSurface)
            .where(A2uiSurface.id == surface.id, A2uiSurface.status == SurfaceStatus.AWAITING_INPUT)
            .values(status=SurfaceStatus.ANSWERED, answer_labels=labels)
        )
        if claim.rowcount == 0:
            raise SurfaceNotAwaiting(f"surface {body.surface_id} is not awaiting input")

        answer_message = Message(id=new_id(), thread_id=thread_id, role="user", content=", ".join(labels))
        resume_run = AgentRun(id=new_id(), thread_id=thread_id, status=RunStatus.RUNNING)
        run.status = RunStatus.COMPLETED
        db.add_all(
            [
                answer_message,
                resume_run,
                Action(
                    id=body.action_id,
                    thread_id=thread_id,
                    run_id=surface.run_id,
                    surface_id=surface.id,
                    action_name=body.action["name"],
                    payload={
                        "context": body.action.get("context"),
                        "selected": selected,
                        "labels": labels,
                        "resume_run_id": resume_run.id,
                    },
                    status="processed",
                ),
            ]
        )
        try:
            await db.commit()
        except IntegrityError:
            await db.rollback()
            existing = await db.get(Action, body.action_id)
            if existing is None:
                raise
            run_id = existing.payload.get("resume_run_id")
            return ActionOutcome(
                duplicate=True, run_id=run_id, thread_id=thread_id, events_url=_events_url(run_id)
            )

    spawn_run(execute_run(resume_run.id, thread_id, answer_text, answer_message.id))
    return ActionOutcome(
        duplicate=False,
        run_id=resume_run.id,
        thread_id=thread_id,
        events_url=_events_url(resume_run.id),
    )


def _validate(surface: A2uiSurface, body: ActionBody) -> list[str]:
    try:
        return validate_choice_action(surface, body.action)
    except ActionRejected as exc:
        raise ActionInvalid(str(exc)) from exc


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
