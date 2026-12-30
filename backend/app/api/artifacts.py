from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from sqlalchemy import select

from app.db.database import SessionLocal
from app.db.models import Artifact

router = APIRouter(tags=["artifacts"])


class ArtifactUpdate(BaseModel):
    title: str | None = None
    content: str | None = None


@router.get("/api/threads/{thread_id}/artifacts")
async def list_artifacts(thread_id: str) -> list[dict]:
    async with SessionLocal() as db:
        artifacts = (
            await db.execute(select(Artifact).where(Artifact.thread_id == thread_id))
        ).scalars().all()
        return [_artifact_out(a) for a in artifacts]


@router.get("/api/artifacts/{artifact_id}")
async def get_artifact(artifact_id: str) -> dict:
    async with SessionLocal() as db:
        artifact = await db.get(Artifact, artifact_id)
        if artifact is None:
            raise HTTPException(404, "artifact not found")
        return _artifact_out(artifact)


@router.patch("/api/artifacts/{artifact_id}")
async def update_artifact(artifact_id: str, body: ArtifactUpdate) -> dict:
    async with SessionLocal() as db:
        artifact = await db.get(Artifact, artifact_id)
        if artifact is None:
            raise HTTPException(404, "artifact not found")
        if body.title is not None:
            artifact.title = body.title
        if body.content is not None:
            artifact.content = body.content
        await db.commit()
        return _artifact_out(artifact)


def _artifact_out(artifact: Artifact) -> dict:
    return {
        "id": artifact.id,
        "title": artifact.title,
        "type": artifact.type,
        "language": artifact.language,
        "content": artifact.content,
        "created_at": artifact.created_at.isoformat(),
    }
