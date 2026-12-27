import json
import re
import sys
from pathlib import Path

from rdflib.plugins.sparql import prepareQuery

from validation_report import make_entry, split_json_flag, write_results

_USAGE = "usage: uv run python scripts/rdf/check_sparql.py <run_dir> [--json <path>]"
_REQUIRED_KEYS = ("query_id", "cq_id", "file", "expected_result_type", "expected_columns")
_QUERY_ID_PATTERN = re.compile(r"^SQ-\d{3}$")


def _load_json(path: Path) -> object:
    return json.loads(path.read_text(encoding="utf-8"))


def _approved_cq_map(run_dir: Path) -> dict:
    cqs = _load_json(run_dir / "cqs" / "cqs.json")
    if not isinstance(cqs, list):
        raise ValueError("cqs/cqs.json must be a JSON array")
    return {cq["cq_id"]: cq for cq in cqs if isinstance(cq, dict) and "cq_id" in cq}


def _abox_cq_ids(cq_map: dict) -> set:
    # knowledge_scope 欠落は後方互換として TBox 扱い（既存成果物を壊さない）。
    return {cq_id for cq_id, cq in cq_map.items()
            if cq.get("knowledge_scope") == "ABox" or cq.get("requires_instance_data") is True}


def _excluded_cq_ids(run_dir: Path) -> set:
    # Orchestrator が記録した除外CQ（logs/excluded-cqs.txt）はカバレッジ要件から外す。
    path = run_dir / "logs" / "excluded-cqs.txt"
    if not path.is_file():
        return set()
    excluded = _load_json(path)
    if not isinstance(excluded, list):
        raise ValueError("logs/excluded-cqs.txt must be a JSON array")
    return {item["cq_id"] for item in excluded if isinstance(item, dict) and "cq_id" in item}


def _load_all(run_dir: Path) -> tuple:
    queries = _load_json(run_dir / "sparql" / "queries.json")
    cq_map = _approved_cq_map(run_dir)
    return queries, cq_map, set(cq_map) - _abox_cq_ids(cq_map) - _excluded_cq_ids(run_dir)


def _try_load(run_dir: Path):
    try:
        return _load_all(run_dir)
    except (OSError, ValueError) as exc:
        return f"cannot load artifacts: {exc}"


def _label_of(item: object, index: int) -> str:
    if isinstance(item, dict) and "query_id" in item:
        return str(item["query_id"])
    return f"queries[{index}]"


def _missing_key_errors(queries: list) -> list[str]:
    return [f"{_label_of(item, i)}: missing key '{key}'"
            for i, item in enumerate(queries)
            for key in _REQUIRED_KEYS if key not in item]


def _item_errors(queries: list) -> list[str]:
    errors = [f"queries[{i}]: must be an object"
              for i, item in enumerate(queries) if not isinstance(item, dict)]
    return errors or _missing_key_errors(queries)


def _query_id_errors(queries: list) -> list[str]:
    ids = [item["query_id"] for item in queries]
    bad = [f"{qid}: query_id must match SQ-NNN" for qid in ids if not _QUERY_ID_PATTERN.match(str(qid))]
    dupes = sorted({qid for qid in ids if ids.count(qid) > 1})
    return bad + [f"{qid}: duplicate query_id" for qid in dupes]


def _columns_errors(queries: list) -> list[str]:
    return [f"{item['query_id']}: expected_columns must be a list of strings"
            for item in queries
            if not (isinstance(item["expected_columns"], list)
                    and all(isinstance(col, str) for col in item["expected_columns"]))]


def _sparql_error(text: str) -> str:
    try:
        prepareQuery(text)
    except Exception as exc:
        return str(exc)
    return ""


def _file_error(run_dir: Path, value: object) -> str:
    if not isinstance(value, str) or not (run_dir / value).is_file():
        return "file not found under run_dir"
    return _sparql_error((run_dir / value).read_text(encoding="utf-8"))


def _file_errors(queries: list, run_dir: Path) -> list[str]:
    return [f"{item['query_id']}: {item['file']}: {error}"
            for item in queries
            for error in [_file_error(run_dir, item["file"])]
            if error]


def _coverage_errors(queries: list, required: set) -> list[str]:
    covered = {item["cq_id"] for item in queries}
    return [f"CQ {cq_id}: no query covers this CQ" for cq_id in sorted(required - covered)]


def _orphan_errors(queries: list, approved: set, abox: set) -> list[str]:
    unknown = [f"{item['query_id']}: cq_id '{item['cq_id']}' is not an approved CQ"
               for item in queries if item["cq_id"] not in approved]
    abox_hit = [f"{item['query_id']}: cq_id '{item['cq_id']}' requires instance data (ABox); "
                "TBox-only validation cannot answer it"
                for item in queries if item["cq_id"] in abox]
    return unknown + abox_hit


def _reference_errors(queries: list, approved: set, required: set, abox: set, run_dir: Path) -> list[str]:
    return (_query_id_errors(queries) + _columns_errors(queries) + _file_errors(queries, run_dir)
            + _coverage_errors(queries, required) + _orphan_errors(queries, approved, abox))


def _all_errors(queries: object, approved: set, required: set, abox: set, run_dir: Path) -> list[str]:
    if not isinstance(queries, list):
        return ["sparql/queries.json must be a JSON array"]
    errors = _item_errors(queries)
    return errors or _reference_errors(queries, approved, required, abox, run_dir)


def _run_checks(run_dir: Path) -> list[str]:
    loaded = _try_load(run_dir)
    if isinstance(loaded, str):
        return [loaded]
    queries, cq_map, required = loaded
    return _all_errors(queries, set(cq_map), required, _abox_cq_ids(cq_map), run_dir)


def _syntax_entries(queries: list, run_dir: Path) -> list[dict]:
    entries = []
    for seq, item in enumerate(queries, start=1):
        error = _file_error(run_dir, item.get("file"))
        entries.append(make_entry(seq, "SPARQL_SYNTAX", item.get("query_id"),
                                  "FAILED" if error else "PASSED",
                                  "SYNTAX_ERROR" if error else None,
                                  {"file": item.get("file"), "error": error} if error else {}))
    return entries


def _coverage_entries(queries: list, required: set, approved: set, abox: set) -> list[dict]:
    covered = {item["cq_id"] for item in queries}
    entries = [make_entry(seq, "CQ_COVERAGE", cq_id, "FAILED", "COVERAGE_GAP",
                          {"question": "未カバーの承認済みCQ"})
               for seq, cq_id in enumerate(sorted(required - covered), start=1)]
    entries += [make_entry(100 + seq, "CQ_COVERAGE", item["query_id"], "FAILED", "ORPHAN_CQ",
                           {"cq_id": item["cq_id"]})
                for seq, item in enumerate(queries) if item["cq_id"] not in approved]
    entries += [make_entry(200 + seq, "CQ_COVERAGE", item["query_id"], "FAILED", "ABOX_CQ_QUERIED",
                           {"cq_id": item["cq_id"]})
                for seq, item in enumerate(queries) if item["cq_id"] in abox]
    if not entries:
        entries = [make_entry(1, "CQ_COVERAGE", None, "PASSED",
                              details={"covered": len(covered & required)})]
    return entries


def _json_entries(queries: list, approved: set, required: set, abox: set, run_dir: Path) -> list[dict]:
    return _syntax_entries(queries, run_dir) + _coverage_entries(queries, required, approved, abox)


def _load_failed_entries(message: str) -> list[dict]:
    return [make_entry(1, "SPARQL_SYNTAX", None, "FAILED", "SYNTAX_ERROR", {"error": message})]


def _loaded_entries(loaded, run_dir: Path) -> list[dict]:
    if isinstance(loaded, str):
        return _load_failed_entries(loaded)
    queries, cq_map, required = loaded
    return _json_entries(queries, set(cq_map), required, _abox_cq_ids(cq_map), run_dir)


def _write_json_results(json_path: str, run_dir: Path) -> None:
    try:
        entries = _loaded_entries(_try_load(run_dir), run_dir)
    except (AttributeError, KeyError, TypeError, ValueError) as exc:
        entries = _load_failed_entries(str(exc))
    write_results(json_path, entries)


def main(argv: list[str]) -> int:
    try:
        argv, json_path = split_json_flag(argv[1:])
    except ValueError as exc:
        print(f"{exc}\n{_USAGE}", file=sys.stderr)
        return 2
    if len(argv) != 1:
        print(_USAGE, file=sys.stderr)
        return 2
    run_dir = Path(argv[0])
    errors = _run_checks(run_dir)
    if json_path:
        _write_json_results(json_path, run_dir)
    for error in errors:
        print(error, file=sys.stderr)
    print("FAILED" if errors else "OK")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
