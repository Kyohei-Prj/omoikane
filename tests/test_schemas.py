import json
from pathlib import Path

import jsonschema
import pytest

from validate_artifact import collect_errors, local_registry

REPO_ROOT = Path(__file__).resolve().parents[1]
SCHEMA_DIR = REPO_ROOT / "schemas"
FIXTURE_DIR = Path(__file__).parent / "fixtures"

SCHEMA_NAMES = [
    "document",
    "rule",
    "cq",
    "glossary",
    "axiom",
    "validation",
    "fidelity",
    "manifest",
    "failure",
    "review",
    "review-item",
]

MUTATIONS = [
    ("document", "document_id", None),
    ("rule", "statement", None),
    ("rule", "classification", None),
    ("cq", "cq_id", None),
    ("cq", "knowledge_scope", None),
    ("glossary", "term", 0),
    ("axiom", "axiom_id", None),
    ("axiom", "subject", None),
    ("validation", "iteration", None),
    ("fidelity", "passed", None),
    ("manifest", "retry", None),
    ("failure", "failure_id", None),
    ("failure", "root_cause", None),
    ("review", "run_id", None),
    ("review-item", "item_id", None),
    ("review-item", "resolution_status", None),
]


def load_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def schema_for(name: str):
    return load_json(SCHEMA_DIR / f"{name}.schema.json")


def errors_for(name: str, instance) -> list[str]:
    return collect_errors(instance, schema_for(name), local_registry(str(SCHEMA_DIR / f"{name}.schema.json")))


def mutated_copy(name: str, field: str, index):
    instance = load_json(FIXTURE_DIR / f"{name}.json")
    target = instance[index] if index is not None else instance
    del target[field]
    return instance


@pytest.mark.parametrize("name", SCHEMA_NAMES)
def test_schema_file_is_valid_draft_2020_12(name):
    jsonschema.Draft202012Validator.check_schema(schema_for(name))


@pytest.mark.parametrize("name", SCHEMA_NAMES)
def test_valid_fixture_passes_schema(name):
    assert errors_for(name, load_json(FIXTURE_DIR / f"{name}.json")) == []


@pytest.mark.parametrize("name,field,index", MUTATIONS)
def test_schema_rejects_mutated_instance(name, field, index):
    assert errors_for(name, mutated_copy(name, field, index))


def test_fidelity_finding_requires_finding_id_and_affected_artifact():
    for field in ("finding_id", "affected_artifact"):
        instance = load_json(FIXTURE_DIR / "fidelity.json")
        del instance["findings"][0][field]
        assert errors_for("fidelity", instance), field


def test_fidelity_finding_id_must_match_pattern():
    instance = load_json(FIXTURE_DIR / "fidelity.json")
    instance["findings"][0]["finding_id"] = "F-1"
    assert errors_for("fidelity", instance)


def test_axiom_with_expression_needs_no_triple_terms():
    axiom = load_json(FIXTURE_DIR / "axiom.json")
    for field in ("subject", "predicate", "object"):
        del axiom[field]
    axiom["expression"] = {"sub_class": {"type": "NamedClass", "iri": "ex:Manager"}}
    assert errors_for("axiom", axiom) == []


def test_axiom_without_expression_or_triple_terms_is_rejected():
    axiom = load_json(FIXTURE_DIR / "axiom.json")
    for field in ("subject", "predicate", "object"):
        del axiom[field]
    assert errors_for("axiom", axiom)
