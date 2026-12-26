import json
import sys
from pathlib import Path

from rdflib import Graph, RDF, URIRef

from validation_report import make_entry, write_results

_USAGE = "usage: uv run python scripts/rdf/execute_sparql.py <run_dir> [iteration]"


def _load_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def _queries(run_dir: Path) -> list:
    queries = _load_json(run_dir / "sparql" / "queries.json")
    if not isinstance(queries, list):
        raise ValueError("sparql/queries.json must be a JSON array")
    return queries


def _result_kind(result) -> str:
    # rdflib の SPARQLResult では ASK 結果が .askAnswer（bool）、SELECT は .vars を持つ。
    return "boolean" if isinstance(result.askAnswer, bool) else "bindings"


def _result_columns(result) -> list[str]:
    return [] if _result_kind(result) == "boolean" else [str(var) for var in result.vars]


def _result_rows(result) -> list:
    return [] if _result_kind(result) == "boolean" else list(result.bindings)


def _class_uri(graph: Graph, curtie: str):
    if curtie.startswith("http://") or curtie.startswith("https://"):
        return URIRef(curtie)
    prefix, _, local = curtie.partition(":")
    for name, base in graph.namespaces():
        if name == prefix:
            return URIRef(str(base) + local)
    raise ValueError(f"unknown prefix in assertion class: {curtie}")


def _rows_violate_class(graph: Graph, rows: list, curtie: str) -> bool:
    # rdflib 7 では Graph.contains と row.objects() は存在しない（FrozenBindings は辞書）。
    target = _class_uri(graph, curtie)
    return any((term, RDF.type, target) not in graph
               for row in rows for term in row.values())


def _assertion_error(graph: Graph, assertion: dict, result, rows: list) -> str:
    kind = assertion.get("type")
    if kind == "no_results":
        return "" if not rows else f"expected no results, got {len(rows)}"
    if kind == "min_results":
        count = int(assertion.get("count", 0))
        return "" if len(rows) >= count else f"expected >= {count} results, got {len(rows)}"
    if kind == "expected_boolean":
        actual = result.askAnswer
        return "" if actual is bool(assertion.get("value")) else f"expected boolean {assertion.get('value')}, got {actual}"
    if kind == "every_result_is_instance_of":
        try:
            return "" if not _rows_violate_class(graph, rows, assertion["class"]) else \
                f"not every result is an instance of {assertion['class']}"
        except (KeyError, ValueError) as exc:
            return f"bad assertion {assertion}: {exc}"
    return f"unknown result_assertion type: {kind}"


def _kind_error(item: dict, result) -> str:
    expected, actual = item.get("expected_result_type"), _result_kind(result)
    return "" if expected in (None, actual) else \
        f"result type {actual} != expected {expected}"


# 列の一致は集合比較（順序・重複を問わない）。queries.json は Orchestrator が機械生成し、
# SELECT の列順との結合を避けて生成時の順序ゆれを失敗にさせないため。
def _column_error(item: dict, result) -> str:
    expected, actual = set(item.get("expected_columns", [])), set(_result_columns(result))
    return "" if expected == actual else f"result columns {sorted(actual)} != expected {sorted(expected)}"


def _item_text(item: dict, run_dir: Path) -> str:
    return (run_dir / item["file"]).read_text(encoding="utf-8")


def _failure_type(message: str) -> str:
    if message.startswith("unknown") or "parser error" in message or "Expecting" in message:
        return "SYNTAX_ERROR"
    if "result type" in message:
        return "RESULT_TYPE_MISMATCH"
    if "result columns" in message:
        return "COLUMN_MISMATCH"
    return "ASSERTION_FAILED"


def _check_item(graph: Graph, item: dict, run_dir: Path) -> tuple:
    label = item.get("query_id", "?") if isinstance(item, dict) else "?"
    try:
        result = graph.query(_item_text(item, run_dir))
    except Exception as exc:
        return label, "FAILED", "SYNTAX_ERROR", f"{label}: {exc}"
    rows = _result_rows(result)
    checks = [_kind_error(item, result), _column_error(item, result)]
    checks += [_assertion_error(graph, assertion, result, rows)
               for assertion in item.get("result_assertions", [])]
    messages = [message for message in checks if message]
    if not messages:
        return label, "PASSED", None, ""
    message = "; ".join(messages)
    return label, "FAILED", _failure_type(message), f"{label}: {message}"


def _entries_and_errors(graph: Graph, run_dir: Path) -> tuple:
    checked = [_check_item(graph, item, run_dir) for item in _queries(run_dir)]
    entries = [make_entry(seq, "SPARQL_EXECUTION", label, status, failure_type,
                          {"message": message} if message else {})
               for seq, (label, status, failure_type, message) in enumerate(checked, start=1)]
    errors = [message for (_, _, _, message) in checked if message]
    return entries, errors


def _write_iteration(run_dir: Path, iteration: str, entries: list) -> None:
    if iteration is None:
        return
    path = run_dir / "validation" / f"iteration-{int(iteration):02d}" / "sparql.json"
    write_results(path, entries)


def _report(errors: list[str]) -> int:
    for error in errors:
        print(error, file=sys.stderr)
    print("FAILED" if errors else "OK")
    return 1 if errors else 0


def _run(run_dir: Path, iteration) -> int:
    try:
        graph = Graph()
        graph.parse(source=run_dir / "ontology" / "ontology.ttl", format="turtle")
        entries, errors = _entries_and_errors(graph, run_dir)
    except Exception as exc:
        return _report([f"cannot load artifacts: {exc}"])
    _write_iteration(run_dir, iteration, entries)
    return _report(errors)


def main(argv: list[str]) -> int:
    if len(argv) not in (2, 3):
        print(_USAGE, file=sys.stderr)
        return 2
    iteration = argv[2] if len(argv) == 3 else None
    return _run(Path(argv[1]), iteration)


if __name__ == "__main__":
    sys.exit(main(sys.argv))
