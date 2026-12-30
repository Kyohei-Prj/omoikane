from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import update

from app.agent.factory import resolve_model_id
from app.api import actions, artifacts, documents, runs, threads
from app.core.config import settings
from app.db.database import SessionLocal, init_db
from app.db.models import AgentRun, RunStatus


@asynccontextmanager
async def lifespan(app: FastAPI):
    await init_db()
    await _fail_orphaned_runs()
    try:
        model_id = await resolve_model_id()
        print(f"llm model resolved: {model_id}")
    except Exception as exc:
        print(f"WARNING: could not resolve llm model: {exc}")
    yield


async def _fail_orphaned_runs() -> None:
    async with SessionLocal() as db:
        await db.execute(
            update(AgentRun)
            .where(AgentRun.status == RunStatus.RUNNING)
            .values(status=RunStatus.FAILED)
        )
        await db.commit()


app = FastAPI(title="AG-UI x A2UI Chat", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(threads.router)
app.include_router(runs.router)
app.include_router(actions.router)
app.include_router(documents.router)
app.include_router(artifacts.router)


@app.get("/health")
async def health() -> dict:
    return {"status": "ok"}
