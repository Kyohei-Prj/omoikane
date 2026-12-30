import asyncio
import json
from dataclasses import dataclass, field

from ag_ui.core import BaseEvent
from sqlalchemy import select

from app.db.database import SessionLocal
from app.db.models import AgentEvent, AgentRun, RunStatus

TERMINAL_EVENT_TYPES = frozenset({"RUN_FINISHED", "RUN_ERROR"})
TERMINAL_DB_STATUSES = frozenset(
    {RunStatus.COMPLETED, RunStatus.FAILED, RunStatus.CANCELLED, RunStatus.WAITING_INPUT}
)


@dataclass
class _RunStream:
    seq: int = 0
    subscribers: list[asyncio.Queue] = field(default_factory=list)
    finished: bool = False
    cancel_requested: bool = False


class RunEventLog:
    def __init__(self) -> None:
        self._runs: dict[str, _RunStream] = {}

    def _stream(self, run_id: str) -> _RunStream:
        return self._runs.setdefault(run_id, _RunStream())

    async def append(self, run_id: str, event: BaseEvent) -> int:
        stream = self._stream(run_id)
        stream.seq += 1
        payload = event.model_dump(by_alias=True, exclude_none=True, mode="json")
        async with SessionLocal() as db:
            db.add(AgentEvent(run_id=run_id, seq=stream.seq, event_type=event.type.value, payload=payload))
            await db.commit()
        for queue in list(stream.subscribers):
            queue.put_nowait((stream.seq, event.type.value, payload))
        return stream.seq

    def subscribe(self, run_id: str) -> asyncio.Queue:
        queue: asyncio.Queue = asyncio.Queue()
        self._stream(run_id).subscribers.append(queue)
        return queue

    def unsubscribe(self, run_id: str, queue: asyncio.Queue) -> None:
        stream = self._stream(run_id)
        if queue in stream.subscribers:
            stream.subscribers.remove(queue)

    def mark_finished(self, run_id: str) -> None:
        self._stream(run_id).finished = True

    def is_finished(self, run_id: str) -> bool:
        return self._stream(run_id).finished

    def request_cancel(self, run_id: str) -> None:
        self._stream(run_id).cancel_requested = True

    def is_cancelled(self, run_id: str) -> bool:
        return self._stream(run_id).cancel_requested


event_log = RunEventLog()


def sse_frame(seq: int, payload: dict) -> str:
    return f"id: {seq}\ndata: {json.dumps(payload, ensure_ascii=False)}\n\n"


async def _replay(run_id: str, after_seq: int) -> list[tuple[int, str, dict]]:
    async with SessionLocal() as db:
        rows = (
            await db.execute(
                select(AgentEvent)
                .where(AgentEvent.run_id == run_id, AgentEvent.seq > after_seq)
                .order_by(AgentEvent.seq)
            )
        ).scalars().all()
        return [(r.seq, r.event_type, r.payload) for r in rows]


async def _last_event(run_id: str) -> tuple[int, str, dict] | None:
    async with SessionLocal() as db:
        row = (
            await db.execute(
                select(AgentEvent).where(AgentEvent.run_id == run_id).order_by(AgentEvent.seq.desc()).limit(1)
            )
        ).scalar_one_or_none()
        return None if row is None else (row.seq, row.event_type, row.payload)


async def sse_event_source(run_id: str, last_event_id: int):
    queue = event_log.subscribe(run_id)
    try:
        replayed = await _replay(run_id, last_event_id)
        cursor = replayed[-1][0] if replayed else last_event_id
        for seq, _type, payload in replayed:
            yield sse_frame(seq, payload)
            cursor = seq
        if event_log.is_finished(run_id) or await _db_run_terminal(run_id):
            async for frame in _tail_terminal(run_id):
                yield frame
            return
        async for frame in _tail_live(run_id, queue, cursor):
            yield frame
    finally:
        event_log.unsubscribe(run_id, queue)


async def _db_run_terminal(run_id: str) -> bool:
    async with SessionLocal() as db:
        row = (
            await db.execute(select(AgentRun).where(AgentRun.id == run_id))
        ).scalar_one_or_none()
        return row is not None and row.status in TERMINAL_DB_STATUSES


async def _tail_terminal(run_id: str):
    last = await _last_event(run_id)
    if last is not None and last[1] in TERMINAL_EVENT_TYPES:
        yield sse_frame(last[0], last[2])


async def _tail_live(run_id: str, queue: asyncio.Queue, cursor: int):
    while True:
        try:
            seq, event_type, payload = await asyncio.wait_for(queue.get(), timeout=15)
        except asyncio.TimeoutError:
            if event_log.is_finished(run_id) and queue.empty():
                return
            yield ": keep-alive\n\n"
            continue
        if seq <= cursor:
            continue
        cursor = seq
        yield sse_frame(seq, payload)
        if event_type in TERMINAL_EVENT_TYPES:
            return
