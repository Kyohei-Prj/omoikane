import json
import subprocess
import sys
from pathlib import Path

import jsonschema
from pyshacl import validate
from rdflib import Graph

REPO_ROOT = Path(__file__).resolve().parents[1]
SHAPES_TTL = REPO_ROOT / "ontology" / "shapes.ttl"
VALIDATION_SCHEMA = REPO_ROOT / "schemas" / "validation.schema.json"

VALID_TTL = """@prefix ex:   <https://example.org/onto#> .
@prefix owl:  <http://www.w3.org/2002/07/owl#> .
@prefix rdf:  <http://www.w3.org/1999/02/22-rdf-syntax-ns#> .

ex:Applicant a owl:Class .

ex:AX0001 a owl:Axiom ;
    owl:annotatedSource ex:Applicant ;
    owl:annotatedProperty rdf:type ;
    owl:annotatedTarget owl:Class ;
    ex:axiomId "AX-0001" .

ex:AX0002 a owl:Axiom ;
    owl:annotatedSource ex:Applicant ;
    owl:annotatedProperty rdf:type ;
    owl:annotatedTarget owl:Class ;
    ex:axiomId "AX-0002" .
"""

MISSING_AXIOM_ID_TTL = """@prefix ex:   <https://example.org/onto#> .
@prefix owl:  <http://www.w3.org/2002/07/owl#> .
@prefix rdf:  <http://www.w3.org/1999/02/22-rdf-syntax-ns#> .

ex:Applicant a owl:Class .

ex:AX0001 a owl:Axiom ;
    owl:annotatedSource ex:Applicant ;
    owl:annotatedProperty rdf:type ;
    owl:annotatedTarget owl:Class ;
    ex:axiomId "AX-0001" .

ex:AX0002 a owl:Axiom ;
    owl:annotatedSource ex:Applicant ;
    owl:annotatedProperty rdf:type ;
    owl:annotatedTarget owl:Class .
"""

SELECT_SPARQL = ("PREFIX ex: <https://example.org/onto#>\n"
                 "PREFIX owl: <http://www.w3.org/2002/07/owl#>\n"
                 "SELECT ?class WHERE { ?class a owl:Class }\n")
EMPTY_SPARQL = ("PREFIX ex: <https://example.org/onto#>\n"
                "SELECT ?x WHERE { ?x a ex:NoSuchClass }\n")
ASK_SPARQL = "PREFIX ex: <https://example.org/onto#>\nASK { ex:Applicant a owl:Class }\n"
BROKEN_SPARQL = "SELECT ?x WHERE { ?x\n"

QUERY_SELECT = {"query_id": "SQ-001", "cq_id": "CQ-001", "file": "sparql/CQ-001.rq",
                "expected_result_type": "bindings", "expected_columns": ["class"]}
QUERY_EMPTY = {"query_id": "SQ-002", "cq_id": "CQ-002", "file": "sparql/CQ-002.rq",
               "expected_result_type": "bindings", "expected_columns": ["x"]}
QUERY_ASK = {"query_id": "SQ-003", "cq_id": "CQ-003", "file": "sparql/CQ-003.rq",
             "expected_result_type": "boolean", "expected_columns": []}


def _write(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = data if isinstance(data, str) else json.dumps(data, ensure_ascii=False)
    path.write_text(text, encoding="utf-8")


def _graph_from_text(ttl: str) -> Graph:
    graph = Graph()
    graph.parse(data=ttl, format="turtle")
    return graph


def run_validate(run_dir, iteration: str = "0") -> subprocess.CompletedProcess:
    command = [sys.executable, "scripts/rdf/validate_shacl.py", str(run_dir), iteration]
    return subprocess.run(command, cwd=REPO_ROOT, capture_output=True, text=True)


def run_execute(run_dir) -> subprocess.CompletedProcess:
    command = [sys.executable, "scripts/rdf/execute_sparql.py", str(run_dir)]
    return subprocess.run(command, cwd=REPO_ROOT, capture_output=True, text=True)


def make_ontology_run(tmp_path, ttl: str = VALID_TTL) -> Path:
    _write(tmp_path / "ontology" / "ontology.ttl", ttl)
    return tmp_path


def make_sparql_run(tmp_path, queries, rq_files) -> Path:
    _write(tmp_path / "ontology" / "ontology.ttl", VALID_TTL)
    _write(tmp_path / "sparql" / "queries.json", queries)
    for name, text in rq_files.items():
        _write(tmp_path / "sparql" / name, text)
    return tmp_path


def validation_report(run_dir, iteration: int) -> dict:
    path = run_dir / "validation" / f"iteration-{iteration:02d}" / "validation.json"
    return json.loads(path.read_text(encoding="utf-8"))


def test_shapes_ttl_parses_and_is_consumable():
    shapes = _graph_from_text(SHAPES_TTL.read_text(encoding="utf-8"))
    conforms, _, _ = validate(data_graph=_graph_from_text(VALID_TTL), shacl_graph=shapes)
    assert conforms


def test_validate_shacl_valid_exits_0(tmp_path):
    run = make_ontology_run(tmp_path)
    result = run_validate(run)
    assert result.returncode == 0 and result.stdout.strip() == "OK"


def test_validate_shacl_valid_report_passes(tmp_path):
    run = make_ontology_run(tmp_path)
    run_validate(run)
    report = validation_report(run, 0)
    assert report["passed"] is True
    assert report["violations"] == [] and report["proposed_fixes"] == []


def test_validate_shacl_report_matches_schema(tmp_path):
    run = make_ontology_run(tmp_path)
    run_validate(run)
    jsonschema.validate(validation_report(run, 0),
                        json.loads(VALIDATION_SCHEMA.read_text(encoding="utf-8")))


def test_validate_shacl_missing_axiom_id_exits_1(tmp_path):
    run = make_ontology_run(tmp_path, MISSING_AXIOM_ID_TTL)
    result = run_validate(run, "1")
    assert result.returncode == 1 and "FAILED" in result.stdout
    report = validation_report(run, 1)
    assert report["passed"] is False and report["violations"]
    assert any("AX0002" in v["focus_node"] for v in report["violations"])
    jsonschema.validate(report, json.loads(VALIDATION_SCHEMA.read_text(encoding="utf-8")))


def test_validate_shacl_missing_ontology_exits_1(tmp_path):
    result = run_validate(tmp_path)
    assert result.returncode == 1 and "FAILED" in result.stdout


def test_validate_shacl_wrong_argc_exits_2():
    result = subprocess.run([sys.executable, "scripts/rdf/validate_shacl.py"],
                            cwd=REPO_ROOT, capture_output=True, text=True)
    assert result.returncode == 2 and "usage" in result.stderr


def test_execute_sparql_ok_exits_0(tmp_path):
    run = make_sparql_run(tmp_path, [QUERY_SELECT], {"CQ-001.rq": SELECT_SPARQL})
    result = run_execute(run)
    assert result.returncode == 0 and result.stdout.strip() == "OK"


def test_execute_sparql_empty_rows_with_matching_columns_exits_0(tmp_path):
    run = make_sparql_run(tmp_path, [QUERY_EMPTY], {"CQ-002.rq": EMPTY_SPARQL})
    result = run_execute(run)
    assert result.returncode == 0 and result.stdout.strip() == "OK"


def test_execute_sparql_ask_exits_0(tmp_path):
    run = make_sparql_run(tmp_path, [QUERY_ASK], {"CQ-003.rq": ASK_SPARQL})
    result = run_execute(run)
    assert result.returncode == 0 and result.stdout.strip() == "OK"


def test_execute_sparql_syntax_error_exits_1(tmp_path):
    run = make_sparql_run(tmp_path, [QUERY_SELECT], {"CQ-001.rq": BROKEN_SPARQL})
    result = run_execute(run)
    assert result.returncode == 1 and "FAILED" in result.stdout
    assert "SQ-001" in result.stderr


def test_execute_sparql_column_mismatch_exits_1(tmp_path):
    wrong = {**QUERY_SELECT, "expected_columns": ["wrong"]}
    run = make_sparql_run(tmp_path, [wrong], {"CQ-001.rq": SELECT_SPARQL})
    result = run_execute(run)
    assert result.returncode == 1 and "expected" in result.stderr


def test_execute_sparql_missing_ontology_exits_1(tmp_path):
    result = run_execute(tmp_path)
    assert result.returncode == 1 and "FAILED" in result.stdout


def test_execute_sparql_wrong_argc_exits_2():
    result = subprocess.run([sys.executable, "scripts/rdf/execute_sparql.py"],
                            cwd=REPO_ROOT, capture_output=True, text=True)
    assert result.returncode == 2 and "usage" in result.stderr