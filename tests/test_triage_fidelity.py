import json
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]

FIDELITY = {
    "passed": False,
    "findings": [
        {"finding_id": "FID-001", "kind": "unsupported_axiom",
         "detail": "AX-001 の根拠が原文に見つからない",
         "affected_artifact": {"type": "AXIOM", "id": "AX-001", "file": "ontology/ontology.ttl"}},
        {"finding_id": "FID-002", "kind": "missing_exception",
         "detail": "BR-004 の例外条件が公理で表現されていない",
         "affected_artifact": {"type": "RULE", "id": "BR-004"}},
        {"finding_id": "FID-003", "kind": "evidence_gap",
         "detail": "EV-002 の引用を原文と照合できない",
         "affected_artifact": {"type": "AXIOM", "id": "AX-002"}},
        {"finding_id": "FID-004", "kind": "unknown_kind",
         "detail": "路由表にない kind",
         "affected_artifact": {"type": "ONTOLOGY_TTL", "id": "ontology"}},
    ],
}


def write_run(tmp_path, fidelity) -> Path:
    path = tmp_path / "fidelity" / "fidelity.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(fidelity, ensure_ascii=False), encoding="utf-8")
    return tmp_path


def run_triage(run_dir, iteration="01") -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, "scripts/triage_fidelity.py", str(run_dir), iteration],
                          cwd=REPO_ROOT, capture_output=True, text=True)


def failures_of(run_dir, iteration="01") -> list:
    path = run_dir / "fidelity" / f"repair-{iteration}" / "failures.json"
    return json.loads(path.read_text(encoding="utf-8"))["failures"]


def test_routable_findings_become_fidelity_violation_failures(tmp_path):
    run_dir = write_run(tmp_path, FIDELITY)
    result = run_triage(run_dir)
    assert result.returncode == 0 and result.stdout.strip().endswith("OK")
    failures = failures_of(run_dir)
    assert [f["failure_id"] for f in failures] == ["FID-001", "FID-002", "FID-003", "FID-004"]
    assert all(f["failure_type"] == "FIDELITY_VIOLATION" for f in failures)


def test_routing_maps_kinds_to_agents(tmp_path):
    run_dir = write_run(tmp_path, FIDELITY)
    run_triage(run_dir)
    agents = {f["failure_id"]: f["repair"]["agent"] for f in failures_of(run_dir)}
    assert agents == {"FID-001": "ontology-engineer", "FID-002": "ontology-engineer",
                      "FID-003": "orchestrator", "FID-004": "human"}


def test_unknown_kind_failure_carries_human_escalation_instruction(tmp_path):
    run_dir = write_run(tmp_path, FIDELITY)
    run_triage(run_dir)
    repair = failures_of(run_dir)[3]["repair"]
    assert repair["agent"] == "human" and "人間裁定" in repair["instruction"]


def test_failure_output_passes_failure_schema(tmp_path):
    sys.path.insert(0, str(REPO_ROOT / "scripts"))
    from validate_artifact import collect_errors

    run_dir = write_run(tmp_path, FIDELITY)
    run_triage(run_dir)
    schema = json.loads((REPO_ROOT / "schemas" / "failure.schema.json").read_text(encoding="utf-8"))
    assert collect_errors(failures_of(run_dir), schema) == []


def test_invalid_fidelity_input_is_rejected(tmp_path):
    fidelity = json.loads(json.dumps(FIDELITY))
    del fidelity["findings"][0]["finding_id"]
    run_dir = write_run(tmp_path, fidelity)
    result = run_triage(run_dir)
    assert result.returncode == 1 and "FAILED" in result.stdout


def test_missing_fidelity_file_fails(tmp_path):
    result = run_triage(tmp_path)
    assert result.returncode == 1 and "FAILED" in result.stdout