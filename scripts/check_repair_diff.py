"""修復前後の差分検査：指定された対象だけが変更され、対象外の公理・クエリが壊れていないことを検証する。"""
import hashlib
import json
import sys
from pathlib import Path

_USAGE = ("usage: uv run python scripts/check_repair_diff.py "
          "<pre_dir> <post_dir> <diagnosis.json>")
_CHAIN_FAMILIES = ("rules/", "cqs/", "terminology/", "ontology/", "sparql/")
_ALLOWED_BY_TYPE = {
    "AXIOM": ("ontology/assertions.json", "ontology/ontology.ttl"),
    "ONTOLOGY_TTL": ("ontology/assertions.json", "ontology/ontology.ttl"),
    "SPARQL_QUERY": ("sparql/queries.json",),
    "CQ": ("cqs/cqs.json",),
    "RULE": ("rules/rules.json",),
    "GLOSSARY_TERM": ("terminology/glossary.json",),
    "SHACL_SHAPE": ("ontology/shapes.ttl",),
    "VALIDATION_SCRIPT": (),
}


def _digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _files_of(root: Path) -> dict:
    if not root.is_dir():
        return {}
    return {path.relative_to(root).as_posix(): path for path in sorted(root.rglob("*"))
            if path.is_file()}


def _changed_files(pre: Path, post: Path) -> set:
    before, after = _files_of(pre), _files_of(post)
    changed = {rel for rel in before.keys() | after.keys()
               if rel not in before or rel not in after
               or _digest(before[rel]) != _digest(after[rel])}
    return changed


def _allowed_files(artifact: dict, scope: str, pre_dir: Path) -> set:
    if scope == "DEPENDENCY_CHAIN":
        return set()
    allowed = set(_ALLOWED_BY_TYPE.get(artifact.get("type"), ()))
    if artifact.get("type") == "SPARQL_QUERY":
        # SPARQL_QUERY 成果物は queries.json と 1:1 同期の .rq ファイル列で実体化されるため、
        # パッチ修復は両方を同時に変更しうる（例: namespace 整列）。
        allowed.add("sparql/queries.json")
        allowed.update(f"sparql/{path.name}" for path in (pre_dir / "sparql").glob("*.rq"))
    return allowed


def _unexpected_files(changed: set, artifact: dict, scope: str, pre_dir: Path) -> list[str]:
    if scope == "DEPENDENCY_CHAIN":
        outside = [rel for rel in sorted(changed) if not rel.startswith(_CHAIN_FAMILIES)]
        return [f"{rel}: changed outside dependency chain artifacts" for rel in outside]
    allowed = _allowed_files(artifact, scope, pre_dir)
    return [f"{rel}: changed but not the repair target "
            f"({artifact.get('type')} {artifact.get('id')})"
            for rel in sorted(changed - allowed)]


def _axiom_map(run_dir: Path) -> dict:
    path = run_dir / "ontology" / "assertions.json"
    if not path.is_file():
        return {}
    assertions = json.loads(path.read_text(encoding="utf-8"))
    return {a["axiom_id"]: a for a in assertions if isinstance(a, dict) and "axiom_id" in a}


def _axiom_errors(pre: Path, post: Path, target_id: str) -> list[str]:
    before, after = _axiom_map(pre), _axiom_map(post)
    if not before and not after:
        return []
    errors = [f"axiom {aid}: non-target axiom missing after repair"
              for aid in sorted(before.keys() - {target_id}) if aid not in after]
    errors += [f"axiom {aid}: non-target axiom changed after repair"
               for aid in sorted((before.keys() & after.keys()) - {target_id})
               if before[aid] != after[aid]]
    return errors


def _run(pre: Path, post: Path, diagnosis_path: Path) -> int:
    diagnosis = json.loads(diagnosis_path.read_text(encoding="utf-8"))
    repair = diagnosis.get("repair", {})
    artifact = diagnosis.get("affected_artifact", {})
    scope = repair.get("scope", "ARTIFACT")
    errors = _unexpected_files(_changed_files(pre, post), artifact, scope, pre)
    if scope != "DEPENDENCY_CHAIN":
        errors += _axiom_errors(pre, post, str(artifact.get("id", "")))
    for error in errors:
        print(error, file=sys.stderr)
    print("FAILED" if errors else "OK")
    return 1 if errors else 0


def main(argv: list[str]) -> int:
    if len(argv) != 4:
        print(_USAGE, file=sys.stderr)
        return 2
    try:
        return _run(Path(argv[1]), Path(argv[2]), Path(argv[3]))
    except (OSError, ValueError, KeyError) as exc:
        print(f"{exc}", file=sys.stderr)
        print("FAILED")
        return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
