import json
import sys
from pathlib import Path

from pyshacl import validate
from rdflib import Graph, Namespace, RDF

from validation_report import make_entry, write_results

SH = Namespace("http://www.w3.org/ns/shacl#")
_REPO_ROOT = Path(__file__).resolve().parents[2]
_SHAPES = _REPO_ROOT / "ontology" / "shapes.ttl"
_USAGE = "usage: uv run python scripts/rdf/validate_shacl.py <run_dir> <iteration>"


def _load_graph(path: Path):
    try:
        graph = Graph()
        graph.parse(source=path, format="turtle")
        return graph, ""
    except Exception as exc:
        return None, f"cannot load {path}: {exc}"


def _pick(graph: Graph, node, predicate) -> str:
    value = graph.value(node, predicate)
    return str(value) if value is not None else ""


def _violation(graph: Graph, node) -> dict:
    constraint = _pick(graph, node, SH.sourceConstraint) or _pick(graph, node, SH.sourceShape)
    message = _pick(graph, node, SH.resultMessage) or f"{constraint} violated"
    return {"focus_node": _pick(graph, node, SH.focusNode),
            "result_path": _pick(graph, node, SH.resultPath),
            "constraint": constraint, "message": message}


def _violations(results: Graph) -> list[dict]:
    return [_violation(results, node) for node in results.subjects(RDF.type, SH.ValidationResult)]


def _run_shacl(data: Graph):
    try:
        conforms, results, _ = validate(data_graph=data, shacl_graph=str(_SHAPES))
    except Exception as exc:
        return False, [{"message": f"shacl validation error: {exc}"}]
    return conforms, _violations(results)


def _check(run_dir: Path) -> tuple[bool, list[dict]]:
    data, error = _load_graph(run_dir / "ontology" / "ontology.ttl")
    if error:
        return False, [{"message": error}]
    return _run_shacl(data)


def _entries(passed: bool, violations: list) -> list[dict]:
    if passed:
        return [make_entry(1, "SHACL", None, "PASSED", details={"conforms": True,
                                                                 "violations": 0})]
    entries = [make_entry(seq, "SHACL", violation.get("focus_node") or None, "FAILED",
                          failure_type="SHACL_VIOLATION", details=violation)
               for seq, violation in enumerate(violations, start=1)]
    return entries or [make_entry(1, "SHACL", None, "FAILED",
                                  failure_type="SHACL_VIOLATION",
                                  details={"violations": 1})]


def _write_results(run_dir: Path, iteration: int, passed: bool, violations: list) -> None:
    path = run_dir / "validation" / f"iteration-{iteration:02d}" / "shacl.json"
    write_results(path, _entries(passed, violations))


def _summarize(violations: list) -> list[str]:
    return [violation.get("message", str(violation)) for violation in violations]


def _report(passed: bool, lines: list[str]) -> int:
    for line in lines:
        print(line, file=sys.stderr)
    print("OK" if passed else "FAILED")
    return 0 if passed else 1


def _run(run_dir: Path, iteration: int) -> int:
    passed, violations = _check(run_dir)
    _write_results(run_dir, iteration, passed, violations)
    return _report(passed, _summarize(violations))


def main(argv: list[str]) -> int:
    if len(argv) != 3 or not argv[2].isdigit():
        print(_USAGE, file=sys.stderr)
        return 2
    return _run(Path(argv[1]), int(argv[2]))


if __name__ == "__main__":
    sys.exit(main(sys.argv))
