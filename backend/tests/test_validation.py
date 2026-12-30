import asyncio
import json

from app.pipeline.scripts import transition
from app.pipeline.validation import (diagnose_validation_failure, next_iteration,
                                     run_validation_cycle)

from run_fixture import StubChild, build_run, failure, failures_reply


def _status(run_dir) -> str:
    return json.loads((run_dir / "manifest.json").read_text(encoding="utf-8"))["status"]


def _manifest(run_dir) -> dict:
    return json.loads((run_dir / "manifest.json").read_text(encoding="utf-8"))


def _seed_iteration(run_dir, iteration: int = 1) -> None:
    iter_dir = run_dir / "validation" / f"iteration-{iteration:02d}"
    iter_dir.mkdir(parents=True, exist_ok=True)
    report = {"iteration": iteration, "passed": False, "results": [
        {"validation_id": "VAL-SHACL-001", "validator": "SHACL", "target_id": None,
         "status": "FAILED", "failure_type": "STRUCTURE_CONSTRAINT_VIOLATION",
         "details": {}}]}
    (iter_dir / "validation.json").write_text(json.dumps(report, ensure_ascii=False),
                                              encoding="utf-8")


def test_passing_fixture_completes(tmp_path):
    run_dir = build_run(tmp_path)
    outcome = asyncio.run(run_validation_cycle(run_dir))
    assert outcome["status"] == "completed" and outcome["state"] == "COMPLETED"
    assert _status(run_dir) == "COMPLETED"
    final = json.loads((run_dir / "validation" / "final" / "validation.json")
                       .read_text(encoding="utf-8"))
    assert final["passed"] is True and final["iteration"] == 1


def test_iteration_numbering_continues(tmp_path):
    run_dir = build_run(tmp_path)
    (run_dir / "validation" / "iteration-01").mkdir()
    assert next_iteration(run_dir) == 2
    outcome = asyncio.run(run_validation_cycle(run_dir))
    assert outcome["iteration"] == 2
    assert (run_dir / "validation" / "iteration-02" / "validation.json").is_file()


def test_failing_fixture_reports_validation_failed(tmp_path):
    run_dir = build_run(tmp_path)
    ttl_path = run_dir / "ontology" / "ontology.ttl"
    ttl_path.write_text(ttl_path.read_text(encoding="utf-8")
                        .replace('    ex:axiomId "AX-0001" ;\n', ""), encoding="utf-8")
    outcome = asyncio.run(run_validation_cycle(run_dir))
    assert outcome["status"] == "validation_failed" and _status(run_dir) == "VALIDATING"
    report = json.loads((run_dir / "validation" / "iteration-01" / "validation.json")
                        .read_text(encoding="utf-8"))
    assert report["passed"] is False and outcome["failures"]
    assert not (run_dir / "validation" / "final").exists()


def test_cycle_refuses_out_of_state(tmp_path):
    run_dir = build_run(tmp_path, state="DESIGNING_ONTOLOGY")
    outcome = asyncio.run(run_validation_cycle(run_dir))
    assert outcome == {"status": "state_mismatch", "expected": "VALIDATING",
                       "actual": "DESIGNING_ONTOLOGY"}


def test_diagnose_runs_while_still_validating(tmp_path):
    run_dir = build_run(tmp_path)
    _seed_iteration(run_dir)
    observed = {}
    child = StubChild(failures_reply(failure()))
    child.on_call = lambda: observed.update(status=_status(run_dir))
    outcome = asyncio.run(diagnose_validation_failure(run_dir, child))
    assert observed["status"] == "VALIDATING"
    assert outcome["status"] == "repairing" and outcome["state"] == "REPAIRING"
    manifest = _manifest(run_dir)
    assert manifest["status"] == "REPAIRING"
    assert manifest["retry"]["context"] == "validation"
    assert manifest["retry"]["failures"]["FAIL-001"] == 1
    ledger = json.loads((run_dir / "validation" / "iteration-01" / "diagnosis.json")
                        .read_text(encoding="utf-8"))
    assert ledger["failures"][0]["failure_id"] == "FAIL-001"
    assert outcome["ledger"] == "validation/iteration-01/diagnosis.json"


def test_diagnose_packet_inlines_the_run_artifacts(tmp_path):
    run_dir = build_run(tmp_path)
    _seed_iteration(run_dir)
    child = StubChild(failures_reply(failure()))
    asyncio.run(diagnose_validation_failure(run_dir, child))
    assert child.calls[0][0] == "validation-analyst"
    for field in ("validation_report", "rules", "cqs", "assertions", "ttl", "queries"):
        assert f"\n\n{field}:\n" in child.last_packet


def test_repeat_failure_tracking_counts_the_same_id(tmp_path):
    run_dir = build_run(tmp_path)
    child = StubChild(failures_reply(failure()))
    for iteration in (1, 2):
        _seed_iteration(run_dir, iteration)
        asyncio.run(diagnose_validation_failure(run_dir, child))
        asyncio.run(transition(run_dir, "repair_complete"))
    assert _manifest(run_dir)["retry"]["failures"]["FAIL-001"] == 2
    assert _status(run_dir) == "VALIDATING"


def test_third_identical_failure_routes_to_needs_review(tmp_path):
    run_dir = build_run(tmp_path)
    child = StubChild(failures_reply(failure()))
    for iteration in (1, 2, 3):
        _seed_iteration(run_dir, iteration)
        asyncio.run(diagnose_validation_failure(run_dir, child))
        if iteration < 3:
            asyncio.run(transition(run_dir, "repair_complete"))
    assert _status(run_dir) == "NEEDS_REVIEW"


def test_frozen_guard_routes_ontology_issue_to_needs_review(tmp_path):
    run_dir = build_run(tmp_path)
    _seed_iteration(run_dir)
    child = StubChild(failures_reply(failure(category="ONTOLOGY_ISSUE",
                                             agent="ontology-engineer",
                                             artifact_type="ONTOLOGY_TTL",
                                             target="ontology.ttl")))
    outcome = asyncio.run(diagnose_validation_failure(run_dir, child))
    assert outcome["status"] == "needs_review" and _status(run_dir) == "NEEDS_REVIEW"
    assert (run_dir / "validation" / "iteration-01" / "diagnosis.json").is_file()


def test_terminology_issue_is_also_guarded(tmp_path):
    run_dir = build_run(tmp_path)
    _seed_iteration(run_dir)
    child = StubChild(failures_reply(failure(category="TERMINOLOGY_ISSUE",
                                             agent="ontology-engineer")))
    outcome = asyncio.run(diagnose_validation_failure(run_dir, child))
    assert outcome["status"] == "needs_review" and _status(run_dir) == "NEEDS_REVIEW"


def test_human_route_stops_before_repair(tmp_path):
    run_dir = build_run(tmp_path)
    _seed_iteration(run_dir)
    child = StubChild(failures_reply(failure(agent="human")))
    outcome = asyncio.run(diagnose_validation_failure(run_dir, child))
    assert outcome["status"] == "needs_review" and _status(run_dir) == "NEEDS_REVIEW"


def test_infra_issue_stops_at_diagnosis(tmp_path):
    run_dir = build_run(tmp_path)
    _seed_iteration(run_dir)
    child = StubChild(failures_reply(failure(category="VALIDATION_INFRA_ISSUE",
                                             agent="orchestrator")))
    outcome = asyncio.run(diagnose_validation_failure(run_dir, child))
    assert outcome["status"] == "needs_review" and _status(run_dir) == "NEEDS_REVIEW"


def test_empty_failures_list_is_a_contract_failure(tmp_path):
    run_dir = build_run(tmp_path)
    _seed_iteration(run_dir)
    outcome = asyncio.run(diagnose_validation_failure(run_dir, StubChild(failures_reply())))
    assert outcome["status"] == "contract_failed" and _status(run_dir) == "VALIDATING"
    assert not (run_dir / "validation" / "iteration-01" / "diagnosis.json").exists()


def test_garbage_reply_is_a_contract_failure(tmp_path):
    run_dir = build_run(tmp_path)
    _seed_iteration(run_dir)
    child = StubChild("sorry, I cannot diagnose this")
    outcome = asyncio.run(diagnose_validation_failure(run_dir, child))
    assert outcome["status"] == "contract_failed" and _status(run_dir) == "VALIDATING"
    assert not (run_dir / "validation" / "iteration-01" / "diagnosis.json").exists()


def test_malformed_failures_fail_the_schema_gate(tmp_path):
    run_dir = build_run(tmp_path)
    _seed_iteration(run_dir)
    child = StubChild(failures_reply({"failure_id": "FAIL-001"}))
    outcome = asyncio.run(diagnose_validation_failure(run_dir, child))
    assert outcome["status"] == "contract_failed" and _status(run_dir) == "VALIDATING"
    assert not (run_dir / "validation" / "iteration-01" / "diagnosis.json").exists()


def test_diagnose_refuses_out_of_state(tmp_path):
    run_dir = build_run(tmp_path, state="AUDITING_FIDELITY")
    outcome = asyncio.run(diagnose_validation_failure(run_dir, StubChild("{}")))
    assert outcome["status"] == "state_mismatch" and outcome["actual"] == "AUDITING_FIDELITY"


def test_diagnose_without_an_iteration_is_a_contract_failure(tmp_path):
    run_dir = build_run(tmp_path)
    outcome = asyncio.run(diagnose_validation_failure(run_dir, StubChild("{}")))
    assert outcome["status"] == "contract_failed"
    assert "no validation iteration" in outcome["detail"]