"""修復パッチ適用：公理パッチを台帳へマージし、必要時のみ TTL を置換する。"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from validate_artifact import collect_errors

_USAGE = "usage: uv run python scripts/apply_repair.py <run_dir> <patch.json>"
_SCHEMA_PATH = Path(__file__).resolve().parent.parent / "schemas" / "axiom.schema.json"


def _load_json(path: Path) -> object:
    return json.loads(path.read_text(encoding="utf-8"))


def _id_of(axiom: object) -> object:
    return axiom.get("axiom_id") if isinstance(axiom, dict) else None


def _axiom_ids(assertions: list) -> list:
    return [_id_of(axiom) for axiom in assertions]


def _unknown_remove_errors(assertions: list, remove_ids: list) -> list[str]:
    known = set(_axiom_ids(assertions))
    return [f"remove_axiom_id not in ledger: {aid}" for aid in remove_ids if aid not in known]


def _without_removals(assertions: list, remove_ids: list) -> list:
    removed = set(remove_ids)
    return [axiom for axiom in assertions if _id_of(axiom) not in removed]


def _apply_upsert(merged: list, axiom: dict) -> list:
    ids = _axiom_ids(merged)
    if _id_of(axiom) in ids:
        merged[ids.index(_id_of(axiom))] = axiom
        return merged
    return [*merged, axiom]


def _apply_upserts(assertions: list, upserts: list, remove_ids: list) -> list:
    merged = _without_removals(assertions, remove_ids)
    for axiom in upserts:
        merged = _apply_upsert(merged, axiom)
    return merged


def _schema_errors(assertions: list, schema: dict) -> list[str]:
    return [f"assertions[{i}]{msg}" for i, axiom in enumerate(assertions)
            for msg in collect_errors(axiom, schema)]


def _ttl_errors(patch: dict) -> list[str]:
    return [] if isinstance(patch.get("ttl", ""), str) else ["ttl must be a string"]


def _shape_errors(ledger: object, patch: object) -> list[str]:
    ledger_errors = [] if isinstance(ledger, list) else ["assertions.json must be a JSON array"]
    patch_errors = [] if isinstance(patch, dict) else ["patch must be a JSON object"]
    return ledger_errors + patch_errors


def _field_errors(patch: dict) -> list[str]:
    fields = ("upsert_axioms", "remove_axiom_ids")
    return [f"{field} must be an array" for field in fields if not isinstance(patch.get(field, []), list)]


def _merged_and_errors(assertions: list, patch: dict, schema: dict) -> tuple:
    remove_ids = patch.get("remove_axiom_ids", [])
    upserts = patch.get("upsert_axioms", [])
    merged = _apply_upserts(assertions, upserts, remove_ids)
    errors = _unknown_remove_errors(assertions, remove_ids) + _schema_errors(merged, schema)
    return merged, errors + _ttl_errors(patch)


def _checked_merge(assertions: object, patch: object, schema: dict) -> tuple:
    shape_errors = _shape_errors(assertions, patch)
    field_errors = [] if shape_errors else _field_errors(patch)
    if shape_errors or field_errors:
        return [], shape_errors + field_errors
    return _merged_and_errors(assertions, patch, schema)


def _fail(errors: list[str]) -> int:
    for error in errors:
        print(error, file=sys.stderr)
    print("FAILED")
    return 1


def _write_ledger(path: Path, assertions: list) -> None:
    text = json.dumps(assertions, ensure_ascii=False, indent=2) + "\n"
    path.write_text(text, encoding="utf-8")


def _write_results(run_dir: Path, patch: dict, merged: list) -> None:
    _write_ledger(run_dir / "ontology" / "assertions.json", merged)
    if "ttl" in patch:
        (run_dir / "ontology" / "ontology.ttl").write_text(patch["ttl"], encoding="utf-8")


def _succeed(run_dir: Path, patch: dict, merged: list) -> int:
    _write_results(run_dir, patch, merged)
    print(f"OK upserted={len(patch.get('upsert_axioms', []))} removed={len(patch.get('remove_axiom_ids', []))}")
    return 0


def _run(run_dir: Path, patch_path: Path) -> int:
    ledger = _load_json(run_dir / "ontology" / "assertions.json")
    patch = _load_json(patch_path)
    merged, errors = _checked_merge(ledger, patch, _load_json(_SCHEMA_PATH))
    if errors: return _fail(errors)
    return _succeed(run_dir, patch, merged)


def _try_run(run_dir: Path, patch_path: Path) -> int:
    try:
        return _run(run_dir, patch_path)
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
        return _fail([str(exc)])


def main(argv: list[str]) -> int:
    if len(argv) != 3:
        print(_USAGE, file=sys.stderr)
        return 2
    return _try_run(Path(argv[1]), Path(argv[2]))


if __name__ == "__main__":
    sys.exit(main(sys.argv))
