"""成果物間の参照整合性検証（JSON Schema による構造検証の次の段のゲート）。"""
import json
import sys
from pathlib import Path

_USAGE = "usage: uv run python scripts/check_references.py <run_dir>"


def _load_json(path: Path) -> object:
    return json.loads(path.read_text(encoding="utf-8"))


def _maybe(path: Path) -> object:
    return _load_json(path) if path.is_file() else None


def _ids(items: object, key: str) -> set:
    return {item[key] for item in items or [] if isinstance(item, dict) and key in item}


def _refs_of(items: object, key: str) -> list:
    # 値がリスト（related_rules）でもスカラー（cq_id / rule_id）でも参照として集める。
    refs = []
    for item in items or []:
        if not isinstance(item, dict):
            continue
        value = item.get(key)
        if isinstance(value, list):
            refs += value
        elif value is not None:
            refs.append(value)
    return refs


def _unresolved(refs: list, known: set, label: str) -> list[str]:
    return [f"{label}: references unknown id '{ref}'" for ref in refs if ref not in known]


def _check_glossary(glossary: list, rule_ids: set) -> list[str]:
    return _unresolved(_refs_of(glossary, "related_rules"), rule_ids, "glossary")


def _check_cqs(cqs: list, rule_ids: set) -> list[str]:
    return _unresolved(_refs_of(cqs, "related_rules"), rule_ids, "cqs")


def _check_queries(queries: list, cq_ids: set) -> list[str]:
    return _unresolved(_refs_of(queries, "cq_id"), cq_ids, "queries")


def _check_review(review: dict, rule_ids: set) -> list[str]:
    return _unresolved(_refs_of(review.get("items") if review else [], "rule_id"),
                       rule_ids, "review")


def _errors(run_dir: Path) -> list[str]:
    rules_path = run_dir / "rules" / "rules.json"
    if not rules_path.is_file():
        return ["rules/rules.json is required"]
    rules = _load_json(rules_path)
    rule_ids = _ids(rules, "rule_id")
    cqs = _maybe(run_dir / "cqs" / "cqs.json")
    cq_ids = _ids(cqs, "cq_id")
    checks = [_check_glossary(_maybe(run_dir / "terminology" / "glossary.json"), rule_ids),
              _check_cqs(cqs, rule_ids),
              _check_queries(_maybe(run_dir / "sparql" / "queries.json"), cq_ids),
              _check_review(_maybe(run_dir / "review" / "review.json"), rule_ids)]
    return [error for group in checks for error in group]


def _report(errors: list[str]) -> int:
    for error in errors:
        print(error, file=sys.stderr)
    print("FAILED" if errors else "OK")
    return 1 if errors else 0


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print(_USAGE, file=sys.stderr)
        return 2
    try:
        return _report(_errors(Path(argv[1])))
    except (OSError, ValueError) as exc:
        return _report([f"cannot load artifacts: {exc}"])


if __name__ == "__main__":
    sys.exit(main(sys.argv))
