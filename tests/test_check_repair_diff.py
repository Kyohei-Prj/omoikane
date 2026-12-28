import json
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]

AXIOMS = [
    {"axiom_id": "AX-0001", "axiom_type": "Declaration", "subject": "ex:Applicant",
     "predicate": "rdf:type", "object": "owl:Class", "derived_from": ["BR-001"],
     "evidence": [{"evidence_id": "EV-001", "kind": "BUSINESS_EVIDENCE", "citation": "c"}],
     "generation": {"agent": "ontology-engineer", "run_id": "RUN-TEST"}},
    {"axiom_id": "AX-0002", "axiom_type": "Declaration", "subject": "ex:Approver",
     "predicate": "rdf:type", "object": "owl:Class", "derived_from": [],
     "evidence": [{"evidence_id": "EV-101", "kind": "ONTOLOGY_DESIGN", "citation": "c"}],
     "generation": {"agent": "ontology-engineer", "run_id": "RUN-TEST"}},
]
TTL = "@prefix ex: <https://example.org/o/> .\nex:Applicant a <http://www.w3.org/2002/07/owl#Class> .\n"
RULES = [{"rule_id": "BR-001", "statement": "申請者は申請を提出できる。"}]
CQS = [{"cq_id": "CQ-001", "related_rules": ["BR-001"]}]
QUERIES = [{"query_id": "SQ-001", "cq_id": "CQ-001", "file": "sparql/CQ-001.rq"}]
RQ = "PREFIX ex: <https://example.org/o/>\nSELECT ?x WHERE { ?x a ex:Applicant }\n"


def _write(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(data if isinstance(data, str) else json.dumps(data, ensure_ascii=False),
                    encoding="utf-8")


def make_side(root: Path) -> Path:
    _write(root / "ontology" / "assertions.json", AXIOMS)
    _write(root / "ontology" / "ontology.ttl", TTL)
    _write(root / "rules" / "rules.json", RULES)
    _write(root / "cqs" / "cqs.json", CQS)
    _write(root / "sparql" / "queries.json", QUERIES)
    _write(root / "sparql" / "CQ-001.rq", RQ)
    return root


def diagnosis(artifact: dict, scope: str) -> dict:
    return {"affected_artifact": artifact, "repair": {"scope": scope, "target": artifact["id"]}}


def run_diff(pre: Path, post: Path, diag: dict) -> subprocess.CompletedProcess:
    diag_path = post.parent / "diagnosis.json"
    _write(diag_path, diag)
    return subprocess.run([sys.executable, "scripts/check_repair_diff.py",
                           str(pre), str(post), str(diag_path)],
                          cwd=REPO_ROOT, capture_output=True, text=True)


def test_sparql_patch_touching_only_target_ok(tmp_path):
    pre, post = make_side(tmp_path / "pre"), make_side(tmp_path / "post")
    _write(post / "sparql" / "CQ-001.rq", RQ.replace("?x", "?application"))
    result = run_diff(pre, post, diagnosis({"type": "SPARQL_QUERY", "id": "SQ-001", "file": "sparql/CQ-001.rq"}, "LOCAL"))
    assert (result.returncode, result.stdout.strip()) == (0, "OK")


def test_sparql_namespace_repair_touching_queries_and_all_rq_ok(tmp_path):
    pre, post = make_side(tmp_path / "pre"), make_side(tmp_path / "post")
    _write(post / "sparql" / "CQ-001.rq", RQ.replace("example.org/o/", "example.org/onto#"))
    _write(post / "sparql" / "queries.json",
           [{**QUERIES[0], "sparql": RQ.replace("example.org/o/", "example.org/onto#")}])
    result = run_diff(pre, post, diagnosis({"type": "SPARQL_QUERY", "id": "SQ-001", "file": "sparql/queries.json"}, "ARTIFACT"))
    assert (result.returncode, result.stdout.strip()) == (0, "OK")


def test_sparql_patch_touching_other_file_fails(tmp_path):
    pre, post = make_side(tmp_path / "pre"), make_side(tmp_path / "post")
    _write(post / "sparql" / "CQ-001.rq", RQ + "\n")
    _write(post / "rules" / "rules.json", RULES + [{"rule_id": "BR-002", "statement": "x"}])
    result = run_diff(pre, post, diagnosis({"type": "SPARQL_QUERY", "id": "SQ-001", "file": "sparql/CQ-001.rq"}, "LOCAL"))
    assert result.returncode == 1 and "rules/rules.json" in result.stderr


def test_axiom_repair_preserving_non_target_axioms_ok(tmp_path):
    pre, post = make_side(tmp_path / "pre"), make_side(tmp_path / "post")
    changed = [dict(a) for a in AXIOMS]
    changed[0]["subject"] = "ex:ApplicantRole"
    _write(post / "ontology" / "assertions.json", changed)
    result = run_diff(pre, post, diagnosis({"type": "AXIOM", "id": "AX-0001"}, "ENTITY"))
    assert (result.returncode, result.stdout.strip()) == (0, "OK")


def test_axiom_repair_touching_non_target_axiom_fails(tmp_path):
    pre, post = make_side(tmp_path / "pre"), make_side(tmp_path / "post")
    changed = [dict(a) for a in AXIOMS]
    changed[1]["subject"] = "ex:ApproverRole"
    _write(post / "ontology" / "assertions.json", changed)
    result = run_diff(pre, post, diagnosis({"type": "AXIOM", "id": "AX-0001"}, "ENTITY"))
    assert result.returncode == 1 and "AX-0002" in result.stderr


def test_dependency_chain_allows_downstream_changes(tmp_path):
    pre, post = make_side(tmp_path / "pre"), make_side(tmp_path / "post")
    _write(post / "rules" / "rules.json", RULES + [{"rule_id": "BR-002", "statement": "x"}])
    _write(post / "cqs" / "cqs.json", CQS + [{"cq_id": "CQ-002", "related_rules": ["BR-002"]}])
    result = run_diff(pre, post, diagnosis({"type": "RULE", "id": "BR-002"}, "DEPENDENCY_CHAIN"))
    assert (result.returncode, result.stdout.strip()) == (0, "OK")


def test_dependency_chain_outside_artifacts_fails(tmp_path):
    pre, post = make_side(tmp_path / "pre"), make_side(tmp_path / "post")
    _write(post / "manifest.json", {"run_id": "RUN-TEST"})
    result = run_diff(pre, post, diagnosis({"type": "RULE", "id": "BR-002"}, "DEPENDENCY_CHAIN"))
    assert result.returncode == 1 and "manifest.json" in result.stderr


def _multi_diagnosis(failures: list) -> dict:
    return {"failures": failures}


def test_multi_failure_union_allows_both_targets(tmp_path):
    pre, post = make_side(tmp_path / "pre"), make_side(tmp_path / "post")
    changed = [dict(a) for a in AXIOMS]
    changed[0]["subject"] = "ex:ApplicantRole"
    changed[1]["subject"] = "ex:ApproverRole"
    _write(post / "ontology" / "assertions.json", changed)
    diag = _multi_diagnosis([diagnosis({"type": "AXIOM", "id": "AX-0001"}, "ENTITY"),
                             diagnosis({"type": "AXIOM", "id": "AX-0002"}, "ENTITY")])
    result = run_diff(pre, post, diag)
    assert (result.returncode, result.stdout.strip()) == (0, "OK")


def test_multi_failure_still_checks_non_target_axiom(tmp_path):
    pre, post = make_side(tmp_path / "pre"), make_side(tmp_path / "post")
    changed = [dict(a) for a in AXIOMS]
    changed[1]["subject"] = "ex:ApproverRole"
    _write(post / "ontology" / "assertions.json", changed)
    diag = _multi_diagnosis([diagnosis({"type": "AXIOM", "id": "AX-0001"}, "ENTITY"),
                             diagnosis({"type": "AXIOM", "id": "AX-0003"}, "ENTITY")])
    result = run_diff(pre, post, diag)
    assert result.returncode == 1 and "AX-0002" in result.stderr


def test_sparql_local_other_query_change_fails(tmp_path):
    pre, post = make_side(tmp_path / "pre"), make_side(tmp_path / "post")
    _write(post / "sparql" / "CQ-001.rq", RQ.replace("?x", "?application"))
    _write(post / "sparql" / "queries.json",
           QUERIES + [{"query_id": "SQ-002", "cq_id": "CQ-002", "file": "sparql/CQ-002.rq"}])
    _write(post / "sparql" / "CQ-002.rq", RQ)
    result = run_diff(pre, post, diagnosis({"type": "SPARQL_QUERY", "id": "SQ-001", "file": "sparql/CQ-001.rq"}, "LOCAL"))
    assert result.returncode == 1 and "SQ-002" in result.stderr and "CQ-002.rq" in result.stderr


def test_rule_local_target_change_ok(tmp_path):
    pre, post = make_side(tmp_path / "pre"), make_side(tmp_path / "post")
    _write(post / "rules" / "rules.json", [{"rule_id": "BR-001", "statement": "申請者は申請を提出しなければならない。"}])
    result = run_diff(pre, post, diagnosis({"type": "RULE", "id": "BR-001"}, "LOCAL"))
    assert (result.returncode, result.stdout.strip()) == (0, "OK")


def test_rule_local_non_target_entry_fails(tmp_path):
    pre, post = make_side(tmp_path / "pre"), make_side(tmp_path / "post")
    _write(post / "rules" / "rules.json", RULES + [{"rule_id": "BR-002", "statement": "x"}])
    result = run_diff(pre, post, diagnosis({"type": "RULE", "id": "BR-001"}, "ENTITY"))
    assert result.returncode == 1 and "BR-002" in result.stderr


def test_glossary_local_non_target_term_fails(tmp_path):
    pre, post = make_side(tmp_path / "pre"), make_side(tmp_path / "post")
    terms = [{"term": "申請者", "definition": "d1"}, {"term": "承認者", "definition": "d2"}]
    _write(pre / "terminology" / "glossary.json", terms)
    _write(post / "terminology" / "glossary.json",
           [{"term": "申請者", "definition": "d1"}, {"term": "承認者", "definition": "d2-変更"}])
    result = run_diff(pre, post, diagnosis({"type": "GLOSSARY_TERM", "id": "申請者"}, "ENTITY"))
    assert result.returncode == 1 and "承認者" in result.stderr


def test_wrong_argc_exits_2():
    result = subprocess.run([sys.executable, "scripts/check_repair_diff.py"],
                            cwd=REPO_ROOT, capture_output=True, text=True)
    assert result.returncode == 2 and "usage" in result.stderr
