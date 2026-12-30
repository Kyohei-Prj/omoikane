import asyncio
import uuid

from ag_ui.core import CustomEvent, RunErrorEvent, RunFinishedEvent, RunStartedEvent
from google.adk.agents import RunConfig
from google.adk.agents.run_config import StreamingMode
from google.adk.events import Event
from google.adk.runners import Runner
from google.adk.sessions import InMemorySessionService
from google.genai import types
from sqlalchemy import select

from app.agent.factory import AGENT_NAME, build_agent
from app.core.config import settings
from app.db.database import SessionLocal
from app.db.models import AgentRun, Message, RunStatus, Thread, now
from app.agent.tools import load_surface
from app.protocols.agui.converter import AdkToAguiConverter, RunState
from app.protocols.agui.stream import event_log

SESSIONS = InMemorySessionService()
_active_tasks: set[asyncio.Task] = set()


def spawn_run(coro) -> asyncio.Task:
    task = asyncio.create_task(coro)
    _active_tasks.add(task)
    task.add_done_callback(_active_tasks.discard)
    return task


async def start_run(thread_id: str, message: str) -> AgentRun:
    async with SessionLocal() as db:
        thread = await db.get(Thread, thread_id)
        user_message = Message(thread_id=thread_id, role="user", content=message)
        run = AgentRun(thread_id=thread_id, status=RunStatus.RUNNING)
        db.add_all([user_message, run])
        thread.updated_at = now()
        if thread.title == "New Chat":
            thread.title = message[:40]
        await db.commit()
    spawn_run(execute_run(run.id, thread_id, message, user_message.id))
    return run


async def execute_run(run_id: str, thread_id: str, user_text: str, user_message_id: str) -> None:
    state = RunState(run_id=run_id, thread_id=thread_id)
    converter = AdkToAguiConverter(state)
    try:
        await event_log.append(run_id, RunStartedEvent(thread_id=thread_id, run_id=run_id))
        session = await ensure_adk_session(thread_id, exclude_message_id=user_message_id)
        runner = Runner(
            agent=build_agent(state),
            app_name=settings.app_name,
            session_service=SESSIONS,
        )
        async for adk_event in runner.run_async(
            user_id=settings.user_id,
            session_id=session.id,
            new_message=types.Content(role="user", parts=[types.Part.from_text(text=user_text)]),
            run_config=RunConfig(streaming_mode=StreamingMode.SSE),
        ):
            if event_log.is_cancelled(run_id):
                break
            await converter.feed(adk_event)
            if state.pause_reason is not None:
                break
        await converter.finish()
        await finalize_run(run_id, thread_id, state)
    except Exception as exc:
        await converter.finish()
        await event_log.append(run_id, RunErrorEvent(message=str(exc)))
        await set_run_status(run_id, RunStatus.FAILED)
    finally:
        event_log.mark_finished(run_id)


async def finalize_run(run_id: str, thread_id: str, state: RunState) -> None:
    if event_log.is_cancelled(run_id):
        await set_run_status(run_id, RunStatus.CANCELLED)
    elif state.pause_reason is not None:
        await emit_surface_event(run_id, state.pending_surface_id)
        await set_run_status(run_id, RunStatus.WAITING_INPUT)
    else:
        await set_run_status(run_id, RunStatus.COMPLETED)
    await event_log.append(run_id, RunFinishedEvent(thread_id=thread_id, run_id=run_id))


async def emit_surface_event(run_id: str, surface_id: str | None) -> None:
    surface = await load_surface(surface_id) if surface_id else None
    if surface is None:
        return
    await event_log.append(
        run_id,
        CustomEvent(
            name="a2ui.message",
            value={
                "surfaceId": surface.id,
                "kind": surface.kind,
                "messages": surface.definition,
                "question": surface.question,
                "options": surface.options,
                "items": surface.items,
            },
        ),
    )


async def set_run_status(run_id: str, status: RunStatus) -> None:
    async with SessionLocal() as db:
        run = await db.get(AgentRun, run_id)
        if run is not None:
            run.status = status
            await db.commit()


async def ensure_adk_session(thread_id: str, exclude_message_id: str | None) -> object:
    session = await SESSIONS.get_session(
        app_name=settings.app_name, user_id=settings.user_id, session_id=thread_id
    )
    if session is None:
        session = await SESSIONS.create_session(
            app_name=settings.app_name, user_id=settings.user_id, session_id=thread_id
        )
        await rebuild_history(session, thread_id, exclude_message_id)
    return session


async def rebuild_history(session, thread_id: str, exclude_message_id: str | None) -> None:
    async with SessionLocal() as db:
        messages = (
            await db.execute(
                select(Message).where(Message.thread_id == thread_id).order_by(Message.created_at)
            )
        ).scalars().all()
    for message in messages:
        if message.id == exclude_message_id:
            continue
        await SESSIONS.append_event(session, _history_event(message))


def _history_event(message: Message) -> Event:
    is_user = message.role == "user"
    return Event(
        id=uuid.uuid4().hex,
        author="user" if is_user else AGENT_NAME,
        invocation_id=uuid.uuid4().hex,
        content=types.Content(
            role="user" if is_user else "model",
            parts=[types.Part.from_text(text=message.content)],
        ),
    )
