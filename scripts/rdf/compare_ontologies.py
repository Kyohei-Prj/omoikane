"""Compare two OWL Turtle files structurally: class and property set diffs."""

import json
import sys

from rdflib import Graph, OWL, RDF


def _named(graph: Graph, type_uri) -> set[str]:
    return {str(term) for term in graph.subjects(RDF.type, type_uri)}


def _sets(graph: Graph) -> dict[str, set[str]]:
    return {"classes": _named(graph, OWL.Class), "properties": _named(graph, OWL.ObjectProperty) | _named(graph, OWL.DatatypeProperty) | _named(graph, OWL.AnnotationProperty)}


def _diff(before: set[str], after: set[str]) -> dict[str, list[str]]:
    return {"added": sorted(after - before), "removed": sorted(before - after)}


def compare(before_path: str, after_path: str) -> dict[str, object]:
    before_graph = Graph()
    before_graph.parse(before_path, format="turtle")
    after_graph = Graph()
    after_graph.parse(after_path, format="turtle")
    before_sets = _sets(before_graph)
    after_sets = _sets(after_graph)
    return {
        "classes": _diff(before_sets["classes"], after_sets["classes"]),
        "properties": _diff(before_sets["properties"], after_sets["properties"]),
        "axiom_count": {"before": len(before_graph), "after": len(after_graph)},
    }


def main() -> int:
    if len(sys.argv) != 3:
        print("usage: compare_ontologies.py <before.ttl> <after.ttl>", file=sys.stderr)
        return 2
    print(json.dumps(compare(sys.argv[1], sys.argv[2]), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())