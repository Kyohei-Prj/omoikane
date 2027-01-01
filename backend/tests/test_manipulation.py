"""The post-COMPLETED manipulation path: propose half. StubChild + build_run, real
extract_reply.py, no LLM."""

import asyncio
import json

import pytest

from app.pipeline.manipulation import (ProposalError, ReplyContractError, load_proposal,
                                       propose)

from run_fixture import StubChild, build_run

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