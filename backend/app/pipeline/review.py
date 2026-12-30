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
    """Runbook §3.3 merges identical questions: each ambiguity is presented once."""
    seen: set[str] = set()
    return [{"item_id": item["item_id"], "rule_id": item["rule_id"],
             "status": item["status"], "summary": item["summary"],
             "questions": _unique_questions(item, seen)}
            for item in review["items"]]


def _unique_questions(item: dict, seen: set[str]) -> list[dict]:
    questions = []
    for raw in item["judgment_questions"]:
        question = _question(raw)
        if question["question_id"] not in seen:
            seen.add(question["question_id"])
            questions.append(question)
    return questions


def _question(question: dict) -> dict:
    if not _SAFE_ID.match(question["ambiguity_id"] or ""):
        raise ReviewError(f"ambiguity_id is not usable as a data path: {question['ambiguity_id']!r}")
    return {"question_id": question["ambiguity_id"], "question": question["question"],
            "interpretations": question["interpretations"], "impact": question["impact"]}


async def apply_review_decisions(run_dir: Path, decisions: dict[str, str]) -> str:
    try:
        return await _apply(run_dir, decisions)
    except (OSError, ValueError, KeyError) as exc:
        raise ReviewError(f"cannot apply review decisions: {exc}") from exc


async def _apply(run_dir: Path, decisions: dict[str, str]) -> str:
    if _approved_elsewhere(run_dir):
        _reject_different_decisions(run_dir, decisions)
        return _replayed_summary(run_dir)
    review, rules = _load_pair(run_dir)
    resolved, unspecified = _fill(review, rules, decisions)
    _persist(run_dir, review, rules)
    await _approve(run_dir)
    _record_approval(run_dir, review, decisions, resolved, unspecified)
    return _summary(resolved, unspecified)


def _approved_elsewhere(run_dir: Path) -> bool:
    status = _load_json(run_dir / "manifest.json")["status"]
    if status == "AWAITING_APPROVAL":
        return False
    if _load_json(run_dir / "review" / "review.json").get("approved_at") is not None:
        return True
    raise ReviewError(f"manifest is in {status} but review.json was never approved")


def _reject_different_decisions(run_dir: Path, decisions: dict[str, str]) -> None:
    recorded = {a["ambiguity_id"]: a.get("resolution")
                for rule in _load_json(run_dir / "rules" / "rules.json")
                for a in rule.get("ambiguities", [])}
    for question_id, value in decisions.items():
        if recorded.get(question_id) != value:
            raise ReviewError(
                f"review already approved with a different ruling for {question_id}")


def _replayed_summary(run_dir: Path) -> str:
    items = [i for i in _load_json(run_dir / "review" / "review.json")["items"]
             if i["status"] == "NEEDS_REVIEW"]
    resolved = sum(i["resolution_status"] == "RESOLVED" for i in items)
    unspecified = sum(i["resolution_status"] == "UNSPECIFIED" for i in items)
    return _summary(resolved, unspecified)


def _summary(resolved: int, unspecified: int) -> str:
    return f"Review approved; {resolved} resolved, {unspecified} left unspecified."


def _load_pair(run_dir: Path) -> tuple[dict, list]:
    return (_load_json(run_dir / "review" / "review.json"),
            _load_json(run_dir / "rules" / "rules.json"))


def _load_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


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


def _record_approval(run_dir: Path, review: dict, decisions: dict[str, str],
                     resolved: int, unspecified: int) -> None:
    write_atomic(run_dir / "logs" / "approval.txt",
                 _approval_record(review, decisions, resolved, unspecified))


def _approval_record(review: dict, decisions: dict[str, str], resolved: int,
                     unspecified: int) -> str:
    rulings = "".join(f"  {qid}: {value}\n" for qid, value in decisions.items())
    return (f"run_id: {review['run_id']}\napproved_at: {review['approved_at']}\n"
            f"resolved: {resolved} unspecified: {unspecified}\nrulings:\n{rulings}")