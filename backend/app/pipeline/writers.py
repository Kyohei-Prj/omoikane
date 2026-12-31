import json
import re
from pathlib import Path

from app.pipeline.scripts import write_atomic

_FID = re.compile(r"FID-(\d+)")
_CARDINALITY_SOURCES = {"ObjectMinCardinality": "min", "ObjectMaxCardinality": "max"}


def canonicalize_axioms(axioms: list) -> list:
    # Lossless serialisation variants the provenance gate cannot see through:
    # a NamedClass{iri} filler wrapper, and a cardinality bound spelled min/max.
    return [dict(axiom, expression=_canonical_node(axiom["expression"]))
            if "expression" in axiom else axiom for axiom in axioms]


def _canonical_node(node):
    if isinstance(node, list):
        return [_canonical_node(item) for item in node]
    if isinstance(node, dict):
        return _canonical_restriction({key: _canonical_value(key, value)
                                       for key, value in node.items()})
    return node


def _canonical_value(key, value):
    inner = _canonical_node(value)
    return _unwrap_named_class(inner) if key == "filler" else inner


def _unwrap_named_class(value):
    if isinstance(value, dict) and value.get("type") == "NamedClass":
        return value.get("iri", value)
    return value


def _canonical_restriction(node):
    source = _CARDINALITY_SOURCES.get(node.get("type"))
    if source is None or source not in node or "cardinality" in node:
        return node
    renamed = {key: value for key, value in node.items() if key != source}
    renamed["cardinality"] = node[source]
    return renamed


def write_json(path: Path, payload) -> Path:
    write_atomic(path, json.dumps(payload, ensure_ascii=False, indent=2) + "\n")
    return path


def write_sparql(run_dir: Path, queries: list) -> Path:
    materialized = [_materialize_query(run_dir, query) for query in queries]
    return write_json(run_dir / "sparql" / "queries.json", materialized)


def _materialize_query(run_dir: Path, query: dict) -> dict:
    entry = {key: value for key, value in query.items() if key != "sparql"}
    entry["file"] = f"sparql/{query['query_id']}.rq"
    write_atomic(run_dir / entry["file"], query["sparql"])
    return entry


def renumber_findings(run_dir: Path, findings: list) -> None:
    start = _global_fid_start(run_dir)
    for offset, finding in enumerate(findings):
        finding["finding_id"] = f"FID-{start + offset:03d}"


def _global_fid_start(run_dir: Path) -> int:
    used = _fid_numbers(run_dir / "fidelity" / "fidelity.json")
    for path in (run_dir / "fidelity").glob("repair-*/failures.json"):
        used |= _fid_numbers(path)
    return max(used, default=0) + 1


def _fid_numbers(path: Path) -> set:
    if not path.is_file():
        return set()
    return {int(number) for number in _FID.findall(path.read_text(encoding="utf-8"))}