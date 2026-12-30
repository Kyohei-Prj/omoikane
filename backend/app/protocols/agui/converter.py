import json
import uuid
from dataclasses import dataclass

from ag_ui.core import (
    BaseEvent,
    CustomEvent,
    TextMessageContentEvent,
    TextMessageEndEvent,
    TextMessageStartEvent,
    ToolCallArgsEvent,
    ToolCallEndEvent,
    ToolCallResultEvent,
    ToolCallStartEvent,
)
from sqlalchemy import select

from app.db.database import SessionLocal
from app.db.models import Artifact, Message, Thread, now
from app.protocols.agui.stream import event_log

AWAITING_STATUS = "awaiting_user_input"


def _require_surface_id(payload: dict) -> str:
    surface_id = payload.get("surface_id")
    if not surface_id:
        raise ValueError("an awaiting_user_input response must carry a surface_id")
    return surface_id


@dataclass
class RunState:
    run_id: str
    thread_id: str
    pause_reason: str | None = None
    pending_surface_id: str | None = None


class AdkToAguiConverter:
    def __init__(self, state: RunState) -> None:
        self._state = state
        self._open_message_id: str | None = None
        self._open_text = ""
        self._started_tool_calls: set[str] = set()
        self._args_emitted: set[str] = set()

    async def feed(self, adk_event) -> None:
        await self._handle_text(adk_event)
        await self._handle_tool_calls(adk_event)
        await self._handle_tool_responses(adk_event)

    async def finish(self) -> None:
        await self._close_message()

    async def _emit(self, event: BaseEvent) -> None:
        await event_log.append(self._state.run_id, event)

    async def _handle_text(self, adk_event) -> None:
        parts = adk_event.content.parts if adk_event.content else []
        visible = "".join(p.text for p in parts if p.text and not getattr(p, "thought", False))
        if not visible:
            return
        if adk_event.partial:
            await self._stream_delta(visible)
        elif self._open_message_id is None:
            await self._stream_delta(visible, force_open=True)

    async def _stream_delta(self, visible: str, force_open: bool = False) -> None:
        if self._open_message_id is None:
            if not force_open:
                return
            self._open_message_id = uuid.uuid4().hex
            await self._emit(TextMessageStartEvent(message_id=self._open_message_id, role="assistant"))
        self._open_text += visible
        await self._emit(TextMessageContentEvent(message_id=self._open_message_id, delta=visible))

    async def _close_message(self) -> None:
        if self._open_message_id is None:
            return
        await self._emit(TextMessageEndEvent(message_id=self._open_message_id))
        await self._persist_assistant_message()
        self._open_message_id = None
        self._open_text = ""

    async def _persist_assistant_message(self) -> None:
        async with SessionLocal() as db:
            db.add(
                Message(
                    id=self._open_message_id,
                    thread_id=self._state.thread_id,
                    role="assistant",
                    content=self._open_text,
                )
            )
            thread = await db.get(Thread, self._state.thread_id)
            if thread is not None:
                thread.updated_at = now()
            await db.commit()

    async def _handle_tool_calls(self, adk_event) -> None:
        for call in adk_event.get_function_calls():
            if call.id not in self._started_tool_calls:
                self._started_tool_calls.add(call.id)
                await self._close_message()
                await self._emit(ToolCallStartEvent(tool_call_id=call.id, tool_call_name=call.name))
            if call.args is not None and call.id not in self._args_emitted:
                self._args_emitted.add(call.id)
                await self._emit(ToolCallArgsEvent(tool_call_id=call.id, delta=json.dumps(call.args, ensure_ascii=False)))
                await self._emit(ToolCallEndEvent(tool_call_id=call.id))

    async def _handle_tool_responses(self, adk_event) -> None:
        for response in adk_event.get_function_responses():
            await self._emit(
                ToolCallResultEvent(
                    message_id=response.id,
                    tool_call_id=response.id,
                    content=json.dumps(response.response, ensure_ascii=False, default=str),
                    role="tool",
                )
            )
            await self._handle_special_response(response)

    async def _handle_special_response(self, response) -> None:
        payload = response.response if isinstance(response.response, dict) else {}
        if payload.get("status") == AWAITING_STATUS:
            surface_id = _require_surface_id(payload)
            self._state.pause_reason = AWAITING_STATUS
            self._state.pending_surface_id = surface_id
        elif response.name == "create_artifact":
            await self._emit_artifact_created(payload.get("artifact_id"))

    async def _emit_artifact_created(self, artifact_id: str | None) -> None:
        if artifact_id is None:
            return
        async with SessionLocal() as db:
            artifact = (
                await db.execute(select(Artifact).where(Artifact.id == artifact_id))
            ).scalar_one_or_none()
        if artifact is None:
            return
        await self._emit(
            CustomEvent(
                name="artifact.created",
                value={
                    "artifactId": artifact.id,
                    "title": artifact.title,
                    "type": artifact.type,
                    "language": artifact.language,
                    "content": artifact.content,
                },
            )
        )
