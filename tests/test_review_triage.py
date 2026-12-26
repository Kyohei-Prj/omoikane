import json
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]

CONFIRMED_RULE = {"rule_id": "BR-001", "statement": "申請者は申請を提出できる。",
                  "classification": "CONFIRMED", "evidence_ids": ["EV-001"], "ambiguities": []}
AMBIGUOUS_RULE = {
    "rule_id": "BR-002", "statement": "管理者は申請を承認する。",
    "classification": "AMBIGUOUS", "evidence_ids": ["EV-002"],
    "ambiguities": [{"ambiguity_id": "AMB-001", "question": "管理者と申請者は同一人物でもよいか",
                     "interpretations": ["same_person_allowed", "different_person_required"],
                     "impact": "high", "required_for_design": True, "resolution": None}]}
LOW_IMPACT_RULE = {
    "rule_id": "BR-003", "statement": "申請は速やかに処理される。",
    "classification": "AMBIGUOUS", "evidence_ids": ["EV-003"],
    "ambiguities": [{"ambiguity_id": "AMB-002", "question": "速やかとは何らか",
                     "interpretations": ["24時間以内", "営業日内"],
                     "impact": "low", "required_for_design": False, "resolution": None}]}
RESOLVED_RULE = {
    "rule_id": "BR-004", "statement": "承認者は1人である。",
    "classification": "INFERRED", "evidence_ids": ["EV-004"],
    "ambiguities": [{"ambiguity_id": "AMB-003", "question": "承認者の多重性はか",
                     "interpretations": ["1人", "複数"], "impact": "high",
                     "required_for_design": True, "resolution": "1人のみ"}]}


def _write_rules(tmp_path, rules) -> Path:
    path = tmp_path / "rules" / "rules.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(rules, ensure_ascii=False), encoding="utf-8")
    return tmp_path


def run_triage(run_dir) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, "scripts/review_triage.py", str(run_dir)],
                          cwd=REPO_ROOT, capture_output=True, text=True)


def review_of(run_dir) -> dict:
    return json.loads((run_dir / "review" / "review.json").read_text(encoding="utf-8"))


def test_triage_selects_only_high_impact_unresolved(tmp_path):
    run_dir = _write_rules(tmp_path, [CONFIRMED_RULE, AMBIGUOUS_RULE, LOW_IMPACT_RULE, RESOLVED_RULE])
    result = run_triage(run_dir)
    assert result.returncode == 0 and result.stdout.strip().endswith("OK")
    review = review_of(run_dir)
    statuses = {item["rule_id"]: item["status"] for item in review["items"]}
    assert statuses == {"BR-001": "CONFIRMED", "BR-002": "NEEDS_REVIEW",
                        "BR-003": "CONFIRMED", "BR-004": "CONFIRMED"}


def test_triage_item_carries_question_and_pending_status(tmp_path):
    run_dir = _write_rules(tmp_path, [AMBIGUOUS_RULE])
    run_triage(run_dir)
    item = review_of(run_dir)["items"][0]
    assert item["status"] == "NEEDS_REVIEW" and item["resolution_status"] == "PENDING"
    assert item["judgment_questions"][0]["ambiguity_id"] == "AMB-001"


def test_triage_confirmed_item_is_resolved_without_question(tmp_path):
    run_dir = _write_rules(tmp_path, [CONFIRMED_RULE])
    run_triage(run_dir)
    item = review_of(run_dir)["items"][0]
    assert item["judgment_questions"] == [] and item["resolution_status"] == "RESOLVED"


def test_triage_uses_manifest_run_id(tmp_path):
    _write(tmp_path / "manifest.json", {"run_id": "RUN-X"})
    run_dir = _write_rules(tmp_path, [CONFIRMED_RULE])
    run_triage(run_dir)
    assert review_of(run_dir)["run_id"] == "RUN-X" and review_of(run_dir)["approved_at"] is None


def _write(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")


def test_triage_missing_rules_exits_1(tmp_path):
    result = run_triage(tmp_path)
    assert result.returncode == 1 and "FAILED" in result.stdout


def test_triage_wrong_argc_exits_2():
    result = subprocess.run([sys.executable, "scripts/review_triage.py"],
                            cwd=REPO_ROOT, capture_output=True, text=True)
    assert result.returncode == 2 and "usage" in result.stderr
