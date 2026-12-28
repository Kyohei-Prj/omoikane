import json
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]

VALID_TTL = """@prefix ex:   <https://example.org/ontology/> .
@prefix owl:  <http://www.w3.org/2002/07/owl#> .

ex:Applicant a owl:Class .
"""

BROKEN_TTL = ("@prefix ex: <https://example.org/ontology/> .\n"
              "@prefix owl: <http://www.w3.org/2002/07/owl#> .\n"
              "ex:Applicant a owl:Class )\n")

CQS = [{"cq_id": "CQ-001"}, {"cq_id": "CQ-002"}]
ABOX_CQS = [{"cq_id": "CQ-001"},
            {"cq_id": "CQ-002", "knowledge_scope": "ABox", "requires_instance_data": True}]

QUERY_1 = {"query_id": "SQ-001", "cq_id": "CQ-001", "file": "sparql/CQ-001.rq",
           "expected_result_type": "bindings", "expected_columns": ["applicant"]}
QUERY_2 = {"query_id": "SQ-002", "cq_id": "CQ-002", "file": "sparql/CQ-002.rq",
           "expected_result_type": "boolean", "expected_columns": []}

SPARQL_1 = "PREFIX ex: <https://example.org/ontology/>\nSELECT ?applicant WHERE { ?applicant a ex:Applicant }\n"
SPARQL_2 = "PREFIX ex: <https://example.org/ontology/>\nASK WHERE { ex:Applicant a owl:Class }\n"
BROKEN_SPARQL = "SELECT ?x WHERE { ?x\n"

RQ_FILES = {"CQ-001.rq": SPARQL_1, "CQ-002.rq": SPARQL_2}


def _write(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = data if isinstance(data, str) else json.dumps(data, ensure_ascii=False)
    path.write_text(text, encoding="utf-8")


def run_parse(ttl_path) -> subprocess.CompletedProcess:
    command = [sys.executable, "scripts/rdf/parse_turtle.py", str(ttl_path)]
    return subprocess.run(command, cwd=REPO_ROOT, capture_output=True, text=True)


def run_check(run_dir) -> subprocess.CompletedProcess:
    command = [sys.executable, "scripts/rdf/check_sparql.py", str(run_dir)]
    return subprocess.run(command, cwd=REPO_ROOT, capture_output=True, text=True)


def make_run(tmp_path, queries, cqs=CQS, rq_files=RQ_FILES):
    _write(tmp_path / "cqs" / "cqs.json", cqs)
    _write(tmp_path / "sparql" / "queries.json", queries)
    for name, text in rq_files.items():
        _write(tmp_path / "sparql" / name, text)
    return tmp_path


def query_without(key: str) -> dict:
    query = dict(QUERY_1)
    del query[key]
    return query


def test_valid_turtle_exits_0(tmp_path):
    ttl = tmp_path / "ontology.ttl"
    ttl.write_text(VALID_TTL, encoding="utf-8")
    result = run_parse(ttl)
    assert result.returncode == 0 and result.stdout.startswith("OK triples=")


def test_broken_turtle_exits_1(tmp_path):
    ttl = tmp_path / "broken.ttl"
    ttl.write_text(BROKEN_TTL, encoding="utf-8")
    result = run_parse(ttl)
    assert result.returncode == 1 and "FAILED" in result.stdout


def test_missing_turtle_file_exits_1(tmp_path):
    result = run_parse(tmp_path / "absent.ttl")
    assert result.returncode == 1 and "FAILED" in result.stdout


def test_parse_turtle_wrong_argc_exits_2():
    command = [sys.executable, "scripts/rdf/parse_turtle.py"]
    result = subprocess.run(command, cwd=REPO_ROOT, capture_output=True, text=True)
    assert result.returncode == 2 and "usage" in result.stderr


def test_coverage_ok_exits_0(tmp_path):
    result = run_check(make_run(tmp_path, [QUERY_1, QUERY_2]))
    assert (result.returncode, result.stdout.strip()) == (0, "OK")


def test_uncovered_cq_exits_1(tmp_path):
    result = run_check(make_run(tmp_path, [QUERY_1]))
    assert result.returncode == 1 and "FAILED" in result.stdout
    assert "CQ-002" in result.stderr


def test_orphan_cq_id_exits_1(tmp_path):
    orphan = {**QUERY_1, "cq_id": "CQ-999"}
    result = run_check(make_run(tmp_path, [orphan, QUERY_2]))
    assert result.returncode == 1 and "CQ-999" in result.stderr


def test_bad_sparql_syntax_exits_1(tmp_path):
    rq_files = {**RQ_FILES, "CQ-001.rq": BROKEN_SPARQL}
    result = run_check(make_run(tmp_path, [QUERY_1, QUERY_2], rq_files=rq_files))
    assert result.returncode == 1 and "SQ-001" in result.stderr


def test_missing_required_key_exits_1(tmp_path):
    result = run_check(make_run(tmp_path, [query_without("expected_columns"), QUERY_2]))
    assert result.returncode == 1 and "expected_columns" in result.stderr


def test_duplicate_query_id_exits_1(tmp_path):
    result = run_check(make_run(tmp_path, [QUERY_1, {**QUERY_2, "query_id": "SQ-001"}]))
    assert result.returncode == 1 and "duplicate" in result.stderr


def test_check_sparql_wrong_argc_exits_2():
    command = [sys.executable, "scripts/rdf/check_sparql.py"]
    result = subprocess.run(command, cwd=REPO_ROOT, capture_output=True, text=True)
    assert result.returncode == 2 and "usage" in result.stderr


def test_abox_cq_excluded_from_required_coverage(tmp_path):
    result = run_check(make_run(tmp_path, [QUERY_1], cqs=ABOX_CQS))
    assert (result.returncode, result.stdout.strip()) == (0, "OK")


def test_recorded_excluded_cq_is_dropped_from_required_coverage(tmp_path):
    run = make_run(tmp_path, [QUERY_1])
    _write(run / "logs" / "excluded-cqs.txt",
           [{"cq_id": "CQ-002", "reason": "METADATA: TBox グラフでは回答不能"}])
    result = run_check(run)
    assert (result.returncode, result.stdout.strip()) == (0, "OK")


def test_malformed_excluded_cqs_file_exits_1(tmp_path):
    run = make_run(tmp_path, [QUERY_1, QUERY_2])
    _write(run / "logs" / "excluded-cqs.txt", {"cq_id": "CQ-002"})
    result = run_check(run)
    assert result.returncode == 1 and "FAILED" in result.stdout


def test_query_against_abox_cq_exits_1(tmp_path):
    queried = {**QUERY_2, "cq_id": "CQ-002"}
    result = run_check(make_run(tmp_path, [QUERY_1, queried], cqs=ABOX_CQS))
    assert result.returncode == 1 and "ABox" in result.stderr


def test_check_sparql_json_flag_writes_entries(tmp_path):
    out = tmp_path / "results.json"
    command = [sys.executable, "scripts/rdf/check_sparql.py",
               str(make_run(tmp_path, [QUERY_1, QUERY_2])), "--json", str(out)]
    result = subprocess.run(command, cwd=REPO_ROOT, capture_output=True, text=True)
    assert result.returncode == 0
    entries = json.loads(out.read_text(encoding="utf-8"))
    assert {entry["validator"] for entry in entries} == {"SPARQL_SYNTAX", "CQ_COVERAGE"}


def test_broken_sparql_json_flag_writes_failed_entry(tmp_path):
    out = tmp_path / "results.json"
    run = make_run(tmp_path, [QUERY_1, QUERY_2], rq_files={**RQ_FILES, "CQ-001.rq": BROKEN_SPARQL})
    command = [sys.executable, "scripts/rdf/check_sparql.py", str(run), "--json", str(out)]
    result = subprocess.run(command, cwd=REPO_ROOT, capture_output=True, text=True)
    entries = json.loads(out.read_text(encoding="utf-8"))
    assert result.returncode == 1
    assert any(e["validator"] == "SPARQL_SYNTAX" and e["status"] == "FAILED" for e in entries)


def test_unloadable_artifacts_json_flag_writes_failed_entry(tmp_path):
    out = tmp_path / "results.json"
    command = [sys.executable, "scripts/rdf/check_sparql.py", str(tmp_path / "absent"), "--json", str(out)]
    result = subprocess.run(command, cwd=REPO_ROOT, capture_output=True, text=True)
    entries = json.loads(out.read_text(encoding="utf-8"))
    assert result.returncode == 1
    assert len(entries) == 1 and entries[0]["validator"] == "SPARQL_SYNTAX"
    assert entries[0]["status"] == "FAILED"

CURRENT_TTL = """@prefix ex:   <https://example.org/ontology/> .
@prefix owl:  <http://www.w3.org/2002/07/owl#> .

ex:Applicant a owl:Class .
ex:submits a owl:ObjectProperty .
"""

EXTERNAL_TTL = """@prefix ex:   <https://example.org/ontology/> .
@prefix owl:  <http://www.w3.org/2002/07/owl#> .

ex:Applicant a owl:Class .
ex:Approves a owl:ObjectProperty .
"""


def _run_compare(tmp_path, current: str, external: str) -> subprocess.CompletedProcess:
    current_path = tmp_path / "current.ttl"
    external_path = tmp_path / "external.ttl"
    _write(current_path, current)
    _write(external_path, external)
    return subprocess.run(
        [sys.executable, str(REPO_ROOT / "scripts/rdf/compare_ontologies.py"), str(current_path), str(external_path)],
        capture_output=True, text=True,
    )


def test_compare_reports_added_and_removed(tmp_path):
    result = _run_compare(tmp_path, CURRENT_TTL, EXTERNAL_TTL)
    assert result.returncode == 0
    payload = json.loads(result.stdout)
    assert payload["properties"]["added"] == ["https://example.org/ontology/Approves"]
    assert payload["properties"]["removed"] == ["https://example.org/ontology/submits"]
    assert payload["classes"]["added"] == []


def test_compare_broken_external_exits_nonzero(tmp_path):
    result = _run_compare(tmp_path, CURRENT_TTL, BROKEN_TTL)
    assert result.returncode != 0


def test_compare_wrong_argc_exits_2():
    result = subprocess.run(
        [sys.executable, str(REPO_ROOT / "scripts/rdf/compare_ontologies.py")],
        capture_output=True, text=True,
    )
    assert result.returncode == 2
