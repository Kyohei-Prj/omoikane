import uuid

from sqlalchemy import select

from app.db.database import SessionLocal
from app.db.models import A2uiSurface, Artifact, SurfaceStatus
from app.protocols.agui.converter import AWAITING_STATUS, RunState
from app.protocols.a2ui.compiler import compile_choice_surface

ARTIFACT_TYPES = {"markdown", "code", "html"}


def make_ask_choice(state: RunState):
    async def ask_choice(question: str, option_labels: list[str]) -> dict:
        """Ask the user a multiple-choice question and wait for their answer.

        Use when the user must pick between clear alternatives.
        Provide 2-6 short, distinct option labels.
        """
        options = _build_options(option_labels)
        surface_id = f"surface_{uuid.uuid4().hex[:12]}"
        question_id = f"q_{uuid.uuid4().hex[:12]}"
        definition = compile_choice_surface(surface_id, question_id, question, options)
        async with SessionLocal() as db:
            db.add(
                A2uiSurface(
                    id=surface_id,
                    run_id=state.run_id,
                    status=SurfaceStatus.AWAITING_INPUT,
                    question_id=question_id,
                    question=question,
                    options=options,
                    definition=definition,
                )
            )
            await db.commit()
        return {"status": AWAITING_STATUS, "surface_id": surface_id}

    return ask_choice


def make_create_artifact(state: RunState):
    async def create_artifact(
        title: str, content: str, artifact_type: str = "markdown", language: str | None = None
    ) -> dict:
        """Save a deliverable (design doc, code file, or HTML page) into the artifacts pane.

        artifact_type must be one of: markdown, code, html.
        """
        if artifact_type not in ARTIFACT_TYPES:
            raise ValueError(f"artifact_type must be one of {sorted(ARTIFACT_TYPES)}")
        artifact_id = f"artifact_{uuid.uuid4().hex[:12]}"
        async with SessionLocal() as db:
            db.add(
                Artifact(
                    id=artifact_id,
                    thread_id=state.thread_id,
                    run_id=state.run_id,
                    title=title,
                    type=artifact_type,
                    language=language,
                    content=content,
                )
            )
            await db.commit()
        return {"status": "saved", "artifact_id": artifact_id, "title": title}

    return create_artifact


def _build_options(option_labels: list[str]) -> list[dict]:
    labels = [label.strip() for label in option_labels if label and label.strip()]
    distinct = list(dict.fromkeys(labels))
    if not 2 <= len(distinct) <= 6:
        raise ValueError("option_labels must contain 2-6 distinct entries")
    return [{"label": label, "value": label} for label in distinct]


async def load_surface(surface_id: str) -> A2uiSurface | None:
    async with SessionLocal() as db:
        return (
            await db.execute(select(A2uiSurface).where(A2uiSurface.id == surface_id))
        ).scalar_one_or_none()
