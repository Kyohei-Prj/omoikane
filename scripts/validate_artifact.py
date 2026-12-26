import json
import re
import sys
from pathlib import Path

import jsonschema
from referencing import Registry, Resource
from referencing.jsonschema import DRAFT202012

_USAGE = "usage: uv run python scripts/validate_artifact.py <schema.json> <instance.json>"
_LOCAL_REF = re.compile(r'"\$ref"\s*:\s*"([^"#][^"]*)"')


def _load_json(path: str) -> object:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def local_registry(schema_path: str) -> Registry:
    # review.schema.json のように同一ディレクトリのスキーマを $ref する場合の解決。
    text = Path(schema_path).read_text(encoding="utf-8")
    registry = Registry()
    for ref in _LOCAL_REF.findall(text):
        target = Path(schema_path).parent / ref
        if target.is_file():
            resource = Resource.from_contents(_load_json(str(target)),
                                              default_specification=DRAFT202012)
            registry = registry.with_resource(ref, resource)
    return registry


def _items_of(instance: object) -> list:
    return instance if isinstance(instance, list) else [instance]


def _units_of(schema: dict, instance: object) -> list:
    # Array schemas validate the whole instance; item schemas validate per element.
    if schema.get("type") == "array":
        return [instance]
    return _items_of(instance)


def collect_errors(instance: object, schema: dict, registry: Registry = None) -> list[str]:
    validator = jsonschema.Draft202012Validator(schema, registry=registry or Registry())
    return [
        f"[{index}] {error.message}"
        for index, item in enumerate(_units_of(schema, instance))
        for error in validator.iter_errors(item)
    ]


def _usage_error() -> int:
    print(_USAGE, file=sys.stderr)
    return 2


def _report(errors: list[str]) -> int:
    for error in errors:
        print(error, file=sys.stderr)
    print("FAILED" if errors else "OK")
    return 1 if errors else 0


def main(argv: list[str]) -> int:
    if len(argv) != 3:
        return _usage_error()
    schema = _load_json(argv[1])
    errors = collect_errors(_load_json(argv[2]), schema, local_registry(argv[1]))
    return _report(errors)


if __name__ == "__main__":
    sys.exit(main(sys.argv))