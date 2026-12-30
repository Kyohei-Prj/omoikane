from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from app.db.database import SessionLocal
from app.db.models import AgentRun, RunStatus, Thread
from app.protocols.agui.stream import event_log, sse_event_source
from app.services.run_service import start_run

router = APIRouter(tags=["runs"])

SSE_HEADERS = {
    "Cache-Control": "no-cache",
    "Connection": "keep-alive",
    "X-Accel-Buffering": "no",
}


class RunCreate(BaseModel):
    message: str


@router.post("/api/threads/{thread_id}/runs")
async def create_run(thread_id: str, body: RunCreate) -> dict:
    if not body.message.strip():
        raise HTTPException(422, "message must not be empty")
    async with SessionLocal() as db:
        if await db.get(Thread, thread_id) is None:
            raise HTTPException(404, "thread not found")
    run = await start_run(thread_id, body.message)
    return {"run_id": run.id, "thread_id": thread_id, "events_url": f"/api/runs/{run.id}/events"}


@router.get("/api/runs/{run_id}/events")
async def stream_events(run_id: str, request: Request) -> StreamingResponse:
    async with SessionLocal() as db:
        if await db.get(AgentRun, run_id) is None:
            raise HTTPException(404, "run not found")
    last_event_id = _last_event_id(request)
    return StreamingResponse(
        sse_event_source(run_id, last_event_id),
        media_type="text/event-stream",
        headers=SSE_HEADERS,
    )


@router.post("/api/runs/{run_id}/cancel", status_code=204)
async def cancel_run(run_id: str) -> None:
    async with SessionLocal() as db:
        run = await db.get(AgentRun, run_id)
        if run is None:
            raise HTTPException(404, "run not found")
        if run.status not in (RunStatus.RUNNING, RunStatus.WAITING_INPUT):
            raise HTTPException(409, f"run is not cancellable (status={run.status})")
    event_log.request_cancel(run_id)


def _last_event_id(request: Request) -> int:
    raw = request.headers.get("last-event-id") or request.query_params.get("last_event_id") or "0"
    try:
        return int(raw)
    except ValueError:
        return 0
