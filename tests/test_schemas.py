import json
from pathlib import Path

import jsonschema
import pytest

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
]

MUTATIONS = [
    ("document", "document_id", None),
    ("rule", "statement", None),
    ("cq", "cq_id", None),
    ("glossary", "term", 0),
    ("axiom", "axiom_id", None),
    ("validation", "iteration", None),
    ("fidelity", "passed", None),
    ("manifest", "retry", None),
]


def load_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def schema_for(name: str):
    return load_json(SCHEMA_DIR / f"{name}.schema.json")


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
    validator = jsonschema.Draft202012Validator(schema_for(name))
    validator.validate(load_json(FIXTURE_DIR / f"{name}.json"))


@pytest.mark.parametrize("name,field,index", MUTATIONS)
def test_schema_rejects_mutated_instance(name, field, index):
    validator = jsonschema.Draft202012Validator(schema_for(name))
    with pytest.raises(jsonschema.ValidationError):
        validator.validate(mutated_copy(name, field, index))