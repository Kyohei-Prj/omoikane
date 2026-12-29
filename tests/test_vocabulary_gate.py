import json
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]

VALID_DECLARED = """@prefix ex:  <https://example.org/onto#> .
@prefix owl: <http://www.w3.org/2002/07/owl#> .
@prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> .

ex:Employee a owl:Class .
ex:RegularEmployee a owl:Class .
ex:worksFor a owl:ObjectProperty .
ex:RegularEmployee rdfs:subClassOf ex:Employee .
ex:worksFor rdfs:domain ex:RegularEmployee ;
    rdfs:range ex:Employee .
"""

# ex:Employee が宣言されず subClassOf / domain / range で使われている。
INVALID_UNDECLARED_CLASS = """@prefix ex:  <https://example.org/onto#> .
@prefix owl: <http://www.w3.org/2002/07/owl#> .
@prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> .

ex:RegularEmployee a owl:Class .
ex:worksFor a owl:ObjectProperty .
ex:RegularEmployee rdfs:subClassOf ex:Employee .
ex:worksFor rdfs:domain ex:RegularEmployee ;
    rdfs:range ex:Employee .
"""

# 排他関係にだけ現れる未宣言クラス（subClassOf 等には出ない）。
INVALID_DISJOINT_ONLY = """@prefix ex:  <https://example.org/onto#> .
@prefix owl: <http://www.w3.org/2002/07/owl#> .

ex:RegularEmployee a owl:Class .
ex:ContractEmployee a owl:Class .
ex:RegularEmployee owl:disjointWith ex:ManagerRole .
"""


def _run(script: str, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, f"scripts/{script}", *args],
                          cwd=REPO_ROOT, capture_output=True, text=True)


def _write_run(tmp_path: Path, ttl: str) -> Path:
    run_dir = tmp_path / "run"
    ontology = run_dir / "ontology"
    ontology.mkdir(parents=True, exist_ok=True)
    (ontology / "ontology.ttl").write_text(ttl, encoding="utf-8")
    return run_dir


def test_all_used_terms_declared_passes(tmp_path):
    run_dir = _write_run(tmp_path, VALID_DECLARED)
    result = _run("rdf/check_vocabulary.py", str(run_dir))
    assert result.returncode == 0 and result.stdout.strip() == "OK"


def test_undeclared_class_used_in_subclassof_fails(tmp_path):
    run_dir = _write_run(tmp_path, INVALID_UNDECLARED_CLASS)
    result = _run("rdf/check_vocabulary.py", str(run_dir))
    assert result.returncode == 1 and result.stdout.strip() == "FAILED"
    assert "class https://example.org/onto#Employee used but not declared as owl:Class" \
        in result.stderr


def test_class_used_only_in_disjoint_with_must_be_declared(tmp_path):
    run_dir = _write_run(tmp_path, INVALID_DISJOINT_ONLY)
    result = _run("rdf/check_vocabulary.py", str(run_dir))
    assert result.returncode == 1
    assert "class https://example.org/onto#ManagerRole used but not declared as owl:Class" \
        in result.stderr


def test_json_reports_pass_and_fail(tmp_path):
    json_path = tmp_path / "validation.json"
    good = _run("rdf/check_vocabulary.py", str(_write_run(tmp_path, VALID_DECLARED)),
                "--json", str(json_path))
    assert good.returncode == 0
    entry = json.loads(json_path.read_text(encoding="utf-8"))[0]
    assert entry["validator"] == "VOCABULARY" and entry["status"] == "PASSED"
    assert entry["target_id"] is None and entry["failure_type"] is None

    bad_run = tmp_path / "bad"
    (bad_run / "ontology").mkdir(parents=True)
    (bad_run / "ontology" / "ontology.ttl").write_text(INVALID_UNDECLARED_CLASS, encoding="utf-8")
    bad = _run("rdf/check_vocabulary.py", str(bad_run), "--json", str(json_path))
    assert bad.returncode == 1
    entry = json.loads(json_path.read_text(encoding="utf-8"))[0]
    assert entry["status"] == "FAILED" and entry["failure_type"] == "UNDECLARED_TERM"
    assert entry["details"]["errors"]