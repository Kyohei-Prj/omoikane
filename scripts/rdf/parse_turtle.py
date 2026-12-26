import sys
from pathlib import Path

from rdflib import Graph

from validation_report import make_entry, split_json_flag, write_results

_USAGE = "usage: uv run python scripts/rdf/parse_turtle.py <ttl_path> [--json <path>]"


def _parse_graph(path: Path) -> Graph:
    graph = Graph()
    graph.parse(source=path, format="turtle")
    return graph


def _parse(path: Path) -> tuple[int, str]:
    try:
        return len(_parse_graph(path)), ""
    except Exception as exc:
        return 0, f"{path}: {exc}"


def _report(count: int, error: str) -> int:
    if error:
        print(error, file=sys.stderr)
    print("FAILED" if error else f"OK triples={count}")
    return 1 if error else 0


def main(argv: list[str]) -> int:
    try:
        argv, json_path = split_json_flag(argv[1:])
    except ValueError as exc:
        print(f"{exc}\n{_USAGE}", file=sys.stderr)
        return 2
    if len(argv) != 1:
        print(_USAGE, file=sys.stderr)
        return 2
    path = Path(argv[0])
    count, error = _parse(path)
    if json_path:
        write_results(json_path, [make_entry(1, "TURTLE_PARSE", str(path),
                                             "FAILED" if error else "PASSED",
                                             "TURTLE_PARSE_ERROR" if error else None,
                                             {"triples": count} if not error else {"error": error})])
    return _report(count, error)


if __name__ == "__main__":
    sys.exit(main(sys.argv))