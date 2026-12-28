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
# LOCAL/ENTITY 診断では、診断対象エントリだけが変更されていなければならない。
_ENTRY_SPECS = {
    "RULE": ("rules/rules.json", "rule_id"),
    "CQ": ("cqs/cqs.json", "cq_id"),
    "GLOSSARY_TERM": ("terminology/glossary.json", "term"),
    "SPARQL_QUERY": ("sparql/queries.json", "query_id"),
}
_ENTRY_SCOPES = ("LOCAL", "ENTITY")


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


def _axiom_errors(pre: Path, post: Path, target_ids: set) -> list[str]:
    before, after = _axiom_map(pre), _axiom_map(post)
    if not before and not after:
        return []
    errors = [f"axiom {aid}: non-target axiom missing after repair"
              for aid in sorted(before.keys() - target_ids) if aid not in after]
    errors += [f"axiom {aid}: non-target axiom changed after repair"
               for aid in sorted((before.keys() & after.keys()) - target_ids)
               if before[aid] != after[aid]]
    return errors


def _failures_of(diagnosis: dict) -> list:
    # バッチ修復（監査修復ループ）は {"failures": [...]} 形式で複数 finding を受ける。
    failures = diagnosis.get("failures")
    if isinstance(failures, list) and failures:
        return failures
    return [diagnosis]


def _unexpected_files_aggregated(changed: set, failures: list, pre_dir: Path) -> list[str]:
    # 変更ファイルは全 failure の allowed 集合に属している必要がある（厳密には交集合）。
    # 同種 type のバッチでは和集合と同一の挙動。異種バッチではより厳格（fail-closed）。
    return sorted({error for failure in failures
                   for error in _unexpected_files(
                       changed, failure.get("affected_artifact", {}),
                       failure.get("repair", {}).get("scope", "ARTIFACT"), pre_dir)})


def _target_ids_of(failures: list) -> set:
    return {str(failure.get("affected_artifact", {}).get("id", "")) for failure in failures}


def _entries_by_id(path: Path, key: str) -> dict:
    if not path.is_file():
        return {}
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, list):
        return {}
    return {str(entry.get(key)): entry for entry in data if isinstance(entry, dict)}


def _changed_entries(pre: Path, post: Path, rel: str, key: str, target_id: str, scope: str) -> list[str]:
    before = _entries_by_id(pre / rel, key)
    after = _entries_by_id(post / rel, key)
    changed = [eid for eid in sorted(before.keys() | after.keys())
               if eid != target_id and before.get(eid) != after.get(eid)]
    return [f"{rel} entry {eid}: changed but not the {scope} repair target" for eid in changed]


def _rq_files(root: Path) -> dict:
    sparql = root / "sparql"
    if not sparql.is_dir():
        return {}
    return {path.relative_to(root).as_posix(): path for path in sparql.glob("*.rq")}


def _changed_rq_files(pre: Path, post: Path, target_file, scope: str, target_id: str) -> list[str]:
    before, after = _rq_files(pre), _rq_files(post)
    changed = {rel for rel in before.keys() | after.keys()
               if rel not in before or rel not in after
               or _digest(before[rel]) != _digest(after[rel])}
    changed.discard(target_file)
    return [f"{rel}: changed .rq but not the {scope} repair target ({target_id})" for rel in sorted(changed)]


def _entry_errors(pre: Path, post: Path, failure: dict) -> list[str]:
    artifact = failure.get("affected_artifact", {})
    scope = failure.get("repair", {}).get("scope", "ARTIFACT")
    spec = _ENTRY_SPECS.get(artifact.get("type"))
    target_id = str(artifact.get("id", ""))
    if spec is None or scope not in _ENTRY_SCOPES or not target_id:
        return []
    rel, key = spec
    errors = _changed_entries(pre, post, rel, key, target_id, scope)
    if artifact.get("type") == "SPARQL_QUERY":
        target = _entries_by_id(pre / "sparql" / "queries.json", "query_id").get(target_id, {})
        errors += _changed_rq_files(pre, post, target.get("file"), scope, target_id)
    return errors


def _run(pre: Path, post: Path, diagnosis_path: Path) -> int:
    diagnosis = json.loads(diagnosis_path.read_text(encoding="utf-8"))
    failures = _failures_of(diagnosis)
    errors = _unexpected_files_aggregated(_changed_files(pre, post), failures, pre)
    # DEPENDENCY_CHAIN 修復は下流の公理変化を正当含むため、全 failure が chain のときのみ公理検査を省略する。
    scopes = [failure.get("repair", {}).get("scope", "ARTIFACT") for failure in failures]
    if not all(scope == "DEPENDENCY_CHAIN" for scope in scopes):
        errors += _axiom_errors(pre, post, _target_ids_of(failures))
    errors += [error for failure in failures for error in _entry_errors(pre, post, failure)]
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
