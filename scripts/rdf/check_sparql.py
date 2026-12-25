import json
import re
import sys
from pathlib import Path

from rdflib.plugins.sparql import prepareQuery

_USAGE = "usage: uv run python scripts/rdf/check_sparql.py <run_dir>"
_REQUIRED_KEYS = ("query_id", "cq_id", "file", "expected_result_type", "expected_columns")
_QUERY_ID_PATTERN = re.compile(r"^SQ-\d{3}$")


def _load_json(path: Path) -> object:
    return json.loads(path.read_text(encoding="utf-8"))


def _approved_cq_ids(run_dir: Path) -> set:
    return {cq["cq_id"] for cq in _load_json(run_dir / "cqs" / "cqs.json")
            if isinstance(cq, dict) and "cq_id" in cq}


def _load_all(run_dir: Path) -> tuple:
    queries = _load_json(run_dir / "sparql" / "queries.json")
    return queries, _approved_cq_ids(run_dir)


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


def _coverage_errors(queries: list, approved: set) -> list[str]:
    covered = {item["cq_id"] for item in queries}
    return [f"CQ {cq_id}: no query covers this CQ" for cq_id in sorted(approved - covered)]


def _orphan_errors(queries: list, approved: set) -> list[str]:
    return [f"{item['query_id']}: cq_id '{item['cq_id']}' is not an approved CQ"
            for item in queries if item["cq_id"] not in approved]


def _reference_errors(queries: list, approved: set, run_dir: Path) -> list[str]:
    return (_query_id_errors(queries) + _columns_errors(queries) + _file_errors(queries, run_dir)
            + _coverage_errors(queries, approved) + _orphan_errors(queries, approved))


def _all_errors(queries: object, approved: set, run_dir: Path) -> list[str]:
    if not isinstance(queries, list):
        return ["sparql/queries.json must be a JSON array"]
    errors = _item_errors(queries)
    return errors or _reference_errors(queries, approved, run_dir)


def _run_checks(run_dir: Path) -> list[str]:
    loaded = _try_load(run_dir)
    if isinstance(loaded, str):
        return [loaded]
    return _all_errors(*loaded, run_dir)


def _report(errors: list[str]) -> int:
    for error in errors:
        print(error, file=sys.stderr)
    print("FAILED" if errors else "OK")
    return 1 if errors else 0


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print(_USAGE, file=sys.stderr)
        return 2
    return _report(_run_checks(Path(argv[1])))


if __name__ == "__main__":
    sys.exit(main(sys.argv))