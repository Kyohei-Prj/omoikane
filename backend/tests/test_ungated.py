"""Ungated ops against the real scripts: a scripted child stands in for the stage LLMs.
The flexible flow's contract is that manifest state never gates an op and every failure
comes back as data the orchestrator can act on."""

import asyncio
import json

from app.pipeline import ungated
from app.pipeline.diagnosis import write_diagnosis

from run_fixture import (FIDELITY_FAIL, QUERY_RQ, StubChild, build_run, failure,
                         failures_reply)

CQ = {"cq_id": "CQ-001", "question": "申請者は申請を提出できるか", "related_rules": ["BR-001"],
      "expected_answer_type": "boolean", "required_concepts": ["申請者"],
      "expected_behavior": "申請が受理される", "knowledge_scope": "TBox",
      "requires_instance_data": False, "requires_reasoning": False}


def _status(run_dir) -> str:
    return json.loads((run_dir / "manifest.json").read_text(encoding="utf-8"))["status"]


def _seed_iteration(run_dir) -> None:
    iter_dir = run_dir / "validation" / "iteration-01"
    iter_dir.mkdir(parents=True, exist_ok=True)
    report = {"iteration": 1, "passed": False, "results": [
        {"validation_id": "VAL-SHACL-001", "validator": "SHACL", "target_id": None,
         "status": "FAILED", "failure_type": "STRUCTURE_CONSTRAINT_VIOLATION",
         "details": {}}]}
    (iter_dir / "validation.json").write_text(json.dumps(report, ensure_ascii=False),
                                              encoding="utf-8")


def test_stage_runs_in_any_state_and_records_progress(tmp_path):
    run_dir = build_run(tmp_path)
    child = StubChild(json.dumps({"cqs": [CQ]}, ensure_ascii=False))
    outcome = asyncio.run(ungated.run_stage(run_dir, "generate_cq", child))
    assert outcome["status"] == "stage_complete" and outcome["state"] == "DEFINING_TERMS"
    assert _status(run_dir) == "DEFINING_TERMS"


def test_missing_inputs_returns_data_without_calling_agent(tmp_path):
    run_dir = build_run(tmp_path)
    (run_dir / "rules" / "rules.json").unlink()
    child = StubChild("{}")
    outcome = asyncio.run(ungated.run_stage(run_dir, "generate_cq", child))
    assert outcome["status"] == "missing_inputs" and "rules" in outcome["detail"]
    assert child.calls == []


def test_audit_failure_triages_and_returns_ledger(tmp_path):
    run_dir = build_run(tmp_path, state="AUDITING_FIDELITY")
    child = StubChild(json.dumps(FIDELITY_FAIL, ensure_ascii=False))
    outcome = asyncio.run(ungated.run_stage(run_dir, "audit_fidelity", child))
    assert outcome["status"] == "audit_failed"
    assert outcome["failures"][0]["repair_agent"] == "ontology-engineer"
    assert (run_dir / outcome["ledger"]).is_file()
    assert _status(run_dir) == "AUDITING_FIDELITY"


def test_design_gate_failure_returns_synthesized_ledger(tmp_path):
    run_dir = build_run(tmp_path, state="DESIGNING_ONTOLOGY")
    child = StubChild(json.dumps({"assertions": [], "ttl": "<<< not turtle"}))
    outcome = asyncio.run(ungated.run_stage(run_dir, "design_ontology", child))
    assert outcome["status"] == "gate_failed" and outcome["ledger"].endswith("diagnosis.json")
    assert (run_dir / outcome["ledger"]).is_file()
    assert _status(run_dir) == "DESIGNING_ONTOLOGY"


def test_validation_pass_records_completed(tmp_path):
    run_dir = build_run(tmp_path)
    outcome = asyncio.run(ungated.run_validation(run_dir))
    assert outcome["status"] == "completed" and _status(run_dir) == "COMPLETED"


def test_diagnose_schema_violation_is_data_and_retry_succeeds(tmp_path):
    run_dir = build_run(tmp_path)
    _seed_iteration(run_dir)
    bad = {**failure(), "root_cause": {"category": "CQ_ISSUE", "confidence": "high",
                                       "reason": "test"}}
    child = StubChild(failures_reply(bad), failures_reply(failure()))
    first = asyncio.run(ungated.diagnose(run_dir, child))
    assert first["status"] == "contract_failed" and "schema" in first["detail"]
    assert _status(run_dir) == "VALIDATING"
    second = asyncio.run(ungated.diagnose(run_dir, child))
    assert second["status"] == "diagnosed"
    assert (run_dir / "validation" / "iteration-01" / "diagnosis.json").is_file()


def test_repair_uses_explicit_ledger_without_context(tmp_path):
    run_dir = build_run(tmp_path)
    ledger_rel = "validation/iteration-01/diagnosis.json"
    repaired = failure(category="SPARQL_ISSUE", agent="query-engineer",
                       artifact_type="SPARQL_QUERY", target="SQ-001")
    asyncio.run(write_diagnosis(run_dir / ledger_rel, [repaired], run_dir=run_dir, tag="test"))
    query = {"query_id": "SQ-001", "cq_id": "CQ-001", "sparql": "# repaired\n" + QUERY_RQ,
             "expected_result_type": "boolean", "expected_columns": [],
             "result_assertions": [{"type": "expected_boolean", "value": True}]}
    child = StubChild(json.dumps({"queries": [query]}, ensure_ascii=False))
    outcome = asyncio.run(ungated.run_repair(run_dir, ledger_rel, child))
    assert outcome["status"] == "repaired" and outcome["state"] == "VALIDATING"
    rq = (run_dir / "sparql" / "SQ-001.rq").read_text(encoding="utf-8")
    assert rq.startswith("# repaired")


def test_repair_rejects_ledger_outside_run(tmp_path):
    run_dir = build_run(tmp_path)
    outcome = asyncio.run(ungated.run_repair(run_dir, "../../etc/passwd", StubChild("{}")))
    assert outcome["status"] == "error" and "no ledger" in outcome["detail"]


def test_unknown_artifact_type_blocks_to_needs_review(tmp_path):
    run_dir = build_run(tmp_path)
    ledger_rel = "validation/iteration-01/diagnosis.json"
    unknown = failure(category="SHACL_ISSUE", agent="human",
                      artifact_type="SHACL_SHAPE", target="shapes")
    asyncio.run(write_diagnosis(run_dir / ledger_rel, [unknown], run_dir=run_dir, tag="test"))
    child = StubChild("{}")
    outcome = asyncio.run(ungated.run_repair(run_dir, ledger_rel, child))
    assert outcome["status"] == "needs_human" and _status(run_dir) == "NEEDS_REVIEW"
    assert child.calls == []


def test_escalate_records_needs_review(tmp_path):
    run_dir = build_run(tmp_path)
    outcome = asyncio.run(ungated.escalate(run_dir))
    assert outcome["status"] == "needs_review" and _status(run_dir) == "NEEDS_REVIEW"