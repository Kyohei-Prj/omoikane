import json
import subprocess
import sys
from pathlib import Path

from docx import Document

from state.manifest import new_manifest
from state.state_machine import PipelineState, RunMachine

REPO_ROOT = Path(__file__).resolve().parents[1]

JAPANESE_LINES = ["申請者は申請を提出できる。", "却下された申請は確定できない。"]
RULES = [{"rule_id": "BR-001", "statement": JAPANESE_LINES[0], "evidence_ids": ["EV-001"]}]
CQS = [{"cq_id": "CQ-001", "related_rules": ["BR-001"], "required_concepts": ["申請者"]}]
GLOSSARY = [{"term": "申請者", "definition": "承認を申請する者。"}]
ASSERTIONS = [{
    "axiom_id": "AX-0001", "axiom_type": "Declaration", "subject": "ex:Applicant",
    "predicate": "rdf:type", "object": "owl:Class", "derived_from": ["BR-001"],
    "evidence": [{"evidence_id": "EV-001", "kind": "BUSINESS_EVIDENCE",
                  "citation": JAPANESE_LINES[0]}],
    "generation": {"agent": "ontology-engineer", "run_id": "RUN-E2E"},
}]
TTL = """@prefix ex:   <https://example.org/ontology/> .
@prefix owl:  <http://www.w3.org/2002/07/owl#> .
@prefix rdf:  <http://www.w3.org/1999/02/22-rdf-syntax-ns#> .

ex:Applicant a owl:Class .

ex:AX0001 a owl:Axiom ;
    owl:annotatedSource ex:Applicant ;
    owl:annotatedProperty rdf:type ;
    owl:annotatedTarget owl:Class ;
    ex:axiomId "AX-0001" ;
    ex:derivedFromRule ex:BR001 .
"""
FIDELITY_PASS = {"passed": True, "findings": []}
FIDELITY_FAIL = {"passed": False, "findings": [
    {"finding_id": "FID-001", "kind": "missing_exception",
     "detail": f"「{JAPANESE_LINES[1]}」の例外条件が公理で表現されていない。",
     "affected_artifact": {"type": "RULE", "id": "BR-001"}}]}


def _run(script: str, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, f"scripts/{script}", *args],
                          cwd=REPO_ROOT, capture_output=True, text=True)


def _write(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = data if isinstance(data, str) else json.dumps(data, ensure_ascii=False)
    path.write_text(text, encoding="utf-8")


def _write_docx(path: Path, lines: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    document = Document()
    for line in lines:
        document.add_paragraph(line)
    document.save(path)


def _ingest(run_dir: Path) -> Path:
    source = run_dir / "input" / "rules.docx"
    _write_docx(source, JAPANESE_LINES)
    _extract_and_normalize(run_dir, source)
    return run_dir / "normalized" / "source.txt"


def _extract_and_normalize(run_dir: Path, source: Path) -> None:
    raw = run_dir / "input" / "extracted.txt"
    normalized = run_dir / "normalized" / "source.txt"
    normalized.parent.mkdir(parents=True, exist_ok=True)
    assert _run("ingest/extract_docx.py", str(source), str(raw)).returncode == 0
    assert _run("ingest/normalize_text.py", str(raw), str(normalized)).returncode == 0


def _write_artifacts(run_dir: Path, assertions=ASSERTIONS) -> None:
    _write(run_dir / "rules" / "rules.json", RULES)
    _write(run_dir / "cqs" / "cqs.json", CQS)
    _write(run_dir / "terminology" / "glossary.json", GLOSSARY)
    _write(run_dir / "ontology" / "assertions.json", assertions)
    _write(run_dir / "ontology" / "ontology.ttl", TTL)


def _machine_at(run_dir: Path, state: PipelineState) -> RunMachine:
    machine = RunMachine(new_manifest("RUN-E2E"))
    while machine.manifest["status"] != state:
        _step(machine)
    return machine


def _step(machine: RunMachine) -> None:
    if machine.manifest["status"] == PipelineState.AWAITING_APPROVAL:
        machine.approve()
    else:
        machine.stage_complete()


def _save_at(run_dir: Path, state: PipelineState) -> None:
    _machine_at(run_dir, state).save(run_dir / "manifest.json")


def _report_of(run_dir: Path) -> str:
    return (run_dir / "report" / "report.md").read_text(encoding="utf-8")


def test_e2e_ingest_to_completed_report(tmp_path):
    normalized = _ingest(tmp_path)
    assert all(line in normalized.read_text(encoding="utf-8") for line in JAPANESE_LINES)
    _write_artifacts(tmp_path)
    _save_at(tmp_path, PipelineState.COMPLETED)
    _write(tmp_path / "fidelity" / "fidelity.json", FIDELITY_PASS)
    assert _run("check_provenance.py", str(tmp_path)).returncode == 0
    result = _run("reporting/generate_report.py", str(tmp_path))
    assert (result.returncode, result.stdout.strip()) == (0, "OK")
    report = _report_of(tmp_path)
    for expected in ("# Pipeline Report: RUN-E2E", "ルール↔公理対応表", "公理↔根拠対応表",
                     "BR-001", "AX-0001", "COMPLETED", JAPANESE_LINES[0]):
        assert expected in report


def _exhaust_audit_repairs(machine: RunMachine) -> None:
    for _ in range(2):
        machine.repair_complete()
        machine.stage_complete()
        machine.audit_failed("FID-001")


def test_e2e_audit_failure_loops_through_repair_then_needs_review_at_cap(tmp_path):
    _write_artifacts(tmp_path)
    machine = _machine_at(tmp_path, PipelineState.AUDITING_FIDELITY)
    machine.audit_failed("FID-001")
    assert machine.manifest["status"] == PipelineState.REPAIRING
    _exhaust_audit_repairs(machine)
    machine.save(tmp_path / "manifest.json")
    assert machine.manifest["status"] == PipelineState.NEEDS_REVIEW
    _write(tmp_path / "fidelity" / "fidelity.json", FIDELITY_FAIL)
    result = _run("reporting/generate_report.py", str(tmp_path))
    assert (result.returncode, result.stdout.strip()) == (0, "OK")
    report = _report_of(tmp_path)
    assert "NEEDS_REVIEW" in report and "[missing_exception]" in report


def test_e2e_audit_failure_triages_to_routable_repair_plan(tmp_path):
    _write(tmp_path / "fidelity" / "fidelity.json", FIDELITY_FAIL)
    result = _run("triage_fidelity.py", str(tmp_path), "01")
    assert result.returncode == 0 and result.stdout.strip().endswith("OK")
    plan = json.loads((tmp_path / "fidelity" / "repair-01" / "failures.json").read_text(encoding="utf-8"))
    failure = plan["failures"][0]
    assert failure["failure_type"] == "FIDELITY_VIOLATION"
    assert failure["repair"]["agent"] == "ontology-engineer"


def test_e2e_missing_docx_halts_ingest(tmp_path):
    result = _run("ingest/extract_docx.py", str(tmp_path / "input" / "absent.docx"),
                  str(tmp_path / "out.txt"))
    assert result.returncode == 1 and "FAILED" in result.stdout
    assert not (tmp_path / "out.txt").exists()


def test_e2e_provenance_failure_blocks_report(tmp_path):
    _write_artifacts(tmp_path, assertions=[{**ASSERTIONS[0], "evidence": []}])
    _save_at(tmp_path, PipelineState.COMPLETED)
    result = _run("check_provenance.py", str(tmp_path))
    assert result.returncode == 1 and "evidence" in result.stderr
    assert not (tmp_path / "report" / "report.md").exists()