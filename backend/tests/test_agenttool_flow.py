"""The agenttool flow's derived surface and executor seam. No LLM is contacted."""

import asyncio
import itertools
import json
from types import SimpleNamespace

from google.adk.tools import AgentTool

from app.agent.agenttool import (AGENTTOOL_PROMPT, make_stage_execute, make_stage_tools,
                                 stage_tool_name)
from app.agent.factory import build_agent
from app.agent.tools import make_audit, make_open_run, make_pipeline_status
from app.core.config import settings
from app.db.database import SessionLocal
from app.db.models import AgentRun, RunStatus, Thread
from app.pipeline.stages import STAGE_TABLE
from app.protocols.agui.converter import RunState

from run_fixture import StubChild, build_run

_SEQ = itertools.count(101)

# The cq schema gate runs for real, so the stub reply must conform to schemas/cq.schema.json.
CQ = {"cq_id": "CQ-001", "question": "申請者は申請を提出できるか", "related_rules": ["BR-001"],
      "expected_answer_type": "boolean", "required_concepts": ["申請者"],
      "expected_behavior": "申請が受理される", "knowledge_scope": "TBox",
      "requires_instance_data": False, "requires_reasoning": False}

AGENTTOOL_SURFACE = ["pipeline_status", "open_run", "stage_extract_rules", "stage_generate_cq",
                     "stage_define_terms", "stage_design_ontology", "stage_audit_fidelity",
                     "stage_generate_sparql", "run_validation_cycle",
                     "diagnose_validation_failure", "run_repair", "request_approval",
                     "request_human_review", "record_review_decision", "generate_report",
                     "propose_revision", "fail_run"]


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
    stage_tools = make_stage_tools(RunState(run_id="chat", thread_id="t"))
    assert [tool.name for tool in stage_tools] == [stage_tool_name(spec)
                                                   for spec in STAGE_TABLE.values()]
    for tool, spec in zip(stage_tools, STAGE_TABLE.values()):
        assert tool.agent.name == stage_tool_name(spec)
        assert spec.agent in tool.agent.description
        assert spec.expect_state in tool.agent.description
        assert spec.on_success.expect_state in tool.agent.description
        assert [fn.__name__ for fn in tool.agent.tools] == ["execute_stage"]


def test_agenttool_surface_swaps_run_stage_for_six_agents(monkeypatch):
    monkeypatch.setattr(settings, "orchestrator_flow", "agenttool")
    agent = build_agent(RunState(run_id="chat", thread_id="t"))
    assert _tool_names(agent) == AGENTTOOL_SURFACE
    assert "run_stage" not in _tool_names(agent)
    assert agent.after_tool_callback is not None


def test_execute_stage_completes_a_real_stage_with_a_stub_child():
    state = _state()
    run_dir = build_run(settings.runs_dir, "GENERATING_CQ", _run_id())
    _bind(state, run_dir)
    child = StubChild(json.dumps({"cqs": [CQ]}))
    outcome = asyncio.run(make_stage_execute(state, STAGE_TABLE["generate_cq"], child)())
    assert outcome == {"status": "stage_complete", "stage": "generate_cq",
                       "state": "DEFINING_TERMS", "detail": "cqs_json: 1 items"}


def test_execute_stage_refuses_a_wrong_state():
    state = _state()
    run_dir = build_run(settings.runs_dir, "VALIDATING", _run_id())
    _bind(state, run_dir)
    result = asyncio.run(make_stage_execute(state, STAGE_TABLE["generate_cq"],
                                            StubChild("{}"))())
    assert result["status"] == "state_mismatch"
    assert result["expected"] == "GENERATING_CQ" and result["actual"] == "VALIDATING"


def test_stage_tool_resubmission_after_success_is_refused():
    state = _state()
    run_dir = build_run(settings.runs_dir, "GENERATING_CQ", _run_id())
    _bind(state, run_dir)
    child = StubChild(json.dumps({"cqs": [CQ]}))
    execute = make_stage_execute(state, STAGE_TABLE["generate_cq"], child)
    assert asyncio.run(execute())["status"] == "stage_complete"
    again = asyncio.run(execute())
    assert again["status"] == "state_mismatch" and again["expected"] == "GENERATING_CQ"


def test_prompt_routes_every_state_to_its_stage_tool():
    for spec in STAGE_TABLE.values():
        assert stage_tool_name(spec) in AGENTTOOL_PROMPT
        assert spec.expect_state in AGENTTOOL_PROMPT
    assert "next_tool" not in AGENTTOOL_PROMPT


def test_audit_reads_status_from_a_json_text_response():
    state = _state()
    run_dir = build_run(settings.runs_dir, "VALIDATING", _run_id())
    _bind(state, run_dir)
    audit = make_audit(state)
    for response in ('{"status": "stage_complete"}', "the stage finished, I think",
                     {"status": "state_mismatch"}):
        asyncio.run(audit(tool=SimpleNamespace(name="stage_generate_cq"),
                          args={"request": "generate_cq"}, tool_context=None,
                          tool_response=response))
    rows = [json.loads(line) for line in
            (run_dir / "logs" / "tool-calls.jsonl").read_text(encoding="utf-8").splitlines()]
    assert [row["status"] for row in rows] == ["stage_complete", None, "state_mismatch"]


def test_status_without_hint_omits_next_tool():
    state = _state()
    run_dir = build_run(settings.runs_dir, "VALIDATING", _run_id())
    _bind(state, run_dir)
    hintless = asyncio.run(make_pipeline_status(state, with_hint=False)())
    assert hintless["state"] == "VALIDATING" and "next_tool" not in hintless
    hinted = asyncio.run(make_pipeline_status(state)())
    assert hinted["next_tool"] == "run_validation_cycle()"
