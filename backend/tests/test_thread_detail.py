import asyncio

from fastapi.encoders import jsonable_encoder

from app.api.threads import get_thread
from app.db.database import SessionLocal
from app.db.models import A2uiSurface, AgentRun, RunStatus, SurfaceKind, Thread, new_id


def test_thread_detail_surfaces_carry_the_kind():
    async def seed() -> str:
        async with SessionLocal() as db:
            thread = Thread(id=new_id(), title="test")
            db.add(thread)
            await db.flush()
            run = AgentRun(id=new_id(), thread_id=thread.id, status=RunStatus.RUNNING)
            db.add(run)
            await db.flush()
            db.add(A2uiSurface(id=new_id(), run_id=run.id, kind=SurfaceKind.REVIEW,
                               question_id="", question="", options=[],
                               items=[{"item_id": "RI-001"}], definition=[]))
            await db.commit()
            return thread.id

    thread_id = asyncio.run(seed())
    detail = jsonable_encoder(asyncio.run(get_thread(thread_id)))
    assert [surface["kind"] for surface in detail["surfaces"]] == ["review"]
    assert [surface["items"] for surface in detail["surfaces"]] == [[{"item_id": "RI-001"}]]
