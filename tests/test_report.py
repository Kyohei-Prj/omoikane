import json
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]

MANIFEST = {"run_id": "RUN-TEST", "pipeline_version": "0.1.0", "status": "COMPLETED",
            "current_stage": "report", "approval": {"status": "approved"},
            "retry": {"max_attempts": 5, "attempts": 0}, "artifacts": {}, "last_error": None}
RULES = [{"rule_id": "BR-001", "statement": "申請者は承認されなければならない。"}]
CQS = [{"cq_id": "CQ-001", "related_rules": ["BR-001"], "required_concepts": ["申請者"]}]
GLOSSARY = [{"term": "申請者", "definition": "承認を申請する者。"}]
ASSERTIONS = [{
    "axiom_id": "AX-0001", "axiom_type": "Declaration", "subject": "ex:Applicant",
    "predicate": "rdf:type", "object": "owl:Class", "derived_from": ["BR-001"],
    "evidence": [{"evidence_id": "EV-001", "kind": "BUSINESS_EVIDENCE",
                  "citation": "申請者は承認されなければならない。"}],
    "generation": {"agent": "ontology-engineer", "run_id": "RUN-TEST"},
}]
VALIDATION = {"iteration": 0, "passed": True, "results": [
    {"validation_id": "VAL-SHACL-001", "validator": "SHACL", "target_id": None,
     "status": "PASSED", "failure_type": None, "details": {"conforms": True}}]}
FIDELITY = {"passed": True, "findings": [
    {"kind": "over_generalization", "detail": "BR-001 の例外条件が表現されていることを確認した。"}]}


def _write(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")


def _optional_artifacts(fidelity, validation) -> dict:
    optional = {"validation/final/validation.json": validation, "fidelity/fidelity.json": fidelity}
    return {path: data for path, data in optional.items() if data is not None}


def make_run(tmp_path, *, fidelity=FIDELITY, validation=VALIDATION) -> Path:
    artifacts = {"manifest.json": MANIFEST, "rules/rules.json": RULES,
                 "ontology/assertions.json": ASSERTIONS, "cqs/cqs.json": CQS,
                 "terminology/glossary.json": GLOSSARY, **_optional_artifacts(fidelity, validation)}
    for relative, data in artifacts.items():
        _write(tmp_path / relative, data)
    return tmp_path


def run_cli(run_dir) -> subprocess.CompletedProcess:
    command = [sys.executable, "scripts/reporting/generate_report.py", str(run_dir)]
    return subprocess.run(command, cwd=REPO_ROOT, capture_output=True, text=True)


def report_of(run_dir) -> str:
    return (run_dir / "report" / "report.md").read_text(encoding="utf-8")


def test_complete_run_dir_generates_full_report(tmp_path):
    run_dir = make_run(tmp_path)
    result = run_cli(run_dir)
    assert (result.returncode, result.stdout.strip()) == (0, "OK")
    report = report_of(run_dir)
    for expected in ("# Pipeline Report: RUN-TEST", "ルール↔公理対応表", "公理↔根拠対応表",
                     "検証・監査所見", "BR-001", "AX-0001", "申請者は承認されなければならない。",
                     "COMPLETED", "validation.passed: True", "fidelity.passed: True",
                     "- review: なし", "owl_consistency: 未検査"):
        assert expected in report


def test_missing_required_input_exits_1(tmp_path):
    run_dir = make_run(tmp_path)
    (run_dir / "rules" / "rules.json").unlink()
    result = run_cli(run_dir)
    assert result.returncode == 1 and "FAILED" in result.stdout


def test_wrong_argc_exits_2():
    command = [sys.executable, "scripts/reporting/generate_report.py"]
    result = subprocess.run(command, cwd=REPO_ROOT, capture_output=True, text=True)
    assert result.returncode == 2 and "usage" in result.stderr


def test_missing_fidelity_noted_as_nashi(tmp_path):
    run_dir = make_run(tmp_path, fidelity=None)
    result = run_cli(run_dir)
    assert (result.returncode, result.stdout.strip()) == (0, "OK")
    assert "- fidelity: なし" in report_of(run_dir)


def test_audit_failure_findings_reflected_in_report(tmp_path):
    fidelity = {"passed": False, "findings": [{"kind": "missing_rule", "detail": "BR-002 に対応公理がない。"}]}
    run_dir = make_run(tmp_path, fidelity=fidelity)
    result = run_cli(run_dir)
    assert (result.returncode, result.stdout.strip()) == (0, "OK")
    report = report_of(run_dir)
    assert "fidelity.passed: False" in report and "[missing_rule] BR-002 に対応公理がない。" in report