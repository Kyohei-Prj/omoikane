import json
import re
import sys
from pathlib import Path

from validate_artifact import collect_errors

_USAGE = "usage: uv run python scripts/check_provenance.py <run_dir>"
_SCHEMA_PATH = Path(__file__).resolve().parent.parent / "schemas" / "axiom.schema.json"
_AXIOM_ID_PATTERN = re.compile(r'ex:axiomId "([^"]+)"')


def _artifact_paths(run_dir: str) -> dict:
    root = Path(run_dir)
    names = {"assertions": ("ontology", "assertions.json"), "ttl": ("ontology", "ontology.ttl"),
             "rules": ("rules", "rules.json"), "cqs": ("cqs", "cqs.json"),
             "glossary": ("terminology", "glossary.json")}
    return {key: root.joinpath(*parts) for key, parts in names.items()}


def _load_json(path: Path) -> object:
    return json.loads(path.read_text(encoding="utf-8"))


def _ids_of(artifacts: object, key: str) -> set:
    return {item[key] for item in artifacts if isinstance(item, dict) and key in item}


def _derivable_ids(rules: object, cqs: object, glossary: object) -> set:
    return _ids_of(rules, "rule_id") | _ids_of(cqs, "cq_id") | _ids_of(glossary, "term")


def _load_all(paths: dict) -> tuple:
    schema = _load_json(_SCHEMA_PATH)
    assertions = _load_json(paths["assertions"])
    ttl = paths["ttl"].read_text(encoding="utf-8")
    arts = [_load_json(paths[key]) for key in ("rules", "cqs", "glossary")]
    return schema, assertions, ttl, _derivable_ids(*arts)


def _schema_errors(assertions: list, schema: dict) -> list[str]:
    return [f"assertions[{i}]{msg}" for i, axiom in enumerate(assertions)
            for msg in collect_errors(axiom, schema)]


def _empty_evidence_errors(assertions: list) -> list[str]:
    return [f"{axiom['axiom_id']}: evidence is empty (D7 requires >=1)"
            for axiom in assertions if not axiom.get("evidence")]


def _unresolved_derived_errors(assertions: list, derivable: set) -> list[str]:
    return [f"{axiom['axiom_id']}: derived_from '{ref}' not in rules/cqs/glossary"
            for axiom in assertions for ref in axiom.get("derived_from", [])
            if ref not in derivable]


def _annotation_mismatch_errors(ledger: set, annotated: set) -> list[str]:
    missing = [f"axiom {aid} has no TTL annotation" for aid in sorted(ledger - annotated)]
    orphan = [f'TTL annotation "{aid}" not in ledger' for aid in sorted(annotated - ledger)]
    return missing + orphan


def _correspondence_errors(assertions: list, ttl: str) -> list[str]:
    if "owl:Axiom" not in ttl:
        return ["TTL contains no owl:Axiom annotations"]
    ledger = {axiom["axiom_id"] for axiom in assertions}
    return _annotation_mismatch_errors(ledger, set(_AXIOM_ID_PATTERN.findall(ttl)))


def _later_errors(assertions: list, ttl: str, derivable: set) -> list[str]:
    return (_empty_evidence_errors(assertions) + _unresolved_derived_errors(assertions, derivable)
            + _correspondence_errors(assertions, ttl))


def _try_load(run_dir: str):
    try:
        return _load_all(_artifact_paths(run_dir))
    except (OSError, ValueError) as exc:
        return f"cannot load artifacts: {exc}"


def _all_errors(schema: dict, assertions: object, ttl: str, derivable: set) -> list[str]:
    if not isinstance(assertions, list):
        return ["assertions.json must be a JSON array"]
    errors = _schema_errors(assertions, schema)
    return errors or _later_errors(assertions, ttl, derivable)


def _run_checks(run_dir: str) -> list[str]:
    loaded = _try_load(run_dir)
    if isinstance(loaded, str):
        return [loaded]
    return _all_errors(*loaded)


def _report(errors: list[str]) -> int:
    for error in errors:
        print(error, file=sys.stderr)
    print("FAILED" if errors else "OK")
    return 1 if errors else 0


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print(_USAGE, file=sys.stderr)
        return 2
    return _report(_run_checks(argv[1]))


if __name__ == "__main__":
    sys.exit(main(sys.argv))