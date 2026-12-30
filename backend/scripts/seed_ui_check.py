"""Seed a thread holding an awaiting review surface for the UI check.

Usage (from backend/): uv run python scripts/seed_ui_check.py
The run directory is shaped so the real approval write-back path can
run against it.
"""

import asyncio
import json
import sys
from pathlib import Path

from sqlalchemy import delete

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "scripts"))
sys.path.insert(0, str(REPO_ROOT / "backend"))

from state.manifest import new_manifest

from app.core.config import settings
from app.db.database import SessionLocal, init_db
from app.db.models import (
    Artifact,
    A2uiSurface,
    AgentRun,
    RunStatus,
    SurfaceKind,
    Thread,
)
from app.pipeline.review import build_review_items
from app.protocols.a2ui.compiler import compile_review_surface

THREAD_TITLE = "UI check review"
RUN_ID = "RUN-20261230-901"
SURFACE_ID = "surface_uicheck001"
ARTIFACT_ID = "artifact_uicheck01"

REVIEW = {"run_id": RUN_ID, "approved_at": None, "items": [
    {"item_id": "RI-001", "rule_id": "BR-001", "classification": "AMBIGUOUS",
     "status": "NEEDS_REVIEW", "summary": "承認者は申請を承認する",
     "judgment_questions": [
         {"ambiguity_id": "AM-001", "question": "承認とは何か",
          "interpretations": ["決定を記録する", "証書を発行する"],
          "impact": "high", "required_for_design": True}],
     "resolution": None, "resolution_status": "PENDING"},
    {"item_id": "RI-002", "rule_id": "BR-002", "classification": "AMBIGUOUS",
     "status": "NEEDS_REVIEW", "summary": "承認者は申請を却下できる",
     "judgment_questions": [
         {"ambiguity_id": "AM-002", "question": "却下とは何か",
          "interpretations": ["却下を記録する", "申請者に通知する"],
          "impact": "medium", "required_for_design": True}],
     "resolution": None, "resolution_status": "PENDING"}]}

RULES = [
    {"rule_id": "BR-001", "statement": "承認者は申請を承認する",
     "ambiguities": [{"ambiguity_id": "AM-001", "question": "承認とは何か",
                      "interpretations": ["決定を記録する", "証書を発行する"],
                      "resolution": None}]},
    {"rule_id": "BR-002", "statement": "承認者は申請を却下できる",
     "ambiguities": [{"ambiguity_id": "AM-002", "question": "却下とは何か",
                      "interpretations": ["却下を記録する", "申請者に通知する"],
                      "resolution": None}]},
]

ARTIFACT_CONTENT = "# Pipeline report\n\nSeeded artifact for the UI check.\n"


def seed_run_dir() -> None:
    run_dir = settings.runs_dir / RUN_ID
    for sub in ("logs", "review", "rules"):
        (run_dir / sub).mkdir(parents=True, exist_ok=True)
    manifest = new_manifest(RUN_ID)
    manifest["status"] = "AWAITING_APPROVAL"
    (run_dir / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False))
    (run_dir / "review" / "review.json").write_text(json.dumps(REVIEW, ensure_ascii=False))
    (run_dir / "rules" / "rules.json").write_text(json.dumps(RULES, ensure_ascii=False))


async def seed_db() -> str:
    await init_db()
    async with SessionLocal() as db:
        stale = (await db.execute(delete(Thread).where(Thread.title == THREAD_TITLE))).rowcount
        if stale:
            print(f"removed {stale} previously seeded thread(s)")
        thread = Thread(title=THREAD_TITLE)
        db.add(thread)
        await db.flush()
        run = AgentRun(thread_id=thread.id, status=RunStatus.WAITING_INPUT)
        db.add(run)
        await db.flush()
        items = build_review_items(REVIEW)
        db.add(A2uiSurface(id=SURFACE_ID, run_id=run.id, kind=SurfaceKind.REVIEW,
                           question_id="", question="Rule review", options=[],
                           items=items, pipeline_run_id=RUN_ID,
                           definition=compile_review_surface(SURFACE_ID, items)))
        db.add(Artifact(id=ARTIFACT_ID, thread_id=thread.id, run_id=RUN_ID,
                        title="Pipeline report", type="markdown", language=None,
                        content=ARTIFACT_CONTENT))
        await db.commit()
        return thread.id


def main() -> None:
    seed_run_dir()
    thread_id = asyncio.run(seed_db())
    print(f"seeded thread {thread_id} ({THREAD_TITLE!r}) with surface {SURFACE_ID}")


if __name__ == "__main__":
    main()
