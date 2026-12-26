import json
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]

RULES = [{"rule_id": "BR-001", "statement": "申請者は承認されなければならない。", "evidence_ids": ["EV-001"]}]
CQS = [{"cq_id": "CQ-001", "related_rules": ["BR-001"], "required_concepts": ["申請者"]}]
GLOSSARY = [{"term": "申請者", "definition": "承認を申請する者。"}]

AXIOM_1 = {
    "axiom_id": "AX-0001",
    "axiom_type": "Declaration",
    "subject": "ex:Applicant",
    "predicate": "rdf:type",
    "object": "owl:Class",
    "derived_from": ["BR-001"],
    "evidence": [{"evidence_id": "EV-001", "kind": "BUSINESS_EVIDENCE",
                  "citation": "申請者は承認されなければならない。"}],
    "generation": {"agent": "ontology-engineer", "run_id": "RUN-001"},
}
AXIOM_2 = {
    "axiom_id": "AX-0002",
    "axiom_type": "Declaration",
    "subject": "ex:approves",
    "predicate": "rdf:type",
    "object": "owl:ObjectProperty",
    "derived_from": [],
    "evidence": [{"evidence_id": "EV-101", "kind": "UNSUPPORTED",
                  "citation": "OWLの技術構造上必要な宣言。"}],
    "generation": {"agent": "ontology-engineer", "run_id": "RUN-001"},
}

TTL_TEMPLATE = """@prefix ex:   <https://example.org/ontology/> .
@prefix owl:  <http://www.w3.org/2002/07/owl#> .
@prefix rdf:  <http://www.w3.org/1999/02/22-rdf-syntax-ns#> .
@prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> .
@prefix prov: <http://www.w3.org/ns/prov#> .

ex:Applicant a owl:Class .

ex:AX0001 a owl:Axiom ;
    owl:annotatedSource ex:Applicant ;
    owl:annotatedProperty rdf:type ;
    owl:annotatedTarget owl:Class ;
    ex:axiomId "AX-0001" ;
    ex:derivedFromRule ex:BR001 ;
    prov:wasDerivedFrom ex:EV001 .
"""

ANNOTATION_2 = """ex:AX0002 a owl:Axiom ;
    owl:annotatedSource ex:approves ;
    owl:annotatedProperty rdf:type ;
    owl:annotatedTarget owl:ObjectProperty ;
    ex:axiomId "AX-0002" ;
    prov:wasDerivedFrom ex:EV101 .
"""

ORPHAN_ANNOTATION = """ex:AX9999 a owl:Axiom ;
    owl:annotatedSource ex:Ghost ;
    owl:annotatedProperty rdf:type ;
    owl:annotatedTarget owl:Class ;
    ex:axiomId "AX-9999" .
"""

PASSING_TTL = TTL_TEMPLATE + "\n" + ANNOTATION_2
PREFIXES_ONLY_TTL = TTL_TEMPLATE.split("ex:Applicant")[0]


def _write(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = data if isinstance(data, str) else json.dumps(data, ensure_ascii=False)
    path.write_text(text, encoding="utf-8")


def make_run(tmp_path, assertions, ttl, rules=RULES, cqs=CQS, glossary=GLOSSARY):
    artifacts = {"ontology/assertions.json": assertions, "ontology/ontology.ttl": ttl,
                 "rules/rules.json": rules, "cqs/cqs.json": cqs,
                 "terminology/glossary.json": glossary}
    for relative, data in artifacts.items():
        _write(tmp_path / relative, data)
    return tmp_path


def run_cli(run_dir) -> subprocess.CompletedProcess:
    command = [sys.executable, "scripts/check_provenance.py", str(run_dir)]
    return subprocess.run(command, cwd=REPO_ROOT, capture_output=True, text=True)


def without_predicate():
    axiom = dict(AXIOM_1)
    del axiom["predicate"]
    return axiom


def with_empty_evidence():
    return {**AXIOM_1, "evidence": []}


def with_bad_kind():
    evidence = {**AXIOM_1["evidence"][0], "kind": "GUESS"}
    return {**AXIOM_1, "evidence": [evidence]}


def with_unresolvable_derived_from():
    return {**AXIOM_1, "derived_from": ["BR-999"]}


def test_passing_run_dir_exits_0(tmp_path):
    result = run_cli(make_run(tmp_path, [AXIOM_1, AXIOM_2], PASSING_TTL))
    assert (result.returncode, result.stdout.strip()) == (0, "OK")


def test_schema_violating_axiom_exits_1(tmp_path):
    result = run_cli(make_run(tmp_path, [without_predicate()], TTL_TEMPLATE))
    assert result.returncode == 1 and "FAILED" in result.stdout
    assert "predicate" in result.stderr


def test_empty_evidence_exits_1(tmp_path):
    result = run_cli(make_run(tmp_path, [with_empty_evidence()], TTL_TEMPLATE))
    assert result.returncode == 1 and "evidence" in result.stderr


def test_bad_evidence_kind_exits_1(tmp_path):
    result = run_cli(make_run(tmp_path, [with_bad_kind()], TTL_TEMPLATE))
    assert result.returncode == 1 and "FAILED" in result.stdout


def test_unresolvable_derived_from_exits_1(tmp_path):
    result = run_cli(make_run(tmp_path, [with_unresolvable_derived_from()], TTL_TEMPLATE))
    assert result.returncode == 1 and "BR-999" in result.stderr


def test_dropped_unsupported_annotation_exits_1(tmp_path):
    result = run_cli(make_run(tmp_path, [AXIOM_1, AXIOM_2], TTL_TEMPLATE))
    assert result.returncode == 1 and "AX-0002" in result.stderr


def test_orphan_ttl_annotation_exits_1(tmp_path):
    ttl = PASSING_TTL + "\n" + ORPHAN_ANNOTATION
    result = run_cli(make_run(tmp_path, [AXIOM_1, AXIOM_2], ttl))
    assert result.returncode == 1 and "AX-9999" in result.stderr


SEMANTICALLY_WRONG_TTL = """@prefix ex:   <https://example.org/ontology/> .
@prefix owl:  <http://www.w3.org/2002/07/owl#> .
@prefix rdf:  <http://www.w3.org/1999/02/22-rdf-syntax-ns#> .
@prefix prov: <http://www.w3.org/ns/prov#> .

ex:Applicant a owl:Class .
ex:Approver a owl:Class .

ex:AX0001 a owl:Axiom ;
    owl:annotatedSource ex:Approver ;
    owl:annotatedProperty rdf:type ;
    owl:annotatedTarget owl:Class ;
    ex:axiomId "AX-0001" ;
    prov:wasDerivedFrom ex:EV001 .

ex:AX0002 a owl:Axiom ;
    owl:annotatedSource ex:approves ;
    owl:annotatedProperty rdf:type ;
    owl:annotatedTarget owl:ObjectProperty ;
    ex:axiomId "AX-0002" ;
    prov:wasDerivedFrom ex:EV101 .
"""


def test_ttl_annotation_not_matching_assertion_exits_1(tmp_path):
    result = run_cli(make_run(tmp_path, [AXIOM_1, AXIOM_2], SEMANTICALLY_WRONG_TTL))
    assert result.returncode == 1 and "AX-0001" in result.stderr
    assert "does not match" in result.stderr


def test_ttl_without_owl_axiom_exits_1(tmp_path):
    result = run_cli(make_run(tmp_path, [AXIOM_1], PREFIXES_ONLY_TTL))
    assert result.returncode == 1 and "owl:Axiom" in result.stderr


def test_wrong_argc_exits_2():
    command = [sys.executable, "scripts/check_provenance.py"]
    result = subprocess.run(command, cwd=REPO_ROOT, capture_output=True, text=True)
    assert result.returncode == 2 and "usage" in result.stderr