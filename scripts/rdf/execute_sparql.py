import json
import sys
from pathlib import Path

from rdflib import Graph

_USAGE = "usage: uv run python scripts/rdf/execute_sparql.py <run_dir>"


def _load_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def _queries(run_dir: Path) -> list:
    queries = _load_json(run_dir / "sparql" / "queries.json")
    if not isinstance(queries, list):
        raise ValueError("sparql/queries.json must be a JSON array")
    return queries


def _result_columns(result) -> list[str]:
    # rdflib の SPARQLResult では ASK 結果が .askAnswer（bool）で .vars は None、
    # SELECT 結果が .vars に結果変数を持つ。ASK 項目は expected_columns [] で合格。
    return [] if isinstance(result.askAnswer, bool) else [str(var) for var in result.vars]


# 列の一致は集合比較（順序・重複を問わない）。queries.json は Orchestrator が機械生成し、
# SELECT の列順との結合を避けて生成時の順序ゆれを失敗にさせないため。
def _column_error(label: str, item: dict, result) -> str:
    expected, actual = set(item.get("expected_columns", [])), set(_result_columns(result))
    return "" if expected == actual else f"{label}: result columns {sorted(actual)} != expected {sorted(expected)}"


def _item_text(item: dict, run_dir: Path) -> str:
    return (run_dir / item["file"]).read_text(encoding="utf-8")


def _check_item(graph: Graph, item: dict, run_dir: Path) -> str:
    label = item.get("query_id", "?") if isinstance(item, dict) else "?"
    try:
        return _column_error(label, item, graph.query(_item_text(item, run_dir)))
    except Exception as exc:
        return f"{label}: {exc}"


def _errors(run_dir: Path) -> list[str]:
    graph = Graph()
    graph.parse(source=run_dir / "ontology" / "ontology.ttl", format="turtle")
    return [error for error in (_check_item(graph, item, run_dir) for item in _queries(run_dir))
            if error]


def _report(errors: list[str]) -> int:
    for error in errors:
        print(error, file=sys.stderr)
    print("FAILED" if errors else "OK")
    return 1 if errors else 0


def _run(run_dir: Path) -> int:
    try:
        return _report(_errors(run_dir))
    except Exception as exc:
        return _report([f"cannot load artifacts: {exc}"])


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print(_USAGE, file=sys.stderr)
        return 2
    return _run(Path(argv[1]))


if __name__ == "__main__":
    sys.exit(main(sys.argv))