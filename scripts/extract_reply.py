import json
import sys
from pathlib import Path

_USAGE = "usage: uv run python scripts/extract_reply.py <key> <raw_reply_path>"


def _read(path: str) -> str:
    return Path(path).read_text(encoding="utf-8")


def _decode_at(text: str, index: int):
    try:
        return json.JSONDecoder().raw_decode(text, index)[0]
    except json.JSONDecodeError:
        return None


def _first_json(text: str):
    for index, char in enumerate(text):
        if char in "{[" and (value := _decode_at(text, index)) is not None:
            return value
    raise ValueError("no JSON value found in reply")


def _keyed_payload(value, key: str):
    return value.get(key) if isinstance(value, dict) else None


def _payload_for(value, key: str):
    payload = value if isinstance(value, list) else _keyed_payload(value, key)
    if payload is None:
        raise KeyError(f"reply does not contain key: {key}")
    return payload


def _extract(text: str, key: str):
    return _payload_for(_first_json(text), key)


def _usage_error() -> int:
    print(_USAGE, file=sys.stderr)
    return 2


def _failure(error) -> int:
    print(str(error), file=sys.stderr)
    return 1


def _emit(argv: list[str]) -> int:
    payload = _extract(_read(argv[2]), argv[1])
    print(json.dumps(payload, ensure_ascii=False))
    return 0


def _run_or_fail(argv: list[str]) -> int:
    try:
        return _emit(argv)
    except (ValueError, KeyError) as error:
        return _failure(error)


def main(argv: list[str]) -> int:
    if len(argv) != 3:
        return _usage_error()
    return _run_or_fail(argv)


if __name__ == "__main__":
    sys.exit(main(sys.argv))