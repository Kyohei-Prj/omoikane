from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from sqlalchemy import select

from app.db.database import SessionLocal
from app.db.models import A2uiSurface, AgentRun, Artifact, Message, Thread

router = APIRouter(prefix="/api/threads", tags=["threads"])


class ThreadCreate(BaseModel):
    title: str = "New Chat"


class ThreadOut(BaseModel):
    id: str
    title: str
    created_at: str
    updated_at: str


def _thread_out(thread: Thread) -> ThreadOut:
    return ThreadOut(
        id=thread.id,
        title=thread.title,
        created_at=thread.created_at.isoformat(),
        updated_at=thread.updated_at.isoformat(),
    )


@router.post("", response_model=ThreadOut)
async def create_thread(body: ThreadCreate) -> ThreadOut:
    async with SessionLocal() as db:
        thread = Thread(title=body.title)
        db.add(thread)
        await db.commit()
        await db.refresh(thread)
        return _thread_out(thread)


@router.get("", response_model=list[ThreadOut])
async def list_threads() -> list[ThreadOut]:
    async with SessionLocal() as db:
        threads = (
            await db.execute(select(Thread).order_by(Thread.updated_at.desc()))
        ).scalars().all()
        return [_thread_out(t) for t in threads]


@router.get("/{thread_id}")
async def get_thread(thread_id: str) -> dict:
    async with SessionLocal() as db:
        thread = await db.get(Thread, thread_id)
        if thread is None:
            raise HTTPException(404, "thread not found")
        messages = (
            await db.execute(
                select(Message).where(Message.thread_id == thread_id).order_by(Message.created_at)
            )
        ).scalars().all()
        runs = (
            await db.execute(select(AgentRun).where(AgentRun.thread_id == thread_id))
        ).scalars().all()
        surfaces = (
            await db.execute(
                select(A2uiSurface)
                .where(A2uiSurface.run_id.in_([r.id for r in runs]))
                .order_by(A2uiSurface.created_at)
            )
        ).scalars().all()
        artifacts = (
            await db.execute(select(Artifact).where(Artifact.thread_id == thread_id))
        ).scalars().all()
        return {
            "thread": _thread_out(thread),
            "messages": [
                {"id": m.id, "role": m.role, "content": m.content, "created_at": m.created_at.isoformat()}
                for m in messages
            ],
            "runs": [{"id": r.id, "status": r.status} for r in runs],
            "surfaces": [
                {
                    "id": s.id,
                    "run_id": s.run_id,
                    "status": s.status,
                    "kind": s.kind,
                    "items": s.items,
                    "definition": s.definition,
                    "options": s.options,
                    "question": s.question,
                    "answer_labels": s.answer_labels,
                    "created_at": s.created_at.isoformat(),
                }
                for s in surfaces
            ],
            "artifacts": [
                {
                    "id": a.id,
                    "title": a.title,
                    "type": a.type,
                    "language": a.language,
                    "content": a.content,
                    "created_at": a.created_at.isoformat(),
                }
                for a in artifacts
            ],
        }


@router.delete("/{thread_id}", status_code=204)
async def delete_thread(thread_id: str) -> None:
    async with SessionLocal() as db:
        thread = await db.get(Thread, thread_id)
        if thread is None:
            raise HTTPException(404, "thread not found")
        await db.delete(thread)
        await db.commit()


@router.get("/{thread_id}/messages")
async def list_messages(thread_id: str) -> list[dict]:
    async with SessionLocal() as db:
        messages = (
            await db.execute(
                select(Message).where(Message.thread_id == thread_id).order_by(Message.created_at)
            )
        ).scalars().all()
        return [
            {"id": m.id, "role": m.role, "content": m.content, "created_at": m.created_at.isoformat()}
            for m in messages
        ]


@router.get("/{thread_id}/surfaces")
async def list_surfaces(thread_id: str) -> list[dict]:
    async with SessionLocal() as db:
        run_ids = (
            await db.execute(select(AgentRun.id).where(AgentRun.thread_id == thread_id))
        ).scalars().all()
        surfaces = (
            await db.execute(
                select(A2uiSurface).where(A2uiSurface.run_id.in_(run_ids)).order_by(A2uiSurface.created_at)
            )
        ).scalars().all()
        return [
            {
                "id": s.id,
                "run_id": s.run_id,
                "status": s.status,
                "definition": s.definition,
                "options": s.options,
                "question_id": s.question_id,
            }
            for s in surfaces
        ]
