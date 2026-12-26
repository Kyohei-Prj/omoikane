"""レビュー項目のトリアージ：ルール抽出結果から人間確認が必要な意味的判断事項を選別する。"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from validate_artifact import collect_errors, local_registry

_USAGE = "usage: uv run python scripts/review_triage.py <run_dir>"
_REPO_ROOT = Path(__file__).resolve().parents[1]
_SCHEMA_PATH = _REPO_ROOT / "schemas" / "review.schema.json"


def _load_json(path: Path) -> object:
    return json.loads(path.read_text(encoding="utf-8"))


def _run_id_of(run_dir: Path) -> str:
    manifest = run_dir / "manifest.json"
    if manifest.is_file():
        return str(_load_json(manifest).get("run_id", run_dir.name))
    return run_dir.name


def _needs_judgment(ambiguity: dict) -> bool:
    # 未解決かつ（影響大 or 設計を左右する）ものだけを人間に提示する。
    return (ambiguity.get("resolution") is None
            and (ambiguity.get("impact") == "high" or ambiguity.get("required_for_design") is True))


def _structured(ambiguities: list) -> list:
    # 旧形式（自由文字列の ambiguities）は判断質問を生成できないため対象外。
    return [ambiguity for ambiguity in ambiguities if isinstance(ambiguity, dict)]


def _questions_of(rule: dict) -> list[dict]:
    return [{key: ambiguity.get(key) for key in
             ("ambiguity_id", "question", "interpretations", "impact", "required_for_design")}
            for ambiguity in _structured(rule.get("ambiguities", [])) if _needs_judgment(ambiguity)]


def _review_item(seq: int, rule: dict) -> dict:
    questions = _questions_of(rule)
    needs_review = bool(questions)
    return {"item_id": f"RI-{seq:03d}", "rule_id": rule.get("rule_id"),
            "classification": rule.get("classification", "CONFIRMED"),
            "status": "NEEDS_REVIEW" if needs_review else "CONFIRMED",
            "summary": rule.get("statement", ""), "judgment_questions": questions,
            "resolution": None,
            "resolution_status": "PENDING" if needs_review else "RESOLVED"}


def _build_review(run_dir: Path) -> dict:
    rules = _load_json(run_dir / "rules" / "rules.json")
    if not isinstance(rules, list):
        raise ValueError("rules/rules.json must be a JSON array")
    return {"run_id": _run_id_of(run_dir), "approved_at": None,
            "items": [_review_item(seq, rule) for seq, rule in enumerate(rules, start=1)]}


def _schema_errors(review: dict) -> list[str]:
    schema = _load_json(_SCHEMA_PATH)
    return collect_errors(review, schema, local_registry(str(_SCHEMA_PATH)))


def _write(run_dir: Path, review: dict) -> Path:
    path = run_dir / "review" / "review.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(review, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return path


def _summarize(review: dict) -> str:
    needs = [item for item in review["items"] if item["status"] == "NEEDS_REVIEW"]
    questions = sum(len(item["judgment_questions"]) for item in needs)
    return (f"items={len(review['items'])} needs_review={len(needs)} "
            f"judgment_questions={questions}")


def _run(run_dir: Path) -> int:
    try:
        review = _build_review(run_dir)
        errors = _schema_errors(review)
    except (OSError, ValueError) as exc:
        print(f"cannot build review: {exc}", file=sys.stderr)
        print("FAILED")
        return 1
    if errors:
        for error in errors:
            print(error, file=sys.stderr)
        print("FAILED")
        return 1
    _write(run_dir, review)
    print(_summarize(review))
    print("OK")
    return 0


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print(_USAGE, file=sys.stderr)
        return 2
    return _run(Path(argv[1]))


if __name__ == "__main__":
    sys.exit(main(sys.argv))
