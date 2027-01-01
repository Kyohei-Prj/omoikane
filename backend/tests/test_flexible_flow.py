"""The flexible flow's derived surface and executor seam. No LLM is contacted."""

import asyncio
import itertools
import json

from google.adk.tools import AgentTool

from app.agent.agenttool import stage_tool_name
from app.agent.factory import build_agent
from app.agent.flexible import (FLEXIBLE_PROMPT, make_escalate,
                                make_flexible_stage_execute, make_flexible_stage_tools)
from app.agent.tools import make_open_run, make_record_review_decision
from app.core.config import settings
from app.db.database import SessionLocal
from app.db.models import AgentRun, RunStatus, Thread
from app.pipeline.stages import STAGE_TABLE
from app.protocols.agui.converter import RunState

from run_fixture import StubChild, build_run

_SEQ = itertools.count(201)

# The cq schema gate runs for real, so the stub reply must conform to schemas/cq.schema.json.
CQ = {"cq_id": "CQ-001", "question": "申請者は申請を提出できるか", "related_rules": ["BR-001"],
      "expected_answer_type": "boolean", "required_concepts": ["申請者"],
      "expected_behavior": "申請が受理される", "knowledge_scope": "TBox",
      "requires_instance_data": False, "requires_reasoning": False}

FLEXIBLE_SURFACE = ["pipeline_status", "open_run", "stage_extract_rules", "stage_generate_cq",
                    "stage_define_terms", "stage_design_ontology", "stage_audit_fidelity",
                    "stage_generate_sparql", "run_validation", "diagnose", "run_repair",
                    "escalate", "request_approval", "request_human_review",
                    "record_review_decision", "generate_report", "propose_revision",
                    "fail_run"]


def _run_id() -> str:
    return f"RUN-20261231-{next(_SEQ):03d}"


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


def _tool_names(agent) -> list[str]:
    return [tool.name if isinstance(tool, AgentTool) else tool.__name__ for tool in agent.tools]


def _bind(state: RunState, run_dir) -> None:
    asyncio.run(make_open_run(state)(run_dir.name))


def test_stage_tools_derive_one_per_table_entry():
    stage_tools = make_flexible_stage_tools(RunState(run_id="chat", thread_id="t"))
    assert [tool.name for tool in stage_tools] == [stage_tool_name(spec)
                                                    for spec in STAGE_TABLE.values()]
    for tool, spec in zip(stage_tools, STAGE_TABLE.values()):
        assert spec.agent in tool.agent.description
        assert "No manifest state is required" in tool.agent.description
        assert [fn.__name__ for fn in tool.agent.tools] == ["execute_stage"]


def test_flexible_surface_uses_ungated_ops(monkeypatch):
    monkeypatch.setattr(settings, "orchestrator_flow", "flexible")
    agent = build_agent(RunState(run_id="chat", thread_id="t"))
    assert _tool_names(agent) == FLEXIBLE_SURFACE
    assert agent.after_tool_callback is not None


def test_execute_stage_runs_even_in_a_foreign_state():
    state = _state()
    run_dir = build_run(settings.runs_dir, "VALIDATING", _run_id())
    _bind(state, run_dir)
    child = StubChild(json.dumps({"cqs": [CQ]}))
    outcome = asyncio.run(make_flexible_stage_execute(
        state, STAGE_TABLE["generate_cq"], child)())
    assert outcome == {"status": "stage_complete", "stage": "generate_cq",
                       "state": "DEFINING_TERMS", "detail": "cqs_json: 1 items"}


def test_execute_stage_reruns_after_success():
    state = _state()
    run_dir = build_run(settings.runs_dir, "GENERATING_CQ", _run_id())
    _bind(state, run_dir)
    child = StubChild(json.dumps({"cqs": [CQ]}))
    execute = make_flexible_stage_execute(state, STAGE_TABLE["generate_cq"], child)
    assert asyncio.run(execute())["status"] == "stage_complete"
    assert asyncio.run(execute())["status"] == "stage_complete"


def test_escalate_feeds_record_review_decision():
    state = _state()
    run_dir = build_run(settings.runs_dir, "VALIDATING", _run_id())
    _bind(state, run_dir)
    assert asyncio.run(make_escalate(state)())["status"] == "needs_review"
    (run_dir / "review" / "needs-review-decision.json").write_text('{"choice": "abort"}',
                                                                   encoding="utf-8")
    outcome = asyncio.run(make_record_review_decision(state)())
    assert outcome["status"] == "recorded" and outcome["decision"] == "abort"


def test_prompt_names_every_stage_tool_and_outcome():
    for spec in STAGE_TABLE.values():
        assert stage_tool_name(spec) in FLEXIBLE_PROMPT
    for outcome in ("missing_inputs", "gate_failed", "audit_failed", "validation_failed",
                    "diagnosed", "contract_failed", "repaired", "needs_human",
                    "awaiting_user_input", "escalate", "request_approval", "generate_report",
                    "record_review_decision"):
        assert outcome in FLEXIBLE_PROMPT
    assert "next_tool" not in FLEXIBLE_PROMPT