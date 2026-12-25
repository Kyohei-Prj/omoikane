import sys
from pathlib import Path

from rdflib import Graph

_USAGE = "usage: uv run python scripts/rdf/parse_turtle.py <ttl_path>"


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
    if len(argv) != 2:
        print(_USAGE, file=sys.stderr)
        return 2
    return _report(*_parse(Path(argv[1])))


if __name__ == "__main__":
    sys.exit(main(sys.argv))