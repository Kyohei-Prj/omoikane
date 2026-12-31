"""The stage protocol against REAL scripts: a scripted child stands in for the stage LLM,
everything else (extract_reply, validate_artifact, review_triage, transition.py) is the
authoritative CLI. Proves run_stage wiring end to end before any ADK or frontend exists.
"""

import asyncio
import json
from pathlib import Path

import pytest

from state.manifest import new_manifest

from app.pipeline import stage_runner
from app.pipeline.scripts import OMOIKANE_ROOT

VALID_RULE = {
    "rule_id": "BR-001", "statement": "係員は申請を承認する", "subject": "係員",
    "action": "承認する", "conditions": [], "exceptions": [], "evidence_ids": ["EV-001"],
    "confidence": 0.9, "classification": "AMBIGUOUS",
    "ambiguities": [{"ambiguity_id": "AM-001", "question": "承認とは何か",
                     "interpretations": ["決定を記録する", "証書を発行する"],
                     "impact": "high", "required_for_design": True, "resolution": None}],
}


def _fixture_run(tmp_path: Path) -> Path:
    run_dir = tmp_path / "RUN-TEST"
    (run_dir / "logs").mkdir(parents=True)
    manifest = new_manifest("RUN-TEST")
    manifest["status"] = "EXTRACTING_RULES"
    manifest["current_stage"] = "extracting_rules"
    (run_dir / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False), encoding="utf-8")
    (run_dir / "source-normalized.txt").write_text("係員は申請を承認する。", encoding="utf-8")
    return run_dir


def _scripted_child(captured: dict):
    async def child(agent: str, packet: str) -> str:
        captured["agent"], captured["packet"] = agent, packet
        return json.dumps({"rules": [VALID_RULE]}, ensure_ascii=False)
    return child


def _state(run_dir: Path) -> str:
    return json.loads((run_dir / "manifest.json").read_text(encoding="utf-8"))["status"]


def test_extract_rules_drives_to_awaiting_approval(tmp_path):
    run_dir = _fixture_run(tmp_path)
    captured: dict = {}
    result = asyncio.run(stage_runner.run_stage(run_dir, "extract_rules", _scripted_child(captured)))
    assert result["status"] == "stage_complete"
    assert result["state"] == "AWAITING_APPROVAL"
    assert _state(run_dir) == "AWAITING_APPROVAL"


def test_reply_rules_and_review_are_persisted(tmp_path):
    run_dir = _fixture_run(tmp_path)
    asyncio.run(stage_runner.run_stage(run_dir, "extract_rules", _scripted_child({})))
    rules = json.loads((run_dir / "rules" / "rules.json").read_text(encoding="utf-8"))
    assert rules[0]["rule_id"] == "BR-001"
    review = json.loads((run_dir / "review" / "review.json").read_text(encoding="utf-8"))
    assert review["items"][0]["status"] == "NEEDS_REVIEW"


def test_child_receives_prompt_and_inlined_source(tmp_path):
    run_dir = _fixture_run(tmp_path)
    captured: dict = {}
    asyncio.run(stage_runner.run_stage(run_dir, "extract_rules", _scripted_child(captured)))
    assert captured["agent"] == "rule-analyst"
    assert "係員は申請を承認する。" in captured["packet"]


def test_child_receives_the_output_schema(tmp_path):
    run_dir = _fixture_run(tmp_path)
    captured: dict = {}
    asyncio.run(stage_runner.run_stage(run_dir, "extract_rules", _scripted_child(captured)))
    assert '"statement"' in captured["packet"]
    assert '"subject"' in captured["packet"]


def test_reply_is_saved_as_evidence(tmp_path):
    run_dir = _fixture_run(tmp_path)
    asyncio.run(stage_runner.run_stage(run_dir, "extract_rules", _scripted_child({})))
    assert (run_dir / "logs" / "agent-reply-extract_rules.txt").is_file()


def test_wrong_state_is_refused_not_forced(tmp_path):
    run_dir = _fixture_run(tmp_path)
    manifest = json.loads((run_dir / "manifest.json").read_text(encoding="utf-8"))
    manifest["status"] = "INGESTING"
    (run_dir / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    result = asyncio.run(stage_runner.run_stage(run_dir, "extract_rules", _scripted_child({})))
    assert result["status"] == "state_mismatch"
    assert _state(run_dir) == "INGESTING"


def test_schema_invalid_reply_is_a_contract_failure_not_a_transition(tmp_path):
    run_dir = _fixture_run(tmp_path)

    async def bad_child(agent: str, packet: str) -> str:
        return json.dumps({"rules": [{"rule_id": "BR-001"}]}, ensure_ascii=False)

    result = asyncio.run(stage_runner.run_stage(run_dir, "extract_rules", bad_child))
    assert result["status"] == "contract_failed"
    assert _state(run_dir) == "EXTRACTING_RULES"