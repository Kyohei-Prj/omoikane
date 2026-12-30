import asyncio
import json
from pathlib import Path

import pytest

from state.manifest import new_manifest

from app.db.models import A2uiSurface
from app.pipeline.review import ReviewError, apply_review_decisions, build_review_items
from app.protocols.a2ui.compiler import compile_review_surface
from app.protocols.a2ui.validator import ActionRejected, validate_review_action

REVIEW = {
    "run_id": "RUN-TEST",
    "approved_at": None,
    "items": [
        {"item_id": "RI-001", "rule_id": "BR-001", "classification": "AMBIGUOUS",
         "status": "NEEDS_REVIEW", "summary": "係員は申請を承認する",
         "judgment_questions": [
             {"ambiguity_id": "AM-001", "question": "承認とは何か",
              "interpretations": ["決定を記録する", "証書を発行する"],
              "impact": "high", "required_for_design": True}],
         "resolution": None, "resolution_status": "PENDING"},
        {"item_id": "RI-002", "rule_id": "BR-002", "classification": "CONFIRMED",
         "status": "CONFIRMED", "summary": "申請は書面で行う", "judgment_questions": [],
         "resolution": None, "resolution_status": "RESOLVED"},
        {"item_id": "RI-003", "rule_id": "BR-003", "classification": "AMBIGUOUS",
         "status": "NEEDS_REVIEW", "summary": "期限は3営業日",
         "judgment_questions": [
             {"ambiguity_id": "AM-003", "question": "期限の起算日はいつか",
              "interpretations": ["受理日", "通知日"],
              "impact": "high", "required_for_design": True}],
         "resolution": None, "resolution_status": "PENDING"},
    ],
}

RULES = [
    {"rule_id": "BR-001", "statement": "係員は申請を承認する",
     "ambiguities": [{"ambiguity_id": "AM-001", "question": "承認とは何か",
                      "interpretations": ["決定を記録する", "証書を発行する"],
                      "resolution": None}]},
    {"rule_id": "BR-003", "statement": "期限は3営業日",
     "ambiguities": [{"ambiguity_id": "AM-003", "question": "期限の起算日はいつか",
                      "interpretations": ["受理日", "通知日"], "resolution": None},
                     {"ambiguity_id": "AM-009", "question": "低影響の曖昧性",
                      "interpretations": ["X", "Y"], "resolution": None}]},
]

DECISIONS = {"AM-001": "決定を記録する", "AM-003": "UNSPECIFIED"}


def _run_dir(tmp_path: Path) -> Path:
    run_dir = tmp_path / "RUN-TEST"
    for sub in ("logs", "review", "rules"):
        (run_dir / sub).mkdir(parents=True)
    manifest = new_manifest("RUN-TEST")
    manifest["status"] = "AWAITING_APPROVAL"
    (run_dir / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False))
    (run_dir / "review" / "review.json").write_text(json.dumps(REVIEW, ensure_ascii=False))
    (run_dir / "rules" / "rules.json").write_text(json.dumps(RULES, ensure_ascii=False))
    return run_dir


def _load(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def _components(messages: list[dict]) -> list[dict]:
    return [c for m in messages
            for c in m.get("updateComponents", {}).get("components", [])]


def _review_surface(items: list[dict] | None = None) -> A2uiSurface:
    return A2uiSurface(id="s1", run_id="r1", kind="review", question_id="", question="",
                       options=[], items=build_review_items(REVIEW if items is None else items),
                       definition=[])


def test_build_review_items_maps_ambiguity_ids():
    items = build_review_items(REVIEW)
    assert items[0]["questions"][0]["question_id"] == "AM-001"
    assert items[1]["questions"] == []


def test_build_review_items_rejects_ids_unsafe_as_paths():
    bad = json.loads(json.dumps(REVIEW))
    bad["items"][0]["judgment_questions"][0]["ambiguity_id"] = "AM/001"
    with pytest.raises(ReviewError):
        build_review_items(bad)


def test_compile_binds_one_picker_per_question_to_its_own_path():
    pickers = [c for c in _components(compile_review_surface("s1", build_review_items(REVIEW)))
               if c.get("component") == "ChoicePicker"]
    assert [p["value"]["@path"] for p in pickers] == ["/answers/AM-001", "/answers/AM-003"]
    assert all(p["options"][-1]["value"] == "UNSPECIFIED" for p in pickers)


def test_compile_submit_collects_the_whole_answers_object():
    buttons = [c for c in _components(compile_review_surface("s1", build_review_items(REVIEW)))
               if c.get("component") == "Button"]
    assert buttons[0]["action"]["event"]["name"] == "submit_review"
    assert buttons[0]["action"]["event"]["context"] == {"answers": {"@path": "/answers"}}


def test_validate_review_action_unwraps_picker_arrays():
    result = validate_review_action(
        _review_surface(),
        {"name": "submit_review",
         "context": {"answers": {"AM-001": ["決定を記録する"], "AM-003": ["UNSPECIFIED"]}}})
    assert result == {"AM-001": "決定を記録する", "AM-003": "UNSPECIFIED"}


@pytest.mark.parametrize("answers", [
    {"AM-001": ["決定を記録する"]},
    {"AM-001": ["決定を記録する"], "AM-003": ["勝手に裁定"]},
    {"AM-001": ["決定を記録する"], "AM-999": ["受理日"]},
    {"AM-001": ["決定を記録する", "証書を発行する"], "AM-003": ["受理日"]},
])
def test_validate_review_action_rejects(answers):
    with pytest.raises(ActionRejected):
        validate_review_action(_review_surface(),
                               {"name": "submit_review", "context": {"answers": answers}})


def test_validate_review_action_rejects_wrong_name_and_shape():
    surface = _review_surface()
    with pytest.raises(ActionRejected):
        validate_review_action(surface, {"name": "submit_choice", "context": {"answers": DECISIONS}})
    with pytest.raises(ActionRejected):
        validate_review_action(surface, {"name": "submit_review", "context": {"answers": []}})


def test_all_confirmed_review_needs_no_answers():
    confirmed = [dict(REVIEW["items"][1])]
    surface = A2uiSurface(id="s2", run_id="r1", kind="review", question_id="", question="",
                          options=[], items=build_review_items(
                              {"run_id": "RUN-TEST", "approved_at": None, "items": confirmed}),
                          definition=[])
    result = validate_review_action(surface, {"name": "submit_review", "context": {"answers": {}}})
    assert result == {}


def test_apply_review_decisions_writes_back_and_approves(tmp_path):
    run_dir = _run_dir(tmp_path)
    summary = asyncio.run(apply_review_decisions(run_dir, DECISIONS))
    assert summary == "Review approved; 1 resolved, 1 left unspecified."
    review = {i["item_id"]: i for i in _load(run_dir / "review" / "review.json")["items"]}
    assert review["RI-001"]["resolution"] == "決定を記録する"
    assert review["RI-001"]["resolution_status"] == "RESOLVED"
    assert review["RI-003"]["resolution"] == "UNSPECIFIED"
    assert review["RI-003"]["resolution_status"] == "UNSPECIFIED"
    assert review["RI-002"]["resolution_status"] == "RESOLVED"
    assert _load(run_dir / "review" / "review.json")["approved_at"] is not None
    rules = _load(run_dir / "rules" / "rules.json")
    assert rules[0]["ambiguities"][0]["resolution"] == "決定を記録する"
    assert rules[1]["ambiguities"][0]["resolution"] == "UNSPECIFIED"
    assert rules[1]["ambiguities"][1]["resolution"] is None
    manifest = _load(run_dir / "manifest.json")
    assert manifest["status"] == "GENERATING_CQ"
    assert manifest["approval"]["status"] == "approved"
    assert "AM-001: 決定を記録する" in (run_dir / "logs" / "approval.txt").read_text()
    assert (run_dir / "logs" / "manifest-pre-approve.json").is_file()


def test_second_apply_replays_without_reapproving(tmp_path):
    run_dir = _run_dir(tmp_path)
    first = asyncio.run(apply_review_decisions(run_dir, DECISIONS))
    second = asyncio.run(apply_review_decisions(run_dir, DECISIONS))
    assert first == second == "Review approved; 1 resolved, 1 left unspecified."
    assert _load(run_dir / "manifest.json")["status"] == "GENERATING_CQ"


def test_replay_rejects_different_rulings(tmp_path):
    run_dir = _run_dir(tmp_path)
    asyncio.run(apply_review_decisions(run_dir, DECISIONS))
    with pytest.raises(ReviewError, match="different ruling"):
        asyncio.run(apply_review_decisions(
            run_dir, {"AM-001": "証書を発行する", "AM-003": "受理日"}))


def test_missing_review_file_is_a_review_error(tmp_path):
    run_dir = _run_dir(tmp_path)
    (run_dir / "review" / "review.json").unlink()
    with pytest.raises(ReviewError, match="cannot apply"):
        asyncio.run(apply_review_decisions(run_dir, DECISIONS))


def test_manifest_past_approval_without_record_raises(tmp_path):
    run_dir = _run_dir(tmp_path)
    manifest = _load(run_dir / "manifest.json")
    manifest["status"] = "GENERATING_CQ"
    (run_dir / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False))
    with pytest.raises(ReviewError, match="never approved"):
        asyncio.run(apply_review_decisions(run_dir, DECISIONS))


def test_duplicate_questions_are_presented_once():
    review = json.loads(json.dumps(REVIEW))
    review["items"][2]["judgment_questions"] = [
        dict(review["items"][0]["judgment_questions"][0])]
    items = build_review_items(review)
    assert items[0]["questions"][0]["question_id"] == "AM-001"
    assert items[2]["questions"] == []


def test_multi_question_item_records_every_ruling(tmp_path):
    run_dir = _run_dir(tmp_path)
    review = json.loads(json.dumps(REVIEW))
    review["items"][0]["judgment_questions"].append(
        {"ambiguity_id": "AM-002", "question": "記録方式は?",
         "interpretations": ["電子のみ"], "impact": "high", "required_for_design": True})
    rules = json.loads(json.dumps(RULES))
    rules[0]["ambiguities"].append({"ambiguity_id": "AM-002", "question": "記録方式は?",
                                    "interpretations": ["電子のみ"], "resolution": None})
    (run_dir / "review" / "review.json").write_text(json.dumps(review, ensure_ascii=False))
    (run_dir / "rules" / "rules.json").write_text(json.dumps(rules, ensure_ascii=False))
    asyncio.run(apply_review_decisions(run_dir, {"AM-001": "決定を記録する",
                                                 "AM-002": "UNSPECIFIED",
                                                 "AM-003": "受理日"}))
    items = {i["item_id"]: i for i in _load(run_dir / "review" / "review.json")["items"]}
    assert items["RI-001"]["resolution"] == "決定を記録する; UNSPECIFIED"
    assert items["RI-001"]["resolution_status"] == "RESOLVED"