import json
import subprocess
import sys
from pathlib import Path

import jsonschema

REPO_ROOT = Path(__file__).resolve().parents[1]
VALIDATION_SCHEMA = REPO_ROOT / "schemas" / "validation.schema.json"

SHACL_PASS = [{"validation_id": "VAL-SHACL-001", "validator": "SHACL", "target_id": None,
               "status": "PASSED", "failure_type": None, "details": {"conforms": True}}]
SPARQL_FAIL = [{"validation_id": "VAL-SPARQL_EXECUTION-001", "validator": "SPARQL_EXECUTION",
                "target_id": "SQ-001", "status": "FAILED", "failure_type": "SYNTAX_ERROR",
                "details": {"message": "parser error"}}]


def _write(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")


def make_iteration(tmp_path, files: dict, iteration: int = 0) -> Path:
    iter_dir = tmp_path / "validation" / f"iteration-{iteration:02d}"
    for name, entries in files.items():
        _write(iter_dir / name, entries)
    return iter_dir


def run_collect(run_dir, iteration, *extra) -> subprocess.CompletedProcess:
    command = [sys.executable, "scripts/reporting/collect_validation.py",
               str(run_dir), str(iteration), *extra]
    return subprocess.run(command, cwd=REPO_ROOT, capture_output=True, text=True)


def read_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def test_collect_merges_validator_results(tmp_path):
    make_iteration(tmp_path, {"shacl.json": SHACL_PASS, "sparql.json": SPARQL_FAIL})
    result = run_collect(tmp_path, 0)
    assert result.returncode == 1 and "FAILED" in result.stdout
    report = read_json(tmp_path / "validation" / "iteration-00" / "validation.json")
    assert report["passed"] is False and len(report["results"]) == 2
    jsonschema.validate(report, read_json(VALIDATION_SCHEMA))


def test_collect_all_passed_writes_final_with_flag(tmp_path):
    make_iteration(tmp_path, {"shacl.json": SHACL_PASS})
    result = run_collect(tmp_path, 0, "--final")
    assert result.returncode == 0 and result.stdout.strip() == "OK"
    final = read_json(tmp_path / "validation" / "final" / "validation.json")
    assert final["passed"] is True


def test_collect_failed_not_written_to_final(tmp_path):
    make_iteration(tmp_path, {"sparql.json": SPARQL_FAIL})
    run_collect(tmp_path, 0, "--final")
    assert not (tmp_path / "validation" / "final" / "validation.json").exists()


def test_collect_missing_iteration_exits_1(tmp_path):
    result = run_collect(tmp_path, 0)
    assert result.returncode == 1 and "FAILED" in result.stdout


def test_collect_wrong_argc_exits_2():
    result = subprocess.run([sys.executable, "scripts/reporting/collect_validation.py"],
                            cwd=REPO_ROOT, capture_output=True, text=True)
    assert result.returncode == 2 and "usage" in result.stderr
