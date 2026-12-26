"""検証器共通の結果形式（validation.schema.json の results エントリ）と --json 引数処理。"""
import json
from pathlib import Path

USAGE_JSON_FLAG = "--json <path>"


def split_json_flag(argv: list) -> tuple:
    if "--json" not in argv:
        return list(argv), None
    index = argv.index("--json")
    if index + 1 >= len(argv):
        raise ValueError("--json requires a path")
    return argv[:index] + argv[index + 2:], argv[index + 1]


def make_entry(seq: int, validator: str, target_id, status: str,
               failure_type=None, details=None) -> dict:
    return {"validation_id": f"VAL-{validator}-{seq:03d}",
            "validator": validator, "target_id": target_id, "status": status,
            "failure_type": failure_type, "details": details or {}}


def write_results(path, entries: list) -> None:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(entries, ensure_ascii=False, indent=2) + "\n",
                      encoding="utf-8")
