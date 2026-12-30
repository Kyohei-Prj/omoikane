"""Runbook §3's write-back. The orchestrator never performs these steps."""

import json
import re
from datetime import datetime, timezone
from pathlib import Path

from app.pipeline.scripts import OMOIKANE_ROOT, run_script, write_atomic

UNSPECIFIED = "UNSPECIFIED"
_SAFE_ID = re.compile(r"^[A-Za-z0-9_-]+$")


class ReviewError(RuntimeError):
    pass


def build_review_items(review: dict) -> list[dict]:
    return [{"item_id": item["item_id"], "rule_id": item["rule_id"],
             "status": item["status"], "summary": item["summary"],
             "questions": [_question(q) for q in item["judgment_questions"]]}
            for item in review["items"]]


def _question(question: dict) -> dict:
    if not _SAFE_ID.match(question["ambiguity_id"] or ""):
        raise ReviewError(f"ambiguity_id is not usable as a data path: {question['ambiguity_id']!r}")
    return {"question_id": question["ambiguity_id"], "question": question["question"],
            "interpretations": question["interpretations"], "impact": question["impact"]}


async def apply_review_decisions(run_dir: Path, decisions: dict[str, str]) -> str:
    review, rules = _load_pair(run_dir)
    resolved, unspecified = _fill(review, rules, decisions)
    _persist(run_dir, review, rules)
    await _approve(run_dir)
    write_atomic(run_dir / "logs" / "approval.txt",
                 _approval_record(review, decisions, resolved, unspecified))
    return f"Review approved; {resolved} resolved, {unspecified} left unspecified."


def _load_pair(run_dir: Path) -> tuple[dict, list]:
    review = json.loads((run_dir / "review" / "review.json").read_text(encoding="utf-8"))
    rules = json.loads((run_dir / "rules" / "rules.json").read_text(encoding="utf-8"))
    return review, rules


def _fill(review: dict, rules: list, decisions: dict[str, str]) -> tuple[int, int]:
    resolved, unspecified = _fill_review(review, decisions)
    _fill_rules(rules, decisions)
    return resolved, unspecified


def _fill_review(review: dict, decisions: dict[str, str]) -> tuple[int, int]:
    review["approved_at"] = datetime.now(timezone.utc).isoformat()
    counts = {"RESOLVED": 0, "UNSPECIFIED": 0}
    for item in review["items"]:
        if item["status"] == "NEEDS_REVIEW":
            _resolve_item(item, decisions, counts)
    return counts["RESOLVED"], counts["UNSPECIFIED"]


def _resolve_item(item: dict, decisions: dict[str, str], counts: dict[str, int]) -> None:
    rulings = [decisions[q["ambiguity_id"]] for q in item["judgment_questions"]]
    status = "RESOLVED" if any(r != UNSPECIFIED for r in rulings) else "UNSPECIFIED"
    item["resolution_status"] = status
    item["resolution"] = rulings[0] if len(rulings) == 1 else "; ".join(rulings)
    counts[status] += 1


def _fill_rules(rules: list, decisions: dict[str, str]) -> None:
    for rule in rules:
        for ambiguity in rule.get("ambiguities", []):
            if ambiguity.get("ambiguity_id") in decisions:
                ambiguity["resolution"] = decisions[ambiguity["ambiguity_id"]]


def _persist(run_dir: Path, review: dict, rules: list) -> None:
    _save_json(run_dir / "review" / "review.json", review)
    _save_json(run_dir / "rules" / "rules.json", rules)


def _save_json(path: Path, value) -> None:
    write_atomic(path, json.dumps(value, ensure_ascii=False, indent=2) + "\n")


async def _approve(run_dir: Path) -> None:
    result = await run_script("state/transition.py", "approve", str(run_dir),
                              run_dir=run_dir, log_name="transition-approve.txt",
                              root=OMOIKANE_ROOT)
    if not result.ok:
        raise ReviewError(result.stderr.strip() or "transition approve failed")


def _approval_record(review: dict, decisions: dict[str, str], resolved: int,
                     unspecified: int) -> str:
    rulings = "".join(f"  {qid}: {value}\n" for qid, value in decisions.items())
    return (f"run_id: {review['run_id']}\napproved_at: {review['approved_at']}\n"
            f"resolved: {resolved} unspecified: {unspecified}\nrulings:\n{rulings}")