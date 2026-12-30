import asyncio
import json
from pathlib import Path

import pytest
from sqlalchemy import select

from state.manifest import new_manifest

from app.core.config import settings
from app.db.database import SessionLocal
from app.db.models import (
    Action,
    A2uiSurface,
    AgentRun,
    Message,
    RunStatus,
    SurfaceKind,
    SurfaceStatus,
    Thread,
    new_id,
)
from app.pipeline.review import apply_review_decisions, build_review_items
from app.services import action_service
from app.services.action_service import (
    ActionBody,
    ActionInvalid,
    SurfaceNotAwaiting,
    submit_action,
)

WIRE_DECISIONS = {"AM-001": ["決定を記録する"]}
NORMALIZED_DECISIONS = {"AM-001": "決定を記録する"}


def _review_of(run_id: str) -> dict:
    return {"run_id": run_id, "approved_at": None, "items": [
        {"item_id": "RI-001", "rule_id": "BR-001", "classification": "AMBIGUOUS",
         "status": "NEEDS_REVIEW", "summary": "係員は申請を承認する",
         "judgment_questions": [
             {"ambiguity_id": "AM-001", "question": "承認とは何か",
              "interpretations": ["決定を記録する", "証書を発行する"],
              "impact": "high", "required_for_design": True}],
         "resolution": None, "resolution_status": "PENDING"}]}


def _rules_of() -> list[dict]:
    return [{"rule_id": "BR-001", "statement": "係員は申請を承認する",
             "ambiguities": [{"ambiguity_id": "AM-001", "question": "承認とは何か",
                              "interpretations": ["決定を記録する", "証書を発行する"],
                              "resolution": None}]}]


def _pipeline_run(run_id: str) -> Path:
    run_dir = settings.runs_dir / run_id
    for sub in ("logs", "review", "rules"):
        (run_dir / sub).mkdir(parents=True)
    manifest = new_manifest(run_id)
    manifest["status"] = "AWAITING_APPROVAL"
    (run_dir / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False))
    review = _review_of(run_id)
    (run_dir / "review" / "review.json").write_text(json.dumps(review, ensure_ascii=False))
    (run_dir / "rules" / "rules.json").write_text(json.dumps(_rules_of(), ensure_ascii=False))
    return run_dir


def _seed_db(run_id: str, review: dict) -> tuple[str, str, str]:
    async def seed():
        async with SessionLocal() as db:
            thread = Thread(id=new_id(), title="test")
            db.add(thread)
            await db.flush()
            run = AgentRun(id=new_id(), thread_id=thread.id, status=RunStatus.RUNNING)
            db.add(run)
            await db.flush()
            surface = A2uiSurface(id=new_id(), run_id=run.id, kind=SurfaceKind.REVIEW,
                                  question_id="", question="", options=[],
                                  items=build_review_items(review), pipeline_run_id=run_id,
                                  definition=[])
            db.add(surface)
            await db.commit()
            return thread.id, run.id, surface.id
    return asyncio.run(seed())


def _setup() -> tuple[Path, str, str, str]:
    run_id = f"RUN-TEST-{new_id()[:8]}"
    run_dir = _pipeline_run(run_id)
    thread_id, old_run_id, surface_id = _seed_db(run_id, _review_of(run_id))
    return run_dir, thread_id, old_run_id, surface_id


def _body(surface_id: str, answers: dict, action_id: str | None = None) -> ActionBody:
    return ActionBody(action_id=action_id or new_id(), surface_id=surface_id,
                      action={"name": "submit_review", "context": {"answers": answers}})


def _capture_spawn(monkeypatch) -> list:
    spawned: list = []

    def fake(coro):
        spawned.append(coro)
        coro.close()

    monkeypatch.setattr(action_service, "spawn_run", fake)
    return spawned


async def _rows(thread_id: str, old_run_id: str, surface_id: str, action_id: str):
    async with SessionLocal() as db:
        return {
            "surface": await db.get(A2uiSurface, surface_id),
            "old_run": await db.get(AgentRun, old_run_id),
            "runs": (await db.execute(select(AgentRun).where(
                AgentRun.thread_id == thread_id))).scalars().all(),
            "messages": (await db.execute(select(Message).where(
                Message.thread_id == thread_id))).scalars().all(),
            "action": await db.get(Action, action_id),
        }


def test_review_submission_writes_back_approves_and_resumes(monkeypatch):
    run_dir, thread_id, old_run_id, surface_id = _setup()
    spawned = _capture_spawn(monkeypatch)
    body = _body(surface_id, WIRE_DECISIONS)
    outcome = asyncio.run(submit_action(thread_id, body))
    assert not outcome.duplicate
    assert outcome.run_id and outcome.events_url

    rows = asyncio.run(_rows(thread_id, old_run_id, surface_id, body.action_id))
    assert rows["surface"].status == SurfaceStatus.ANSWERED
    assert rows["old_run"].status == RunStatus.COMPLETED
    assert len(rows["runs"]) == 2
    assert any(r.status == RunStatus.RUNNING for r in rows["runs"])
    assert any(m.content == "Review approved; 1 resolved, 0 left unspecified."
               for m in rows["messages"])
    assert rows["action"].payload["decisions"] == NORMALIZED_DECISIONS
    assert len(spawned) == 1

    manifest = json.loads((run_dir / "manifest.json").read_text())
    assert manifest["status"] == "GENERATING_CQ"
    review = json.loads((run_dir / "review" / "review.json").read_text())
    assert review["items"][0]["resolution_status"] == "RESOLVED"
    rules = json.loads((run_dir / "rules" / "rules.json").read_text())
    assert rules[0]["ambiguities"][0]["resolution"] == "決定を記録する"
    assert (run_dir / "logs" / "approval.txt").is_file()


def test_duplicate_action_id_returns_the_prior_outcome(monkeypatch):
    _run_dir, thread_id, _old, surface_id = _setup()
    spawned = _capture_spawn(monkeypatch)
    action_id = new_id()
    first = asyncio.run(submit_action(thread_id, _body(surface_id, WIRE_DECISIONS, action_id)))
    second = asyncio.run(submit_action(thread_id, _body(surface_id, WIRE_DECISIONS, action_id)))
    assert second.duplicate and second.run_id == first.run_id
    assert len(spawned) == 1


def test_second_submission_on_an_answered_surface_conflicts(monkeypatch):
    _run_dir, thread_id, _old, surface_id = _setup()
    _capture_spawn(monkeypatch)
    asyncio.run(submit_action(thread_id, _body(surface_id, WIRE_DECISIONS)))
    with pytest.raises(SurfaceNotAwaiting):
        asyncio.run(submit_action(thread_id, _body(surface_id, WIRE_DECISIONS)))


def test_invalid_answer_leaves_the_gate_untouched(monkeypatch):
    run_dir, thread_id, old_run_id, surface_id = _setup()
    _capture_spawn(monkeypatch)
    with pytest.raises(ActionInvalid):
        asyncio.run(submit_action(thread_id, _body(surface_id, {"AM-001": ["偽の裁定"]})))
    rows = asyncio.run(_rows(thread_id, old_run_id, surface_id, "nonexistent"))
    assert rows["surface"].status == SurfaceStatus.AWAITING_INPUT
    assert rows["old_run"].status == RunStatus.RUNNING
    manifest = json.loads((run_dir / "manifest.json").read_text())
    assert manifest["status"] == "AWAITING_APPROVAL"


def test_submission_after_a_lost_commit_replays_the_approval(monkeypatch):
    run_dir, thread_id, old_run_id, surface_id = _setup()
    _capture_spawn(monkeypatch)
    asyncio.run(apply_review_decisions(run_dir, NORMALIZED_DECISIONS))
    body = _body(surface_id, WIRE_DECISIONS)
    outcome = asyncio.run(submit_action(thread_id, body))
    assert not outcome.duplicate and outcome.run_id
    rows = asyncio.run(_rows(thread_id, old_run_id, surface_id, body.action_id))
    assert len(rows["runs"]) == 2
    assert rows["action"].payload["decisions"] == NORMALIZED_DECISIONS
    assert json.loads((run_dir / "manifest.json").read_text())["status"] == "GENERATING_CQ"


def _seed_choice(pipeline_run_id: str | None) -> tuple[str, str]:
    async def seed():
        async with SessionLocal() as db:
            thread = Thread(id=new_id(), title="test")
            db.add(thread)
            await db.flush()
            run = AgentRun(id=new_id(), thread_id=thread.id, status=RunStatus.RUNNING)
            db.add(run)
            await db.flush()
            surface = A2uiSurface(id=new_id(), run_id=run.id, kind=SurfaceKind.CHOICE,
                                  question_id="q1", question="How should the run proceed?",
                                  options=[{"label": "Accept limitation",
                                            "value": "Accept limitation"}],
                                  pipeline_run_id=pipeline_run_id, definition=[])
            db.add(surface)
            await db.commit()
            return thread.id, surface.id
    return asyncio.run(seed())


def _choice_body(surface_id: str) -> ActionBody:
    return ActionBody(action_id=new_id(), surface_id=surface_id,
                      action={"name": "submit_choice",
                              "context": {"questionId": "q1",
                                          "selected": ["Accept limitation"]}})


def _capture_resume_text(monkeypatch) -> list:
    texts: list = []

    def fake_execute(run_id, thread_id, text, message_id):
        texts.append(text)

        async def _done():
            return None
        return _done()

    monkeypatch.setattr(action_service, "execute_run", fake_execute)
    monkeypatch.setattr(action_service, "spawn_run", lambda coro: coro.close())
    return texts


def test_choice_on_a_pipeline_surface_records_the_decision(monkeypatch):
    run_id = f"RUN-TEST-{new_id()[:8]}"
    _write_manifest(run_id, "NEEDS_REVIEW")
    thread_id, surface_id = _seed_choice(run_id)
    texts = _capture_resume_text(monkeypatch)
    asyncio.run(submit_action(thread_id, _choice_body(surface_id)))
    decision = json.loads((settings.runs_dir / run_id / "review" /
                           "needs-review-decision.json").read_text())
    assert decision == {"choice": "Accept limitation"}
    assert texts[0] == (f"Review decision recorded for {run_id}. "
                        "Call record_review_decision.")


def test_choice_on_a_non_terminal_run_resumes_without_a_decision_file(monkeypatch):
    run_id = f"RUN-TEST-{new_id()[:8]}"
    _write_manifest(run_id, "REPAIRING")
    thread_id, surface_id = _seed_choice(run_id)
    texts = _capture_resume_text(monkeypatch)
    asyncio.run(submit_action(thread_id, _choice_body(surface_id)))
    assert not (settings.runs_dir / run_id / "review" /
                "needs-review-decision.json").exists()
    assert texts[0] == (f"The user chose: Accept limitation for {run_id}. "
                        "Continue the runbook.")


def _write_manifest(run_id: str, state: str) -> None:
    run_dir = settings.runs_dir / run_id
    (run_dir / "review").mkdir(parents=True)
    manifest = new_manifest(run_id)
    manifest["status"] = state
    (run_dir / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False))


def test_choice_without_a_pipeline_run_keeps_the_plain_resume(monkeypatch):
    thread_id, surface_id = _seed_choice(None)
    texts = _capture_resume_text(monkeypatch)
    asyncio.run(submit_action(thread_id, _choice_body(surface_id)))
    assert texts == ["The user selected: Accept limitation"]