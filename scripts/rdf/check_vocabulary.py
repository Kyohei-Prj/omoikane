import sys
from pathlib import Path

from rdflib import Graph, OWL, RDF, RDFS, URIRef
from rdflib.namespace import XSD

from validation_report import make_entry, split_json_flag, write_results

_USAGE = "usage: uv run python scripts/rdf/check_vocabulary.py <run_dir> [--json <path>]"
_TTL_PARTS = ("ontology", "ontology.ttl")
_CLASS_TYPES = (OWL.Class,)
_PROPERTY_TYPES = (OWL.ObjectProperty, OWL.DatatypeProperty, OWL.AnnotationProperty)
_CLASS_USES = (RDFS.subClassOf, RDFS.domain, RDFS.range, OWL.someValuesFrom,
               OWL.allValuesFrom, OWL.hasValue, OWL.onClass,
               OWL.disjointWith, OWL.equivalentClass)
_CLASS_SUBJECT_USES = (OWL.disjointWith, OWL.equivalentClass)
_CLASS_LIST_USES = (OWL.unionOf, OWL.intersectionOf)
_PROPERTY_USES = (OWL.onProperty, OWL.inverseOf, OWL.equivalentProperty, OWL.propertyDisjointWith)
_PROPERTY_SUBJECT_USES = (RDFS.domain, RDFS.range, RDFS.subPropertyOf,
                          OWL.equivalentProperty, OWL.propertyDisjointWith)
# W3C 標準語彙は宣言対象外（オントロジー自身の語彙のみ検査する）。
_STANDARD_NAMESPACES = tuple(str(ns) for ns in (OWL, RDF, RDFS, XSD))


def _parse_ttl(run_dir: Path) -> Graph:
    graph = Graph()
    graph.parse(run_dir.joinpath(*_TTL_PARTS), format="turtle")
    return graph


def _objects_of(graph: Graph, predicates) -> set:
    return {obj for predicate in predicates for obj in graph.objects(None, predicate)}


def _subjects_of(graph: Graph, predicates) -> set:
    return {subj for predicate in predicates for subj in graph.subjects(predicate, None)}


def _list_members(graph: Graph, node) -> set:
    members = set()
    while node is not None and node != RDF.nil:
        members.add(graph.value(node, RDF.first))
        node = graph.value(node, RDF.rest)
    return members


def _list_members_of(graph: Graph, predicate) -> set:
    members = set()
    for node in graph.objects(None, predicate):
        members |= _list_members(graph, node)
    return members


def _own_terms(terms: set) -> set:
    return {term for term in terms
            if isinstance(term, URIRef) and not str(term).startswith(_STANDARD_NAMESPACES)}


def _declared(graph: Graph, types) -> set:
    return {subj for ptype in types for subj in graph.subjects(RDF.type, ptype)
            if isinstance(subj, URIRef)}


def _used_classes(graph: Graph) -> set:
    uses = _objects_of(graph, _CLASS_USES) | _subjects_of(graph, _CLASS_SUBJECT_USES)
    for predicate in _CLASS_LIST_USES:
        uses |= _list_members_of(graph, predicate)
    return _own_terms(uses)


def _used_properties(graph: Graph) -> set:
    uses = _objects_of(graph, _PROPERTY_USES) | _subjects_of(graph, _PROPERTY_SUBJECT_USES)
    return _own_terms(uses)


def _undeclared_errors(used: set, declared: set, message: str) -> list[str]:
    return [message.format(iri=iri) for iri in sorted(used - declared)]


def _vocabulary_errors(graph: Graph) -> list[str]:
    errors = _undeclared_errors(_used_classes(graph), _declared(graph, _CLASS_TYPES),
                                "class {iri} used but not declared as owl:Class")
    return errors + _undeclared_errors(_used_properties(graph), _declared(graph, _PROPERTY_TYPES),
                                       "property {iri} used but not declared as an OWL property type")


def _run_checks(run_dir: str) -> list[str]:
    try:
        return _vocabulary_errors(_parse_ttl(Path(run_dir)))
    except Exception as exc:
        return [f"cannot parse ontology TTL: {exc}"]


def _entry(errors: list[str]) -> dict:
    return make_entry(1, "VOCABULARY", None, "FAILED" if errors else "PASSED",
                      "UNDECLARED_TERM" if errors else None,
                      {"errors": errors} if errors else {})


def _report(errors: list[str]) -> int:
    for error in errors:
        print(error, file=sys.stderr)
    print("FAILED" if errors else "OK")
    return 1 if errors else 0


def main(argv: list[str]) -> int:
    try:
        argv, json_path = split_json_flag(argv[1:])
    except ValueError as exc:
        print(f"{exc}\n{_USAGE}", file=sys.stderr)
        return 2
    if len(argv) != 1:
        print(_USAGE, file=sys.stderr)
        return 2
    errors = _run_checks(argv[0])
    if json_path:
        write_results(json_path, [_entry(errors)])
    return _report(errors)


if __name__ == "__main__":
    sys.exit(main(sys.argv))