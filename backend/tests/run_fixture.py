import json
from pathlib import Path

from state.manifest import new_manifest
from state.state_machine import RunMachine

SUBDIRS = ("logs", "rules", "review", "cqs", "terminology", "ontology",
           "sparql", "validation", "fidelity", "report")

SOURCE = "申請者は申請を提出できる。\n"
RULES = [{"rule_id": "BR-001", "statement": "申請者は申請を提出できる。",
          "evidence_ids": ["EV-001"]}]
CQS = [{"cq_id": "CQ-001", "related_rules": ["BR-001"], "required_concepts": ["申請者"]}]
GLOSSARY = [{"term": "申請者", "definition": "承認を申請する者。"}]
ASSERTIONS = [{
    "axiom_id": "AX-0001", "axiom_type": "Declaration", "subject": "ex:Applicant",
    "predicate": "rdf:type", "object": "owl:Class", "derived_from": ["BR-001"],
    "evidence": [{"evidence_id": "EV-001", "kind": "BUSINESS_EVIDENCE",
                  "citation": "申請者は申請を提出できる。"}],
    "generation": {"agent": "ontology-engineer", "run_id": "RUN-20261230-001"}}]
TTL = """@prefix ex:   <https://example.org/onto#> .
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
QUERIES = [{"query_id": "SQ-001", "cq_id": "CQ-001", "file": "sparql/SQ-001.rq",
            "expected_result_type": "boolean", "expected_columns": [],
            "result_assertions": [{"type": "expected_boolean", "value": True}]}]
QUERY_RQ = ("PREFIX ex: <https://example.org/onto#>\n"
            "PREFIX owl: <http://www.w3.org/2002/07/owl#>\n"
            "ASK WHERE { ex:Applicant a owl:Class }\n")
CQ = {"cq_id": "CQ-001", "question": "申請者は申請を提出できるか", "related_rules": ["BR-001"],
      "expected_answer_type": "boolean", "required_concepts": ["申請者"],
      "expected_behavior": "申請が受理される", "knowledge_scope": "TBox",
      "requires_instance_data": False, "requires_reasoning": False}
FIDELITY_FAIL = {"passed": False, "findings": [
    {"finding_id": "FID-001", "kind": "missing_exception",
     "detail": "例外条件が公理で表現されていない。",
     "affected_artifact": {"type": "AXIOM", "id": "AX-0001"}}]}
FIDELITY_PASS = {"passed": True, "findings": []}


def build_run(tmp_path: Path, state: str = "VALIDATING",
              run_id: str = "RUN-20261230-001") -> Path:
    run_dir = tmp_path / run_id
    for sub in SUBDIRS:
        (run_dir / sub).mkdir(parents=True)
    _machine_to(run_dir, state, run_id)
    _write_artifacts(run_dir)
    return run_dir


def _machine_to(run_dir: Path, state: str, run_id: str) -> None:
    machine = RunMachine(new_manifest(run_id))
    while machine.manifest["status"] != state:
        if machine.manifest["status"] == "AWAITING_APPROVAL":
            machine.approve()
        else:
            machine.stage_complete()
    machine.save(run_dir / "manifest.json")


def _write_artifacts(run_dir: Path) -> None:
    _json(run_dir / "rules" / "rules.json", RULES)
    _json(run_dir / "cqs" / "cqs.json", CQS)
    _json(run_dir / "terminology" / "glossary.json", GLOSSARY)
    _json(run_dir / "ontology" / "assertions.json", ASSERTIONS)
    _json(run_dir / "sparql" / "queries.json", QUERIES)
    (run_dir / "ontology" / "ontology.ttl").write_text(TTL, encoding="utf-8")
    (run_dir / "sparql" / "SQ-001.rq").write_text(QUERY_RQ, encoding="utf-8")
    (run_dir / "source-normalized.txt").write_text(SOURCE, encoding="utf-8")


def _json(path: Path, payload) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def failure(failure_id: str = "FAIL-001", category: str = "CQ_ISSUE",
            agent: str = "cq-designer", artifact_type: str = "CQ",
            target: str = "CQ-001") -> dict:
    return {"failure_id": failure_id, "failure_type": "ASSERTION_FAILED",
            "root_cause": {"category": category, "confidence": 0.9, "reason": "test"},
            "affected_artifact": {"type": artifact_type, "id": target, "file": None},
            "evidence": ["test evidence"],
            "repair": {"agent": agent, "scope": "ENTITY", "target": target,
                       "change_type": "PATCH", "instruction": "test repair instruction",
                       "invariants": ["対象外の公理・ルール・CQ のIDと意味を維持する"]},
            "regression_tests": ["再検証の実行"]}


def failures_reply(*failures: dict) -> str:
    return json.dumps({"failures": list(failures)}, ensure_ascii=False)


def diagnosis_reply(failure_dict: dict) -> str:
    return failures_reply(failure_dict)


class StubChild:
    def __init__(self, *replies: str):
        self.replies = list(replies)
        self.calls: list[tuple[str, str]] = []
        self.on_call = None

    async def __call__(self, agent: str, packet: str) -> str:
        self.calls.append((agent, packet))
        if self.on_call is not None:
            self.on_call()
        if len(self.replies) > 1:
            return self.replies.pop(0)
        return self.replies[0]

    @property
    def last_packet(self) -> str:
        return self.calls[-1][1]