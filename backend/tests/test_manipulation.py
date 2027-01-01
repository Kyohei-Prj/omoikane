"""The post-COMPLETED manipulation path: propose and apply halves. StubChild +
build_run, real scripts, no LLM."""

import asyncio
import hashlib
import itertools
import json

import pytest

from app.core.config import settings
from app.db.database import SessionLocal
from app.db.models import (A2uiSurface, AgentRun, RunStatus, SurfaceKind, SurfaceStatus,
                           Thread, new_id)
from app.pipeline.manipulation import (Proposal, ProposalError, ReplyContractError,
                                       apply_proposal, load_proposal, propose)
from app.protocols.a2ui.compiler import compile_choice_surface

from run_fixture import (ASSERTIONS, QUERY_RQ, QUERIES, TTL, StubChild, build_run)

_SEQ = itertools.count(901)


def _run_id() -> str:
    return f"RUN-20261231-{next(_SEQ):03d}"


def _runs_dir():
    return settings.runs_dir


def _seed_state():
    from app.protocols.agui.converter import RunState

    async def seed():
        async with SessionLocal() as db:
            thread = Thread(title="test")
            db.add(thread)
            await db.flush()
            run = AgentRun(thread_id=thread.id, status=RunStatus.RUNNING)
            db.add(run)
            await db.commit()
            return RunState(run_id=run.id, thread_id=thread.id)
    return asyncio.run(seed())


async def _load_surface(surface_id: str):
    async with SessionLocal() as db:
        return await db.get(A2uiSurface, surface_id)


def _seed_awaiting_surface(state, pipeline_run_id: str) -> str:
    surface_id = "surface_awaiting01"
    async def seed():
        async with SessionLocal() as db:
            db.add(A2uiSurface(id=surface_id, run_id=state.run_id, kind=SurfaceKind.CHOICE,
                               question_id="q_old", question="old", options=[],
                               pipeline_run_id=pipeline_run_id, definition=[]))
            await db.commit()
    asyncio.run(seed())
    return surface_id


def _seed_manipulation_surface(pipeline_run_id: str, proposal_id: str):
    async def seed():
        async with SessionLocal() as db:
            thread = Thread(title="test")
            db.add(thread)
            await db.flush()
            run = AgentRun(thread_id=thread.id, status=RunStatus.WAITING_INPUT)
            db.add(run)
            await db.flush()
            surface = A2uiSurface(id=new_id(), run_id=run.id, kind=SurfaceKind.MANIPULATION,
                                  question_id="q_prop", question="修正提案",
                                  options=[{"label": "適用する", "value": "apply"},
                                           {"label": "却下する", "value": "reject"}],
                                  items=[{"proposal_id": proposal_id}],
                                  pipeline_run_id=pipeline_run_id,
                                  definition=compile_choice_surface(
                                      "surface_x", "q_prop", "修正提案",
                                      [{"label": "適用する", "value": "apply"},
                                       {"label": "却下する", "value": "reject"}]),
                                  status=SurfaceStatus.AWAITING_INPUT)
            db.add(surface)
            await db.commit()
            return thread.id, surface.id
    return asyncio.run(seed())


def _capture_resume_text(monkeypatch) -> list:
    from app.services import action_service

    texts: list = []

    def fake_execute(run_id, thread_id, text, message_id):
        texts.append(text)

        async def _done():
            return None
        return _done()

    monkeypatch.setattr(action_service, "execute_run", fake_execute)
    monkeypatch.setattr(action_service, "spawn_run", lambda coro: coro.close())
    return texts

ANSWER_REPLY = json.dumps({"kind": "answer", "text": "AX-0001 は class 宣言です。"},
                          ensure_ascii=False)
REVISE_REPLY = json.dumps({"kind": "revise", "instruction": "CQ-001 を直して",
                           "summary": "CQ-001 の質問文を修正", "target": "cqs",
                           "payload": {"cqs": [{"cq_id": "CQ-001"}]}}, ensure_ascii=False)


def _propose(run_dir, instruction: str, child) -> dict:
    return asyncio.run(propose(run_dir, instruction, child))


def _chat_entries(run_dir) -> list[dict]:
    path = run_dir / "chat" / "messages.jsonl"
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def test_answer_reply_is_relaid_and_logged(tmp_path):
    run_dir = build_run(tmp_path, "COMPLETED")
    outcome = _propose(run_dir, "AX-0001 って何？", StubChild(ANSWER_REPLY))
    assert outcome == {"status": "answered", "text": "AX-0001 は class 宣言です。"}
    assert [entry["role"] for entry in _chat_entries(run_dir)] == ["user", "assistant"]
    assert not (run_dir / "chat" / "proposals").exists()


def test_revise_reply_writes_a_pending_proposal(tmp_path):
    run_dir = build_run(tmp_path, "COMPLETED")
    outcome = _propose(run_dir, "CQ-001 を直して", StubChild(REVISE_REPLY))
    assert outcome["status"] == "proposed"
    proposal = outcome["proposal"]
    assert proposal.proposal_id == "PROP-001" and proposal.status == "pending"
    assert proposal.instruction == "CQ-001 を直して" and proposal.target == "cqs"
    assert proposal.payload == {"cqs": [{"cq_id": "CQ-001"}]}
    stored = load_proposal(run_dir, "PROP-001")
    assert stored == proposal
    kinds = [entry["kind"] for entry in _chat_entries(run_dir)]
    assert kinds == ["message", "proposal"]


def test_second_proposal_numbers_up(tmp_path):
    run_dir = build_run(tmp_path, "COMPLETED")
    _propose(run_dir, "one", StubChild(REVISE_REPLY))
    proposal = load_proposal(run_dir, "PROP-001")
    path = run_dir / "chat" / "proposals" / "PROP-001.json"
    path.write_text(json.dumps({**json.loads(path.read_text()), "status": "rejected"}),
                    encoding="utf-8")
    outcome = _propose(run_dir, "two", StubChild(REVISE_REPLY))
    assert outcome["proposal"].proposal_id == "PROP-002"


def test_malformed_reply_is_a_contract_error_without_a_proposal(tmp_path):
    run_dir = build_run(tmp_path, "COMPLETED")
    with pytest.raises(ReplyContractError):
        _propose(run_dir, "help", StubChild("I cannot help"))
    assert not (run_dir / "chat" / "proposals").exists()


def test_unknown_target_is_rejected_before_writing(tmp_path):
    run_dir = build_run(tmp_path, "COMPLETED")
    reply = json.dumps({"kind": "revise", "summary": "s", "target": "sparql",
                        "payload": {"queries": []}}, ensure_ascii=False)
    with pytest.raises(ReplyContractError):
        _propose(run_dir, "fix", StubChild(reply))
    assert not (run_dir / "chat" / "proposals").exists()


def test_ontology_payload_needs_a_patch_key(tmp_path):
    run_dir = build_run(tmp_path, "COMPLETED")
    reply = json.dumps({"kind": "revise", "summary": "s", "target": "ontology",
                        "payload": {}}, ensure_ascii=False)
    with pytest.raises(ReplyContractError):
        _propose(run_dir, "fix", StubChild(reply))
    assert not (run_dir / "chat" / "proposals").exists()


def test_list_target_needs_its_non_empty_list(tmp_path):
    run_dir = build_run(tmp_path, "COMPLETED")
    reply = json.dumps({"kind": "revise", "summary": "s", "target": "queries",
                        "payload": {"queries": []}}, ensure_ascii=False)
    with pytest.raises(ReplyContractError):
        _propose(run_dir, "fix", StubChild(reply))


def test_packet_inlines_the_run_chat_contract(tmp_path):
    run_dir = build_run(tmp_path, "COMPLETED")
    child = StubChild(ANSWER_REPLY)
    _propose(run_dir, "AX-0001 って何？", child)
    packet = child.last_packet
    assert packet.startswith("# チャット: runコンソールアシスタント")
    for field in ("run_id", "status", "source_text", "rules", "cqs", "glossary",
                  "assertions", "ttl", "queries", "fidelity", "recent_chat",
                  "user_message"):
        assert f"\n\n{field}:\n" in packet
    assert "AX-0001 って何？" in packet
    assert "fidelity:\nnull" in packet


def test_load_rejects_a_truncated_proposal(tmp_path):
    run_dir = build_run(tmp_path, "COMPLETED")
    _propose(run_dir, "one", StubChild(REVISE_REPLY))
    path = run_dir / "chat" / "proposals" / "PROP-001.json"
    path.write_text(json.dumps({"proposal_id": "PROP-001", "status": "pending"}),
                    encoding="utf-8")
    with pytest.raises(ProposalError):
        load_proposal(run_dir, "PROP-001")


def test_load_missing_proposal_raises_proposal_error(tmp_path):
    run_dir = build_run(tmp_path, "COMPLETED")
    with pytest.raises(ProposalError):
        load_proposal(run_dir, "PROP-404")

def _status(run_dir) -> str:
    return json.loads((run_dir / "manifest.json").read_text(encoding="utf-8"))["status"]


def _hashes(run_dir) -> dict:
    files = ["rules/rules.json", "cqs/cqs.json", "terminology/glossary.json",
             "ontology/assertions.json", "ontology/ontology.ttl", "sparql/queries.json",
             "sparql/SQ-001.rq"]
    return {rel: hashlib.sha256((run_dir / rel).read_bytes()).hexdigest() for rel in files}


def _seed(run_dir, target: str, payload: dict) -> str:
    reply = json.dumps({"kind": "revise", "summary": "修正", "target": target,
                        "payload": payload}, ensure_ascii=False)
    outcome = asyncio.run(propose(run_dir, "直して", StubChild(reply)))
    return outcome["proposal"].proposal_id


def _apply(run_dir, proposal_id: str, decision: str = "apply") -> str:
    return asyncio.run(apply_proposal(run_dir, proposal_id, decision))


RULE_VALID = [{"rule_id": "BR-001", "statement": "申請者は申請を提出できる。",
               "subject": "申請者", "action": "申請を提出する", "conditions": [],
               "exceptions": [], "evidence_ids": ["EV-001"], "confidence": 1.0,
               "classification": "CONFIRMED", "ambiguities": []}]

AXIOM_2 = {"axiom_id": "AX-0002", "axiom_type": "Declaration", "subject": "ex:Application",
           "predicate": "rdf:type", "object": "owl:Class", "derived_from": ["BR-001"],
           "evidence": [{"evidence_id": "EV-001", "kind": "BUSINESS_EVIDENCE",
                         "citation": "申請者は申請を提出できる。"}],
           "generation": {"agent": "ontology-engineer", "run_id": "RUN-20261230-001"}}

TTL_WITH_2 = TTL + """
ex:Application a owl:Class .

ex:AX0002 a owl:Axiom ;
    owl:annotatedSource ex:Application ;
    owl:annotatedProperty rdf:type ;
    owl:annotatedTarget owl:Class ;
    ex:axiomId "AX-0002" ;
    ex:derivedFromRule ex:BR001 .
"""

QUERY_ADJUSTED = {**QUERIES[0], "sparql": "# adjusted\n" + QUERY_RQ}


def test_apply_rules_replaces_the_artifact_through_the_gates(tmp_path):
    run_dir = build_run(tmp_path, "COMPLETED")
    proposal_id = _seed(run_dir, "rules", {"rules": RULE_VALID})
    summary = _apply(run_dir, proposal_id)
    assert summary.startswith("Proposal PROP-001 applied (rules)")
    assert summary.endswith("PASSED.")
    assert json.loads((run_dir / "rules" / "rules.json").read_text()) == RULE_VALID
    proposal = load_proposal(run_dir, proposal_id)
    assert proposal.status == "applied" and proposal.result == summary
    work = run_dir / "chat" / "proposals" / proposal_id
    assert (work / "pre" / "rules" / "rules.json").is_file()
    assert (work / "post" / "rules" / "rules.json").is_file()
    assert (run_dir / "validation" / "iteration-01" / "validation.json").is_file()
    assert _status(run_dir) == "COMPLETED"


def test_apply_rules_id_swap_is_refused_before_write(tmp_path):
    run_dir = build_run(tmp_path, "COMPLETED")
    before = _hashes(run_dir)
    proposal_id = _seed(run_dir, "rules", {"rules": [{**RULE_VALID[0], "rule_id": "BR-999"}]})
    summary = _apply(run_dir, proposal_id)
    assert "BR-001" in summary and "id set changed" in summary
    assert _hashes(run_dir) == before
    assert load_proposal(run_dir, proposal_id).status == "failed"


def test_apply_schema_gate_failure_restores_byte_identical(tmp_path):
    run_dir = build_run(tmp_path, "COMPLETED")
    before = _hashes(run_dir)
    proposal_id = _seed(run_dir, "rules", {"rules": [{"statement": "x"}]})
    summary = _apply(run_dir, proposal_id)
    assert summary.startswith("Proposal PROP-001 failed:")
    assert "validate_artifact" in summary and "restored" in summary
    assert _hashes(run_dir) == before
    assert load_proposal(run_dir, proposal_id).status == "failed"
    assert not (run_dir / "chat" / "proposals" / proposal_id / "post").exists()


def test_apply_ontology_merges_the_patch_with_matching_ttl(tmp_path):
    run_dir = build_run(tmp_path, "COMPLETED")
    proposal_id = _seed(run_dir, "ontology",
                        {"upsert_axioms": [AXIOM_2], "ttl": TTL_WITH_2})
    summary = _apply(run_dir, proposal_id)
    assert summary.startswith("Proposal PROP-001 applied (ontology)")
    assertions = json.loads((run_dir / "ontology" / "assertions.json").read_text())
    assert assertions == [*ASSERTIONS, AXIOM_2]
    assert "AX-0002" in (run_dir / "ontology" / "ontology.ttl").read_text()
    assert _status(run_dir) == "COMPLETED"


def test_apply_queries_materializes_and_gates(tmp_path):
    run_dir = build_run(tmp_path, "COMPLETED")
    proposal_id = _seed(run_dir, "queries",
                        {"queries": [QUERY_ADJUSTED], "excluded_cqs": []})
    summary = _apply(run_dir, proposal_id)
    assert summary.startswith("Proposal PROP-001 applied (queries)")
    assert (run_dir / "sparql" / "SQ-001.rq").read_text().startswith("# adjusted\n")
    queries = json.loads((run_dir / "sparql" / "queries.json").read_text())
    assert queries[0]["file"] == "sparql/SQ-001.rq" and "sparql" not in queries[0]
    assert (run_dir / "logs" / "excluded-cqs.txt").is_file()


def test_apply_queries_drop_is_refused_before_write(tmp_path):
    run_dir = build_run(tmp_path, "COMPLETED")
    before = _hashes(run_dir)
    swapped = {**QUERY_ADJUSTED, "query_id": "SQ-009"}
    proposal_id = _seed(run_dir, "queries", {"queries": [swapped]})
    summary = _apply(run_dir, proposal_id)
    assert "SQ-001" in summary and "id set changed" in summary
    assert _hashes(run_dir) == before
    assert load_proposal(run_dir, proposal_id).status == "failed"


def test_apply_queries_same_cq_duplicate_is_refused(tmp_path):
    run_dir = build_run(tmp_path, "COMPLETED")
    before = _hashes(run_dir)
    extra = {**QUERY_ADJUSTED, "query_id": "SQ-002"}
    proposal_id = _seed(run_dir, "queries", {"queries": [QUERY_ADJUSTED, extra]})
    summary = _apply(run_dir, proposal_id)
    assert "id set changed" in summary and _hashes(run_dir) == before


def test_apply_validation_iteration_failure_restores(tmp_path):
    run_dir = build_run(tmp_path, "COMPLETED")
    before = _hashes(run_dir)
    broken = {**QUERY_ADJUSTED,
              "sparql": "PREFIX ex: <https://example.org/onto#>\n"
                        "ASK WHERE { ex:Applicant a owl:Nothing }\n"}
    proposal_id = _seed(run_dir, "queries", {"queries": [broken]})
    summary = _apply(run_dir, proposal_id)
    assert "validation iteration" in summary and "FAILED" in summary
    assert _hashes(run_dir) == before
    assert load_proposal(run_dir, proposal_id).status == "failed"


def test_reject_settles_without_touching_artifacts(tmp_path):
    run_dir = build_run(tmp_path, "COMPLETED")
    before = _hashes(run_dir)
    proposal_id = _seed(run_dir, "rules", {"rules": RULE_VALID})
    summary = _apply(run_dir, proposal_id, decision="reject")
    assert summary == "Proposal PROP-001 rejected; no artifacts changed."
    assert _hashes(run_dir) == before
    assert load_proposal(run_dir, proposal_id).status == "rejected"


def test_settled_proposal_replays_its_result(tmp_path):
    run_dir = build_run(tmp_path, "COMPLETED")
    proposal_id = _seed(run_dir, "rules", {"rules": RULE_VALID})
    first = _apply(run_dir, proposal_id)
    after = _hashes(run_dir)
    assert _apply(run_dir, proposal_id) == first
    assert _hashes(run_dir) == after
    assert load_proposal(run_dir, proposal_id).status == "applied"


def test_apply_refuses_unknown_decision(tmp_path):
    run_dir = build_run(tmp_path, "COMPLETED")
    proposal_id = _seed(run_dir, "rules", {"rules": RULE_VALID})
    with pytest.raises(ProposalError):
        _apply(run_dir, proposal_id, decision="maybe")


def test_apply_refuses_missing_proposal(tmp_path):
    run_dir = build_run(tmp_path, "COMPLETED")
    with pytest.raises(ProposalError):
        _apply(run_dir, "PROP-404")


def test_proposal_dataclass_round_trips(tmp_path):
    run_dir = build_run(tmp_path, "COMPLETED")
    proposal_id = _seed(run_dir, "rules", {"rules": RULE_VALID})
    proposal = Proposal.load(run_dir / "chat" / "proposals" / f"{proposal_id}.json")
    assert proposal.proposal_id == proposal_id and proposal.status == "pending"


def test_prompt_routes_completed_questions_to_propose_revision():
    from app.agent.agenttool import AGENTTOOL_PROMPT
    assert "propose_revision" in AGENTTOOL_PROMPT
    assert 'begins "Proposal PROP-"' in AGENTTOOL_PROMPT


def test_tool_closure_pauses_on_a_proposal_card(tmp_path):
    from app.agent.tools import make_open_run, make_propose_revision
    from app.db.models import A2uiSurface, SurfaceKind
    from app.protocols.agui.converter import AWAITING_STATUS, RunState

    state = _seed_state()
    run_dir = build_run(_runs_dir(), "COMPLETED", _run_id())
    asyncio.run(make_open_run(state)(run_dir.name))
    reply = json.dumps({"kind": "revise", "summary": "修正", "target": "rules",
                        "payload": {"rules": RULE_VALID}}, ensure_ascii=False)
    child = StubChild(reply)
    result = asyncio.run(make_propose_revision(state, child)("BR-001 を直して"))
    assert result["status"] == AWAITING_STATUS and result["proposal_id"] == "PROP-001"
    surface = asyncio.run(_load_surface(result["surface_id"]))
    assert surface.kind == SurfaceKind.MANIPULATION
    assert surface.items == [{"proposal_id": "PROP-001"}]
    assert [option["value"] for option in surface.options] == ["apply", "reject"]
    assert "submit_choice" in json.dumps(surface.definition)
    assert "修正提案 PROP-001" in surface.question


def test_tool_closure_returns_the_existing_surface_without_calling_the_child(tmp_path):
    from app.agent.tools import make_open_run, make_propose_revision

    state = _seed_state()
    run_dir = build_run(_runs_dir(), "COMPLETED", _run_id())
    asyncio.run(make_open_run(state)(run_dir.name))
    surface_id = _seed_awaiting_surface(state, run_dir.name)
    child = StubChild(ANSWER_REPLY)
    result = asyncio.run(make_propose_revision(state, child)("BR-001 を直して"))
    assert result == {"status": "awaiting_user_input", "surface_id": surface_id}
    assert child.calls == []


def test_tool_closure_refuses_outside_completed(tmp_path):
    from app.agent.tools import make_open_run, make_propose_revision

    state = _seed_state()
    run_dir = build_run(_runs_dir(), "VALIDATING", _run_id())
    asyncio.run(make_open_run(state)(run_dir.name))
    child = StubChild(ANSWER_REPLY)
    result = asyncio.run(make_propose_revision(state, child)("BR-001 を直して"))
    assert result["status"] == "state_mismatch" and result["actual"] == "VALIDATING"
    assert child.calls == []


def test_action_service_settles_the_card_code_only(monkeypatch):
    from app.services import action_service
    from app.services.action_service import ActionBody

    run_id = _run_id()
    run_dir = build_run(_runs_dir(), "COMPLETED", run_id)
    proposal_id = _seed(run_dir, "rules", {"rules": RULE_VALID})
    thread_id, surface_id = _seed_manipulation_surface(run_id, proposal_id)
    texts = _capture_resume_text(monkeypatch)
    body = ActionBody(action_id=new_id(), surface_id=surface_id,
                      action={"name": "submit_choice",
                              "context": {"questionId": "q_prop", "selected": ["apply"]}})
    outcome = asyncio.run(action_service.submit_action(thread_id, body))
    assert not outcome.duplicate and outcome.run_id
    assert texts[0].startswith("Proposal PROP-001 applied (rules)")
    assert texts[0].endswith("The run stays COMPLETED; tell the user the outcome and stop.")
    assert load_proposal(run_dir, proposal_id).status == "applied"
    assert _status(run_dir) == "COMPLETED"


def test_action_service_reject_leaves_artifacts_untouched(monkeypatch):
    from app.services import action_service
    from app.services.action_service import ActionBody

    run_id = _run_id()
    run_dir = build_run(_runs_dir(), "COMPLETED", run_id)
    proposal_id = _seed(run_dir, "rules", {"rules": RULE_VALID})
    before = _hashes(run_dir)
    thread_id, surface_id = _seed_manipulation_surface(run_id, proposal_id)
    texts = _capture_resume_text(monkeypatch)
    body = ActionBody(action_id=new_id(), surface_id=surface_id,
                      action={"name": "submit_choice",
                              "context": {"questionId": "q_prop", "selected": ["reject"]}})
    asyncio.run(action_service.submit_action(thread_id, body))
    assert texts[0] == ("Proposal PROP-001 rejected; no artifacts changed. "
                        "The run stays COMPLETED; tell the user the outcome and stop.")
    assert _hashes(run_dir) == before


def test_action_service_duplicate_action_id_replays(monkeypatch):
    from app.services import action_service
    from app.services.action_service import ActionBody

    run_id = _run_id()
    run_dir = build_run(_runs_dir(), "COMPLETED", run_id)
    proposal_id = _seed(run_dir, "rules", {"rules": RULE_VALID})
    thread_id, surface_id = _seed_manipulation_surface(run_id, proposal_id)
    _capture_resume_text(monkeypatch)
    action_id = new_id()

    def body():
        return ActionBody(action_id=action_id, surface_id=surface_id,
                          action={"name": "submit_choice",
                                  "context": {"questionId": "q_prop", "selected": ["reject"]}})

    first = asyncio.run(action_service.submit_action(thread_id, body()))
    second = asyncio.run(action_service.submit_action(thread_id, body()))
    assert second.duplicate and second.run_id == first.run_id
