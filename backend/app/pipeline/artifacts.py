import uuid
from pathlib import Path

from ag_ui.core import CustomEvent

from app.db.database import SessionLocal
from app.db.models import Artifact
from app.protocols.agui.stream import event_log


async def publish_artifact(thread_id: str, run_id: str, path: Path, title: str,
                           artifact_type: str, language: str | None = None) -> dict:
    content = path.read_text(encoding="utf-8")
    artifact_id = f"artifact_{uuid.uuid4().hex[:12]}"
    async with SessionLocal() as db:
        db.add(Artifact(id=artifact_id, thread_id=thread_id, run_id=run_id, title=title,
                        type=artifact_type, language=language, content=content))
        await db.commit()
    await event_log.append(run_id, CustomEvent(name="artifact.created", value={
        "artifactId": artifact_id, "title": title, "type": artifact_type,
        "language": language, "content": content}))
    return {"artifact_id": artifact_id, "title": title}
