import json
import re
import sys
from pathlib import Path

from rdflib import Graph, Literal, OWL, RDF, RDFS, URIRef

from validate_artifact import collect_errors

sys.path.insert(0, str(Path(__file__).resolve().parent / "rdf"))
from validation_report import make_entry, split_json_flag, write_results

_USAGE = "usage: uv run python scripts/check_provenance.py <run_dir> [--json <path>]"
_SCHEMA_PATH = Path(__file__).resolve().parent.parent / "schemas" / "axiom.schema.json"
_AXIOM_ID_PATTERN = re.compile(r'ex:axiomId "([^"]+)"')
_PLAIN_LITERAL_PATTERN = re.compile(r'^"((?:[^"\\]|\\.)*)"$')
_TYPED_LITERAL_PATTERN = re.compile(r'^(?:"((?:[^"\\]|\\.)*)"|([^"^]+))\^\^(\S+)$')
_CARDINALITY_FACETS = {
    "ObjectExactCardinality": (OWL.cardinality, (OWL.qualifiedCardinality,)),
    "ObjectMinCardinality": (OWL.minCardinality, (OWL.minQualifiedCardinality,)),
    "ObjectMaxCardinality": (OWL.maxCardinality, (OWL.maxQualifiedCardinality,)),
}
_FILLER_FACETS = {
    "ObjectSomeValuesFrom": OWL.someValuesFrom,
    "ObjectAllValuesFrom": OWL.allValuesFrom,
}


def _artifact_paths(run_dir: str) -> dict:
    root = Path(run_dir)
    names = {"assertions": ("ontology", "assertions.json"), "ttl": ("ontology", "ontology.ttl"),
             "rules": ("rules", "rules.json"), "cqs": ("cqs", "cqs.json"),
             "glossary": ("terminology", "glossary.json"), "source_normalized": ("source-normalized.txt",),
             "source": ("source.txt",)}
    return {key: root.joinpath(*parts) for key, parts in names.items()}


def _load_json(path: Path) -> object:
    return json.loads(path.read_text(encoding="utf-8"))


def _ids_of(artifacts: object, key: str) -> set:
    return {item[key] for item in artifacts if isinstance(item, dict) and key in item}


def _derivable_ids(rules: object, cqs: object, glossary: object) -> set:
    return _ids_of(rules, "rule_id") | _ids_of(cqs, "cq_id") | _ids_of(glossary, "term")


def _rule_evidence_ids(rules: object) -> set:
    return {ev for rule in rules if isinstance(rule, dict)
            for ev in rule.get("evidence_ids", [])}


def _normalize_whitespace(text: object) -> str:
    return " ".join(str(text).split())


def _evidence_statements(rules: object) -> dict:
    return {ev_id: {_normalize_whitespace(rule.get("statement", "")) for rule in rules
                     if isinstance(rule, dict) and ev_id in rule.get("evidence_ids", [])}
            for ev_id in _rule_evidence_ids(rules)}


def _source_text(paths: dict) -> str:
    for key in ("source_normalized", "source"):
        if paths[key].is_file():
            return _normalize_whitespace(paths[key].read_text(encoding="utf-8"))
    return ""


def _load_all(paths: dict) -> tuple:
    schema = _load_json(_SCHEMA_PATH)
    assertions = _load_json(paths["assertions"])
    ttl = paths["ttl"].read_text(encoding="utf-8")
    arts = [_load_json(paths[key]) for key in ("rules", "cqs", "glossary")]
    return (schema, assertions, ttl, _derivable_ids(*arts), _rule_evidence_ids(arts[0]),
            _evidence_statements(arts[0]), _source_text(paths))


def _schema_errors(assertions: list, schema: dict) -> list[str]:
    return [f"assertions[{i}]{msg}" for i, axiom in enumerate(assertions)
            for msg in collect_errors(axiom, schema)]


def _empty_evidence_errors(assertions: list) -> list[str]:
    return [f"{axiom['axiom_id']}: evidence is empty (D7 requires >=1)"
            for axiom in assertions if not axiom.get("evidence")]


def _unresolved_derived_errors(assertions: list, derivable: set) -> list[str]:
    return [f"{axiom['axiom_id']}: derived_from '{ref}' not in rules/cqs/glossary"
            for axiom in assertions for ref in axiom.get("derived_from", [])
            if ref not in derivable]


def _annotation_mismatch_errors(ledger: set, annotated: set) -> list[str]:
    missing = [f"axiom {aid} has no TTL annotation" for aid in sorted(ledger - annotated)]
    orphan = [f'TTL annotation "{aid}" not in ledger' for aid in sorted(annotated - ledger)]
    return missing + orphan


def _business_evidence_errors(assertions: list, rule_evidence: set) -> list[str]:
    return [f"{axiom['axiom_id']}: BUSINESS_EVIDENCE '{e['evidence_id']}' not in rules' evidence_ids"
            for axiom in assertions for e in axiom.get("evidence", [])
            if e.get("kind") == "BUSINESS_EVIDENCE" and e.get("evidence_id") not in rule_evidence]


def _citation_matches(evidence: dict, statements: dict, source_text: str) -> bool:
    citation = _normalize_whitespace(evidence.get("citation", ""))
    backed = citation in statements.get(evidence.get("evidence_id"), set())
    return backed or (bool(citation) and citation in source_text)


def _citation_fidelity_errors(assertions: list, statements: dict, source_text: str) -> list[str]:
    return [f"{axiom['axiom_id']}: BUSINESS_EVIDENCE '{e.get('evidence_id')}' citation matches neither source text nor backing rule statement"
            for axiom in assertions for e in axiom.get("evidence", [])
            if e.get("kind") == "BUSINESS_EVIDENCE" and not _citation_matches(e, statements, source_text)]


def _correspondence_errors(assertions: list, ttl: str) -> list[str]:
    if "owl:Axiom" not in ttl:
        return ["TTL contains no owl:Axiom annotations"]
    ledger = {axiom["axiom_id"] for axiom in assertions}
    return _annotation_mismatch_errors(ledger, set(_AXIOM_ID_PATTERN.findall(ttl)))


def _parse_ttl(ttl: str) -> Graph:
    graph = Graph()
    graph.parse(data=ttl, format="turtle")
    return graph


def _axiom_id_predicate(graph: Graph):
    # ex:axiomId の ex: namespace は run ごとに異なるため local name で探す。
    return next((predicate for predicate in graph.predicates()
                 if str(predicate).endswith("axiomId")), None)


def _resolve_curtie(graph: Graph, curtie: str):
    prefix, _, local = curtie.partition(":")
    for name, base in graph.namespaces():
        if name == prefix:
            return URIRef(str(base) + local)
    return None


def _annotation_for(graph: Graph, id_predicate, axiom_id: str):
    for node in graph.subjects(RDF.type, OWL.Axiom):
        # rdflib 7 では Literal == str が False のため文字列で比較する。
        if str(graph.value(node, id_predicate)) == axiom_id:
            return (graph.value(node, OWL.annotatedSource),
                    graph.value(node, OWL.annotatedProperty),
                    graph.value(node, OWL.annotatedTarget))
    return None


def _semantic_mismatch_errors(graph: Graph, assertions: list) -> list[str]:
    id_predicate = _axiom_id_predicate(graph)
    errors = []
    for axiom in assertions:
        errors += _axiom_semantic_error(graph, id_predicate, axiom)
    return errors


def _resolve_ref(graph: Graph, curtie: object):
    return _resolve_curtie(graph, curtie) if isinstance(curtie, str) else None


def _node_value(graph: Graph, target, predicate):
    return graph.value(target, predicate) if target is not None else None


def _literal_text(graph: Graph, target, predicate):
    value = _node_value(graph, target, predicate)
    return None if value is None else str(value)


def _qualified_cardinality_ok(graph: Graph, target, expr: dict, predicate, wanted: str) -> bool:
    return (_literal_text(graph, target, predicate) == wanted
            and _node_value(graph, target, OWL.onClass) == _resolve_ref(graph, expr.get("filler")))


def _cardinality_matches(graph: Graph, target, expr: dict, predicates: tuple) -> bool:
    plain, qualified = predicates
    wanted = str(expr.get("cardinality"))
    plain_ok = _literal_text(graph, target, plain) == wanted
    return plain_ok or any(_qualified_cardinality_ok(graph, target, expr, pred, wanted) for pred in qualified)


def _on_property_ok(graph: Graph, target, expr: dict) -> bool:
    return _node_value(graph, target, OWL.onProperty) == _resolve_ref(graph, expr.get("property"))


def _cardinality_restriction_ok(graph: Graph, target, expr: dict) -> bool:
    facets = _CARDINALITY_FACETS[expr["type"]]
    return _on_property_ok(graph, target, expr) and _cardinality_matches(graph, target, expr, facets)


def _filler_restriction_ok(graph: Graph, target, expr: dict) -> bool:
    filler = _resolve_ref(graph, expr.get("filler"))
    filler_ok = _node_value(graph, target, _FILLER_FACETS[expr["type"]]) == filler
    return _on_property_ok(graph, target, expr) and filler_ok


def _restriction_ok(graph: Graph, target, expr: dict):
    if expr.get("type") in _CARDINALITY_FACETS:
        return _cardinality_restriction_ok(graph, target, expr)
    if expr.get("type") in _FILLER_FACETS:
        return _filler_restriction_ok(graph, target, expr)
    return None


def _named_super_ok(graph: Graph, annotation: tuple, expr: dict) -> bool:
    named = expr.get("filler") or expr.get("iri")
    return annotation[1] == RDFS.subClassOf and annotation[2] == _resolve_ref(graph, named)


def _list_items(graph: Graph, node, limit: int) -> list:
    if node is None or node == RDF.nil or limit <= 0:
        return []
    return [graph.value(node, RDF.first)] + _list_items(graph, graph.value(node, RDF.rest), limit - 1)


def _chain_ok(graph: Graph, annotation: tuple, expr: dict) -> bool:
    expected = [_resolve_ref(graph, item) for item in expr.get("chain_properties", [])]
    return (_list_items(graph, annotation[0], len(expected) + 1) == expected and annotation[1] == RDFS.subPropertyOf
            and annotation[2] == _resolve_ref(graph, expr.get("sub_property")))


def _super_class_ok(graph: Graph, annotation: tuple, super_class: dict):
    if super_class.get("type") == "NamedClass":
        return _named_super_ok(graph, annotation, super_class)
    return _restriction_ok(graph, annotation[2], super_class)


def _expression_ok(graph: Graph, annotation: tuple, axiom: dict):
    expr = axiom.get("expression") if isinstance(axiom.get("expression"), dict) else {}
    super_class = expr.get("super_class")
    if isinstance(super_class, dict):
        return _super_class_ok(graph, annotation, super_class)
    return _chain_ok(graph, annotation, expr) if "chain_properties" in expr else None


def _literal_datatype(graph: Graph, token: str):
    return _resolve_curtie(graph, token) or URIRef(token.strip("<>"))


def _typed_literal(graph: Graph, value: str):
    match = _TYPED_LITERAL_PATTERN.match(value)
    if not match:
        return None
    lexical = json.loads(f'"{match.group(1)}"') if match.group(1) is not None else match.group(2)
    return Literal(lexical, datatype=_literal_datatype(graph, match.group(3)))


def _resolve_object(graph: Graph, value: object):
    if not isinstance(value, str):
        return None
    typed = _typed_literal(graph, value)
    plain = _PLAIN_LITERAL_PATTERN.match(value)
    if typed is not None:
        return typed
    return Literal(json.loads(f'"{plain.group(1)}"')) if plain else _resolve_curtie(graph, value)


def _triple_semantic_error(graph: Graph, annotation: tuple, axiom: dict) -> list[str]:
    if not {"subject", "predicate", "object"} <= axiom.keys():
        return []
    expected = (_resolve_curtie(graph, axiom["subject"]), _resolve_curtie(graph, axiom["predicate"]),
                _resolve_object(graph, axiom["object"]))
    return [] if annotation == expected else \
        [f"{axiom['axiom_id']}: TTL annotation does not match the assertion axiom"]


def _expression_errors(graph: Graph, annotation: tuple, axiom: dict) -> list[str]:
    if _expression_ok(graph, annotation, axiom) is not False:
        return []
    return [f"{axiom['axiom_id']}: TTL annotation does not match the expression axiom"]


def _matching_annotation(graph: Graph, id_predicate, axiom_id: str):
    return _annotation_for(graph, id_predicate, axiom_id) if id_predicate else None


def _axiom_semantic_error(graph: Graph, id_predicate, axiom: dict) -> list[str]:
    annotation = _matching_annotation(graph, id_predicate, axiom["axiom_id"])
    if annotation is None:
        return []
    return _expression_errors(graph, annotation, axiom) if "expression" in axiom else _triple_semantic_error(graph, annotation, axiom)


def _semantic_errors(ttl: str, assertions: list) -> list[str]:
    try:
        graph = _parse_ttl(ttl)
    except Exception as exc:
        return [f"cannot parse TTL for semantic provenance check: {exc}"]
    return _semantic_mismatch_errors(graph, assertions)


def _later_errors(assertions: list, ttl: str, derivable: set, rule_evidence: set,
                  statements: dict, source_text: str) -> list[str]:
    errors = _empty_evidence_errors(assertions) + _unresolved_derived_errors(assertions, derivable)
    errors += _business_evidence_errors(assertions, rule_evidence)
    errors += _citation_fidelity_errors(assertions, statements, source_text)
    return errors + _correspondence_errors(assertions, ttl) + _semantic_errors(ttl, assertions)


def _try_load(run_dir: str):
    try:
        return _load_all(_artifact_paths(run_dir))
    except (OSError, ValueError) as exc:
        return f"cannot load artifacts: {exc}"


def _all_errors(schema: dict, assertions: object, ttl: str, derivable: set, rule_evidence: set,
                statements: dict, source_text: str) -> list[str]:
    if not isinstance(assertions, list):
        return ["assertions.json must be a JSON array"]
    errors = _schema_errors(assertions, schema)
    return errors or _later_errors(assertions, ttl, derivable, rule_evidence, statements, source_text)


def _run_checks(run_dir: str) -> list[str]:
    loaded = _try_load(run_dir)
    if isinstance(loaded, str):
        return [loaded]
    return _all_errors(*loaded)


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
        write_results(json_path, [make_entry(1, "PROVENANCE", None,
                                             "FAILED" if errors else "PASSED",
                                             "PROVENANCE_ERROR" if errors else None,
                                             {"errors": errors} if errors else {})])
    return _report(errors)


if __name__ == "__main__":
    sys.exit(main(sys.argv))