import json
import sys
from pathlib import Path

import jsonschema

_USAGE = "usage: uv run python scripts/validate_artifact.py <schema.json> <instance.json>"


def _load_json(path: str) -> object:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def _items_of(instance: object) -> list:
    return instance if isinstance(instance, list) else [instance]


def _units_of(schema: dict, instance: object) -> list:
    # Array schemas validate the whole instance; item schemas validate per element.
    if schema.get("type") == "array":
        return [instance]
    return _items_of(instance)


def collect_errors(instance: object, schema: dict) -> list[str]:
    validator = jsonschema.Draft202012Validator(schema)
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
    return _report(collect_errors(_load_json(argv[2]), schema))


if __name__ == "__main__":
    sys.exit(main(sys.argv))