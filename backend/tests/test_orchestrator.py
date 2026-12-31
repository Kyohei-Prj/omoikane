"""The tool surface against real runs and real scripts: binding, guards, surfaces,
report publishing, the audit trail, and the stage-agent seam. No LLM is contacted."""

import asyncio
import itertools
import json
import uuid
from pathlib import Path
from types import SimpleNamespace

import pytest
from google.adk.tools.function_tool import FunctionTool

from state.manifest import new_manifest

from app.agent import tools as agent_tools
from app.agent.factory import build_agent
from app.agent.tools import make_audit, make_pipeline_tools
from app.core.config import settings
from app.db.database import SessionLocal
from app.db.models import A2uiSurface, AgentRun, RunStatus, SurfaceKind, Thread
from app.pipeline.stage_agents import (MAX_PACKET_CHARS, PacketTooLarge, build_stage_agent,
                                       run_stage_agent)
from app.pipeline.stages import STAGE_TABLE
from app.protocols.agui.converter import AWAITING_STATUS, RunState

from run_fixture import build_run

_SEQ = itertools.count(1)
REVIEW = {"run_id": None, "approved_at": None, "items": [
    {"item_id": "RI-001", "rule_id": "BR-001", "classification": "AMBIGUOUS",
     "status": "NEEDS_REVIEW", "summary": "係員は申請を承認する",
     "judgment_questions": [
         {"ambiguity_id": "AM-001", "question": "承認とは何か",
          "interpretations": ["決定を記録する", "証書を発行する"],
          "impact": "high", "required_for_design": True}],
     "resolution": None, "resolution_status": "PENDING"}]}


def _run_id() -> str:
    return f"RUN-20261230-{next(_SEQ):03d}"


def _state() -> RunState:
    async def seed():
        async with SessionLocal() as db:
            thread = Thread(title="test")
            db.add(thread)
            await db.flush()
            run = AgentRun(thread_id=thread.id, status=RunStatus.RUNNING)
            db.add(run)
            await db.commit()
            return RunState(run_id=run.id, thread_id=thread.id)
    return asyncio.run(seed())


def _tools(state: RunState) -> dict:
    return {fn.__name__: fn for fn in make_pipeline_tools(state)}


def test_tool_surface_is_the_eleven_runbook_operations():
    agent = build_agent(RunState(run_id="chat", thread_id="t"))
    names = [fn.__name__ for fn in agent.tools]
    assert names == ["pipeline_status", "open_run", "run_stage", "run_validation_cycle",
                     "diagnose_validation_failure", "run_repair", "request_approval",
                     "request_human_review", "record_review_decision", "generate_report",
                     "fail_run"]
    assert agent.after_tool_callback is not None


def test_run_stage_schema_enum_covers_the_stage_table():
    agent = build_agent(RunState(run_id="chat", thread_id="t"))
    run_stage = next(fn for fn in agent.tools if fn.__name__ == "run_stage")
    schema = FunctionTool(run_stage)._get_declaration().parameters_json_schema
    assert set(schema["properties"]["stage"]["enum"]) == set(STAGE_TABLE)


def test_pipeline_status_anchors_and_open_run_binds():
    state = _state()
    run_dir = build_run(settings.runs_dir, "VALIDATING", _run_id())
    tools = _tools(state)
    assert asyncio.run(tools["pipeline_status"]()) == {"status": "no_run"}
    opened = asyncio.run(tools["open_run"](run_dir.name))
    assert opened == {"status": "opened", "run_id": run_dir.name, "state": "VALIDATING"}
    assert asyncio.run(tools["open_run"](run_dir.name))["status"] == "opened"
    status = asyncio.run(tools["pipeline_status"]())
    assert status["status"] == "ok" and status["state"] == "VALIDATING"
    assert status["next_tool"] == "run_validation_cycle()"


def test_open_run_refuses_malformed_missing_and_rebinding():
    state = _state()
    run_dir = build_run(settings.runs_dir, "VALIDATING", _run_id())
    other = build_run(settings.runs_dir, "VALIDATING", _run_id())
    tools = _tools(state)
    assert asyncio.run(tools["open_run"]("../escape"))["status"] == "error"
    assert asyncio.run(tools["open_run"](_run_id()))["status"] == "error"
    assert asyncio.run(tools["open_run"](run_dir.name))["status"] == "opened"
    refused = asyncio.run(tools["open_run"](other.name))
    assert refused["status"] == "error" and run_dir.name in refused["detail"]


def test_run_stage_refuses_a_wrong_state():
    state = _state()
    run_dir = build_run(settings.runs_dir, "VALIDATING", _run_id())
    asyncio.run(_tools(state)["open_run"](run_dir.name))
    result = asyncio.run(_tools(state)["run_stage"]("generate_cq"))
    assert result["status"] == "state_mismatch"
    assert result["expected"] == "GENERATING_CQ" and result["actual"] == "VALIDATING"


def test_request_approval_presents_and_reuses_one_surface():
    state = _state()
    run_dir = build_run(settings.runs_dir, "AWAITING_APPROVAL", _run_id())
    (run_dir / "review" / "review.json").write_text(json.dumps(REVIEW, ensure_ascii=False))
    asyncio.run(_tools(state)["open_run"](run_dir.name))
    first = asyncio.run(_tools(state)["request_approval"]())
    assert first["status"] == AWAITING_STATUS and first["items"] == 1
    second = asyncio.run(_tools(state)["request_approval"]())
    assert second["surface_id"] == first["surface_id"]
    surface = asyncio.run(_load_surface(first["surface_id"]))
    assert surface.kind == SurfaceKind.REVIEW
    assert surface.pipeline_run_id == run_dir.name
    assert surface.items[0]["questions"][0]["question_id"] == "AM-001"


def test_request_approval_refuses_outside_the_gate():
    state = _state()
    run_dir = build_run(settings.runs_dir, "VALIDATING", _run_id())
    asyncio.run(_tools(state)["open_run"](run_dir.name))
    result = asyncio.run(_tools(state)["request_approval"]())
    assert result["status"] == "state_mismatch"
    assert result["expected"] == "AWAITING_APPROVAL"


def test_request_human_review_binds_the_pipeline_run():
    state = _state()
    run_dir = build_run(settings.runs_dir, "VALIDATING", _run_id())
    asyncio.run(_tools(state)["open_run"](run_dir.name))
    first = asyncio.run(_tools(state)["request_human_review"](
        "How should the run proceed?", ["Accept limitation", "Abort the run"]))
    assert first["status"] == AWAITING_STATUS
    second = asyncio.run(_tools(state)["request_human_review"](
        "How should the run proceed?", ["Accept limitation", "Abort the run"]))
    assert second["surface_id"] == first["surface_id"]
    surface = asyncio.run(_load_surface(first["surface_id"]))
    assert surface.kind == SurfaceKind.CHOICE
    assert surface.pipeline_run_id == run_dir.name
    assert len(surface.options) == 2


def test_record_review_decision_writes_the_resolution_log():
    state = _state()
    run_dir = _needs_review_run(_run_id())
    (run_dir / "review" / "needs-review-decision.json").write_text(
        json.dumps({"choice": "Accept limitation"}), encoding="utf-8")
    asyncio.run(_tools(state)["open_run"](run_dir.name))
    result = asyncio.run(_tools(state)["record_review_decision"]())
    assert result == {"status": "recorded", "state": "NEEDS_REVIEW",
                      "decision": "Accept limitation"}
    log = run_dir / "logs" / "needs-review-resolution.txt"
    assert log.read_text(encoding="utf-8") == "Accept limitation"


def test_record_review_decision_needs_a_file_and_the_right_state():
    state = _state()
    run_dir = _needs_review_run(_run_id())
    asyncio.run(_tools(state)["open_run"](run_dir.name))
    assert asyncio.run(_tools(state)["record_review_decision"]())["status"] == "error"
    other = _state()
    validating = build_run(settings.runs_dir, "VALIDATING", _run_id())
    asyncio.run(_tools(other)["open_run"](validating.name))
    result = asyncio.run(_tools(other)["record_review_decision"]())
    assert result["status"] == "state_mismatch" and result["expected"] == "NEEDS_REVIEW"


def test_generate_report_publishes_and_stays_published(monkeypatch):
    state = _state()
    run_dir = build_run(settings.runs_dir, "COMPLETED", _run_id())
    final = run_dir / "validation" / "final"
    final.mkdir(parents=True)
    (final / "validation.json").write_text(
        json.dumps({"passed": True, "results": []}), encoding="utf-8")
    events = _record_events(monkeypatch)
    asyncio.run(_tools(state)["open_run"](run_dir.name))
    result = asyncio.run(_tools(state)["generate_report"]())
    assert result["status"] == "completed" and len(result["artifacts"]) == 3
    titles = {event.value["title"] for event in events}
    assert titles == {"Pipeline report", "Ontology (Turtle)", "Final validation report"}
    assert all(event.name == "artifact.created" for event in events)
    manifest = json.loads((run_dir / "manifest.json").read_text(encoding="utf-8"))
    assert set(manifest["artifacts"]) == {"report", "ontology", "validation"}
    again = asyncio.run(_tools(state)["generate_report"]())
    assert again["status"] == "completed" and again["artifacts"] == []
    assert len(events) == 3


def test_fail_run_marks_failed_then_refuses_terminal():
    state = _state()
    run_dir = build_run(settings.runs_dir, "VALIDATING", _run_id())
    asyncio.run(_tools(state)["open_run"](run_dir.name))
    result = asyncio.run(_tools(state)["fail_run"]("the ontology is unsalvageable"))
    assert result == {"status": "failed", "state": "FAILED"}
    assert asyncio.run(_tools(state)["fail_run"]("again"))["status"] == "error"


def test_audit_appends_tool_calls_jsonl():
    state = _state()
    run_dir = build_run(settings.runs_dir, "VALIDATING", _run_id())
    asyncio.run(_tools(state)["open_run"](run_dir.name))
    audit = make_audit(state)
    asyncio.run(audit(tool=SimpleNamespace(name="run_stage"), args={"stage": "extract_rules"},
                      tool_context=None, tool_response={"status": "stage_complete"}))
    rows = [json.loads(line) for line in
            (run_dir / "logs" / "tool-calls.jsonl").read_text(encoding="utf-8").splitlines()]
    assert len(rows) == 1 and rows[0]["tool"] == "run_stage"
    assert rows[0]["args"] == {"stage": "extract_rules"}
    assert rows[0]["status"] == "stage_complete" and rows[0]["ts"]


def test_audit_skips_an_unbound_conversation():
    state = _state()
    audit = make_audit(state)
    asyncio.run(audit(tool=SimpleNamespace(name="pipeline_status"), args={},
                      tool_context=None, tool_response={"status": "no_run"}))


def test_stage_agent_instruction_drops_the_frontmatter():
    instruction = build_stage_agent("rule-analyst").instruction
    assert instruction.lstrip().startswith("あなたは")
    assert "name: rule-analyst" not in instruction


def test_stage_agent_instruction_carries_the_declared_skills():
    # The .pi runtime loaded each agent's `skills:` frontmatter; ADK must do the same.
    instruction = build_stage_agent("ontology-engineer").instruction
    for skill in ("terminology-engineering", "owl-engineering", "axiom-provenance",
                  "minimal-repair"):
        assert f"# {skill}" in instruction
    assert "skills: terminology-engineering" not in instruction


def test_stage_agent_instruction_without_a_skills_line_has_no_skill_body():
    instruction = build_stage_agent("fidelity-auditor").instruction
    assert "# fidelity-audit" in instruction and "# axiom-provenance" in instruction
    assert "# minimal-repair" not in instruction


def test_oversized_packet_is_rejected_before_any_llm_call():
    with pytest.raises(PacketTooLarge):
        asyncio.run(run_stage_agent("rule-analyst", "x" * (MAX_PACKET_CHARS + 1)))


def test_generate_report_recovers_from_a_partial_publication(monkeypatch):
    state = _state()
    run_dir = build_run(settings.runs_dir, "COMPLETED", _run_id())
    final = run_dir / "validation" / "final"
    final.mkdir(parents=True)
    (final / "validation.json").write_text('{"passed": true, "results": []}')
    _record_events(monkeypatch)
    asyncio.run(_tools(state)["open_run"](run_dir.name))
    real_transition = agent_tools.transition

    async def flaky(run_dir_, verb, *args, **kwargs):
        if verb == "record-artifact" and args[0] == "ontology":
            raise RuntimeError("transition record-artifact failed")
        return await real_transition(run_dir_, verb, *args, **kwargs)

    monkeypatch.setattr(agent_tools, "transition", flaky)
    first = asyncio.run(_tools(state)["generate_report"]())
    assert first["status"] == "error" and "record-artifact" in first["detail"]
    monkeypatch.setattr(agent_tools, "transition", real_transition)
    second = asyncio.run(_tools(state)["generate_report"]())
    assert second["status"] == "completed"
    assert [item["title"] for item in second["artifacts"]] == [
        "Ontology (Turtle)", "Final validation report"]
    manifest = json.loads((run_dir / "manifest.json").read_text(encoding="utf-8"))
    assert set(manifest["artifacts"]) == {"report", "ontology", "validation"}


def test_open_run_refuses_a_run_bound_to_another_conversation():
    first, second = _state(), _state()
    run_dir = build_run(settings.runs_dir, "VALIDATING", _run_id())
    assert asyncio.run(_tools(first)["open_run"](run_dir.name))["status"] == "opened"
    refused = asyncio.run(_tools(second)["open_run"](run_dir.name))
    assert refused["status"] == "error" and "another conversation" in refused["detail"]


def test_surface_guard_tolerates_duplicate_awaiting_surfaces():
    state = _state()
    run_dir = build_run(settings.runs_dir, "VALIDATING", _run_id())
    asyncio.run(_tools(state)["open_run"](run_dir.name))
    first = asyncio.run(_tools(state)["request_human_review"]("How?", ["A", "B"]))
    _seed_duplicate_surface(state, run_dir.name)
    again = asyncio.run(_tools(state)["request_human_review"]("How?", ["A", "B"]))
    assert again["surface_id"] == first["surface_id"]


def test_request_approval_contains_a_malformed_review():
    state = _state()
    run_dir = build_run(settings.runs_dir, "AWAITING_APPROVAL", _run_id())
    malformed = {"items": [{"item_id": "RI-001", "rule_id": "BR-001",
                            "status": "NEEDS_REVIEW", "summary": "s",
                            "judgment_questions": [
                                {"ambiguity_id": "../evil", "question": "q",
                                 "interpretations": ["a"], "impact": "low"}]}]}
    (run_dir / "review" / "review.json").write_text(json.dumps(malformed))
    asyncio.run(_tools(state)["open_run"](run_dir.name))
    result = asyncio.run(_tools(state)["request_approval"]())
    assert result["status"] == "error" and "data path" in result["detail"]


def test_record_review_decision_rejects_a_non_object_decision():
    state = _state()
    run_dir = _needs_review_run(_run_id())
    (run_dir / "review" / "needs-review-decision.json").write_text('["not", "an object"]')
    asyncio.run(_tools(state)["open_run"](run_dir.name))
    result = asyncio.run(_tools(state)["record_review_decision"]())
    assert result["status"] == "error" and "not an object" in result["detail"]


def _seed_duplicate_surface(state: RunState, pipeline_run_id: str) -> None:
    async def seed():
        async with SessionLocal() as db:
            db.add(A2uiSurface(id=f"dup_{uuid.uuid4().hex[:8]}", run_id=state.run_id,
                               kind=SurfaceKind.CHOICE, question_id="q", question="How?",
                               options=[], pipeline_run_id=pipeline_run_id, definition=[]))
            await db.commit()
    asyncio.run(seed())


def _needs_review_run(run_id: str) -> Path:
    run_dir = settings.runs_dir / run_id
    (run_dir / "review").mkdir(parents=True)
    (run_dir / "logs").mkdir(parents=True)
    manifest = new_manifest(run_id)
    manifest["status"] = "NEEDS_REVIEW"
    manifest["current_stage"] = "needs_review"
    (run_dir / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False))
    return run_dir


def _record_events(monkeypatch) -> list:
    events: list = []

    class _Recorder:
        async def append(self, run_id, event) -> None:
            events.append(event)

    monkeypatch.setattr("app.pipeline.artifacts.event_log", _Recorder())
    return events


async def _load_surface(surface_id: str) -> A2uiSurface:
    async with SessionLocal() as db:
        return await db.get(A2uiSurface, surface_id)
