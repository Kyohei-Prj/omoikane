import asyncio
import json

from app.pipeline.diagnosis import write_diagnosis
from app.pipeline.repair import run_repair
from app.pipeline.scripts import transition

from run_fixture import (ASSERTIONS, QUERY_RQ, StubChild, build_run, failure,
                         failures_reply)


def _status(run_dir) -> str:
    return json.loads((run_dir / "manifest.json").read_text(encoding="utf-8"))["status"]


def _assertions(run_dir) -> list:
    return json.loads((run_dir / "ontology" / "assertions.json").read_text(encoding="utf-8"))


async def _design_round(tmp_path, *failures: dict):
    run_dir = build_run(tmp_path, state="DESIGNING_ONTOLOGY")
    await transition(run_dir, "design_failed", failures[0]["failure_id"])
    ledger = run_dir / "validation" / "design-repair-01" / "diagnosis.json"
    await write_diagnosis(ledger, list(failures), run_dir=run_dir, tag="test")
    return run_dir, ledger


def test_axiom_patch_repairs_and_routes_by_context(tmp_path):
    run_dir, _ = asyncio.run(_design_round(
        tmp_path, failure(category="ONTOLOGY_ISSUE", agent="ontology-engineer",
                          artifact_type="AXIOM", target="AX-0001")))
    evidence = {**ASSERTIONS[0]["evidence"][0], "position": {"line": 1}}
    patched = [{**ASSERTIONS[0], "evidence": [evidence]}]
    child = StubChild(json.dumps({"upsert_axioms": patched, "remove_axiom_ids": []}))
    outcome = asyncio.run(run_repair(run_dir, child))
    assert outcome["status"] == "repaired" and outcome["state"] == "AUDITING_FIDELITY"
    assert child.calls[0][0] == "ontology-engineer"
    assert "minimal_repair_policy" in child.last_packet
    assert "regression_tests" in child.last_packet
    assert _assertions(run_dir)[0]["evidence"][0]["position"] == {"line": 1}
    assert (run_dir / "validation" / "design-repair-01" / "repair" / "FAIL-001"
            / "patch.json").is_file()


def test_audit_ledger_repairs_back_to_auditing(tmp_path):
    run_dir = build_run(tmp_path, state="AUDITING_FIDELITY")
    asyncio.run(transition(run_dir, "audit_failed", "FID-001"))
    ledger = run_dir / "fidelity" / "repair-01" / "failures.json"
    asyncio.run(write_diagnosis(ledger, [failure(failure_id="FID-001",
                                                 category="ONTOLOGY_ISSUE",
                                                 agent="ontology-engineer",
                                                 artifact_type="AXIOM",
                                                 target="AX-0001")],
                                run_dir=run_dir, tag="test"))
    child = StubChild(json.dumps({"upsert_axioms": ASSERTIONS, "remove_axiom_ids": []}))
    outcome = asyncio.run(run_repair(run_dir, child))
    assert outcome["status"] == "repaired" and outcome["state"] == "AUDITING_FIDELITY"


def test_gate_failure_bounces_back_once_with_the_rejection(tmp_path):
    run_dir, _ = asyncio.run(_design_round(
        tmp_path, failure(category="ONTOLOGY_ISSUE", agent="ontology-engineer",
                          artifact_type="ONTOLOGY_TTL", target="ontology.ttl")))
    bad = {"upsert_axioms": ASSERTIONS, "remove_axiom_ids": [], "ttl": "not turtle at all"}
    good = {"upsert_axioms": ASSERTIONS, "remove_axiom_ids": []}
    child = StubChild(json.dumps(bad), json.dumps(good))
    outcome = asyncio.run(run_repair(run_dir, child))
    assert outcome["status"] == "repaired" and _status(run_dir) == "AUDITING_FIDELITY"
    assert len(child.calls) == 2
    assert "previous_attempt_rejected_by_gate" in child.last_packet
    assert (run_dir / "logs" / "agent-reply-repair-FAIL-001.txt").is_file()
    assert (run_dir / "logs" / "agent-reply-repair-FAIL-001-retry.txt").is_file()


def test_non_target_axiom_change_fails_the_diff_gate_and_restores(tmp_path):
    run_dir, _ = asyncio.run(_design_round(
        tmp_path, failure(category="ONTOLOGY_ISSUE", agent="ontology-engineer",
                          artifact_type="AXIOM", target="AX-9999")))
    changed = [{**ASSERTIONS[0],
                "generation": {"agent": "ontology-engineer", "run_id": "RUN-CHANGED"}}]
    child = StubChild(json.dumps({"upsert_axioms": changed}))
    outcome = asyncio.run(run_repair(run_dir, child))
    assert outcome["status"] == "repair_gate_failed" and _status(run_dir) == "REPAIRING"
    assert len(child.calls) == 2
    assert _assertions(run_dir) == ASSERTIONS


def test_sparql_repair_routes_back_to_validating(tmp_path):
    run_dir = build_run(tmp_path)
    asyncio.run(transition(run_dir, "validation_failed", "FAIL-001"))
    ledger = run_dir / "validation" / "iteration-01" / "diagnosis.json"
    asyncio.run(write_diagnosis(ledger, [failure(category="SPARQL_ISSUE",
                                                 agent="query-engineer",
                                                 artifact_type="SPARQL_QUERY",
                                                 target="SQ-001")],
                                run_dir=run_dir, tag="test"))
    repaired_query = {"query_id": "SQ-001", "cq_id": "CQ-001",
                      "sparql": "# repaired\n" + QUERY_RQ,
                      "expected_result_type": "boolean", "expected_columns": [],
                      "result_assertions": [{"type": "expected_boolean", "value": True}]}
    child = StubChild(json.dumps({"queries": [repaired_query]}, ensure_ascii=False))
    outcome = asyncio.run(run_repair(run_dir, child))
    assert outcome["status"] == "repaired" and outcome["state"] == "VALIDATING"
    rq = (run_dir / "sparql" / "SQ-001.rq").read_text(encoding="utf-8")
    assert rq.startswith("# repaired\n")
    queries = json.loads((run_dir / "sparql" / "queries.json").read_text(encoding="utf-8"))
    assert queries[0]["file"] == "sparql/SQ-001.rq" and "sparql" not in queries[0]


def test_blocked_ledger_never_repairs(tmp_path):
    run_dir = build_run(tmp_path)
    asyncio.run(transition(run_dir, "validation_failed", "FAIL-001"))
    ledger = run_dir / "validation" / "iteration-01" / "diagnosis.json"
    asyncio.run(write_diagnosis(ledger, [
        failure(failure_id="FAIL-001"),
        failure(failure_id="FAIL-002", category="ONTOLOGY_ISSUE",
                agent="ontology-engineer", artifact_type="ONTOLOGY_TTL",
                target="ontology.ttl")], run_dir=run_dir, tag="test"))
    child = StubChild("{}")
    outcome = asyncio.run(run_repair(run_dir, child))
    assert outcome["status"] == "needs_human" and _status(run_dir) == "NEEDS_REVIEW"
    assert child.calls == []
    assert _assertions(run_dir) == ASSERTIONS


def test_orchestrator_route_gets_isolation_evidence_then_needs_review(tmp_path):
    run_dir = build_run(tmp_path)
    asyncio.run(transition(run_dir, "validation_failed", "FAIL-001"))
    ledger = run_dir / "validation" / "iteration-01" / "diagnosis.json"
    asyncio.run(write_diagnosis(ledger, [failure(category="VALIDATION_INFRA_ISSUE",
                                                 agent="orchestrator",
                                                 artifact_type="VALIDATION_SCRIPT",
                                                 target="validate_shacl.py")],
                                run_dir=run_dir, tag="test"))
    child = StubChild("{}")
    outcome = asyncio.run(run_repair(run_dir, child))
    assert outcome["status"] == "needs_human" and _status(run_dir) == "NEEDS_REVIEW"
    assert (run_dir / "logs" / "isolate-evidence.txt").is_file()
    assert child.calls == []


def test_garbage_repair_reply_is_a_contract_failure(tmp_path):
    run_dir, _ = asyncio.run(_design_round(
        tmp_path, failure(category="ONTOLOGY_ISSUE", agent="ontology-engineer",
                          artifact_type="ONTOLOGY_TTL", target="ontology.ttl")))
    child = StubChild("I cannot patch this")
    outcome = asyncio.run(run_repair(run_dir, child))
    assert outcome["status"] == "contract_failed" and _status(run_dir) == "REPAIRING"
    assert len(child.calls) == 1
    assert _assertions(run_dir) == ASSERTIONS


def test_repair_refuses_out_of_state(tmp_path):
    run_dir = build_run(tmp_path)
    outcome = asyncio.run(run_repair(run_dir, StubChild("{}")))
    assert outcome == {"status": "state_mismatch", "expected": "REPAIRING",
                       "actual": "VALIDATING"}


def test_missing_ledger_is_an_error(tmp_path):
    run_dir = build_run(tmp_path)
    asyncio.run(transition(run_dir, "validation_failed", "FAIL-001"))
    outcome = asyncio.run(run_repair(run_dir, StubChild("{}")))
    assert outcome["status"] == "error" and "no iteration-*" in outcome["detail"]