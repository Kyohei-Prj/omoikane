import asyncio
import json

from app.pipeline.stage_runner import run_stage

from run_fixture import (ASSERTIONS, FIDELITY_FAIL, FIDELITY_PASS, TTL, StubChild,
                         build_run, failure)
from run_fixture import _json


def _manifest(run_dir) -> dict:
    return json.loads((run_dir / "manifest.json").read_text(encoding="utf-8"))


def _reply(payload: dict) -> str:
    return json.dumps(payload, ensure_ascii=False)


def test_design_gate_pass_advances_to_audit(tmp_path):
    run_dir = build_run(tmp_path, state="DESIGNING_ONTOLOGY")
    child = StubChild(_reply({"assertions": ASSERTIONS, "ttl": TTL}))
    outcome = asyncio.run(run_stage(run_dir, "design_ontology", child))
    assert outcome["status"] == "stage_complete" and outcome["state"] == "AUDITING_FIDELITY"
    assert _manifest(run_dir)["status"] == "AUDITING_FIDELITY"


def test_design_gate_failure_synthesizes_a_ledger(tmp_path):
    run_dir = build_run(tmp_path, state="DESIGNING_ONTOLOGY")
    broken = [{**ASSERTIONS[0], "evidence": []}]
    child = StubChild(_reply({"assertions": broken, "ttl": TTL}))
    outcome = asyncio.run(run_stage(run_dir, "design_ontology", child))
    assert outcome["status"] == "repairing" and outcome["state"] == "REPAIRING"
    manifest = _manifest(run_dir)
    assert manifest["retry"]["context"] == "design"
    assert manifest["retry"]["failures"]["GATE-provenance"] == 1
    ledger = json.loads((run_dir / "validation" / "design-repair-01" / "diagnosis.json")
                        .read_text(encoding="utf-8"))
    synthesized = ledger["failures"][0]
    assert synthesized["repair"]["agent"] == "ontology-engineer"
    assert synthesized["repair"]["scope"] == "DEPENDENCY_CHAIN"
    assert synthesized["root_cause"]["category"] == "ONTOLOGY_ISSUE"
    assert "rules:" in child.last_packet and "glossary:" in child.last_packet


def test_audit_pass_freezes_and_advances(tmp_path):
    run_dir = build_run(tmp_path, state="AUDITING_FIDELITY")
    child = StubChild(_reply(FIDELITY_PASS))
    outcome = asyncio.run(run_stage(run_dir, "audit_fidelity", child))
    assert outcome["status"] == "stage_complete" and outcome["state"] == "GENERATING_SPARQL"
    assert "ontology_freeze" in _manifest(run_dir)


def test_audit_failure_routes_through_triage(tmp_path):
    run_dir = build_run(tmp_path, state="AUDITING_FIDELITY")
    child = StubChild(_reply(FIDELITY_FAIL))
    outcome = asyncio.run(run_stage(run_dir, "audit_fidelity", child))
    assert outcome["status"] == "repairing" and outcome["state"] == "REPAIRING"
    manifest = _manifest(run_dir)
    assert manifest["retry"]["context"] == "audit"
    assert manifest["retry"]["failures"]["FID-001"] == 1
    ledger = json.loads((run_dir / "fidelity" / "repair-01" / "failures.json")
                        .read_text(encoding="utf-8"))
    assert ledger["failures"][0]["repair"]["agent"] == "ontology-engineer"
    assert outcome["ledger"] == "fidelity/repair-01/failures.json"
    assert outcome["failures"][0]["failure_id"] == "FID-001"


def test_audit_unknown_kind_routes_to_human(tmp_path):
    run_dir = build_run(tmp_path, state="AUDITING_FIDELITY")
    finding = {**FIDELITY_FAIL["findings"][0], "kind": "novel_kind"}
    child = StubChild(_reply({"passed": False, "findings": [finding]}))
    outcome = asyncio.run(run_stage(run_dir, "audit_fidelity", child))
    assert outcome["status"] == "needs_review"
    assert _manifest(run_dir)["status"] == "NEEDS_REVIEW"


def test_audit_findings_renumber_across_rounds(tmp_path):
    run_dir = build_run(tmp_path, state="AUDITING_FIDELITY")
    _seed_previous_round(run_dir)
    round_two = {"passed": False, "findings": [
        {**FIDELITY_FAIL["findings"][0], "finding_id": "FID-001"},
        {**FIDELITY_FAIL["findings"][0], "finding_id": "FID-002"}]}
    child = StubChild(_reply(round_two))
    outcome = asyncio.run(run_stage(run_dir, "audit_fidelity", child))
    persisted = json.loads((run_dir / "fidelity" / "fidelity.json").read_text(encoding="utf-8"))
    assert [f["finding_id"] for f in persisted["findings"]] == ["FID-004", "FID-005"]
    assert outcome["state"] == "REPAIRING"
    assert (run_dir / "fidelity" / "repair-02" / "failures.json").is_file()
    assert _manifest(run_dir)["retry"]["failures"]["FID-004"] == 1


def _seed_previous_round(run_dir) -> None:
    _json(run_dir / "fidelity" / "fidelity.json",
          {"passed": False, "findings": [
              {**FIDELITY_FAIL["findings"][0], "finding_id": f"FID-00{i}"}
              for i in (1, 2, 3)]})
    _json(run_dir / "fidelity" / "repair-01" / "failures.json",
          {"failures": [failure(failure_id=f"FID-00{i}") for i in (1, 2, 3)]})
    manifest = _manifest(run_dir)
    manifest["retry"]["audit_attempts"] = 1
    (run_dir / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False),
                                           encoding="utf-8")