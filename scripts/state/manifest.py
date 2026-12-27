import copy
import json
from pathlib import Path

import jsonschema

_MANIFEST_SCHEMA_PATH = Path(__file__).resolve().parents[2] / "schemas" / "manifest.schema.json"

_INITIAL_MANIFEST = {
    "pipeline_version": "0.1.0",
    "status": "INGESTING",
    "current_stage": "ingest",
    "approval": {"status": "pending"},
    "retry": {"max_attempts": 5, "attempts": 0, "audit_attempts": 0,
              "max_audit_attempts": 2, "failures": {}, "context": None},
    "artifacts": {},
    "last_error": None,
}


def new_manifest(run_id: str) -> dict:
    return {"run_id": run_id, **copy.deepcopy(_INITIAL_MANIFEST)}


def load_manifest(path: Path) -> dict:
    manifest = json.loads(Path(path).read_text(encoding="utf-8"))
    _validate_manifest(manifest)
    return manifest


def save_manifest(path: Path, manifest: dict) -> None:
    _validate_manifest(manifest)
    text = json.dumps(manifest, ensure_ascii=False, indent=2) + "\n"
    Path(path).write_text(text, encoding="utf-8")


def _validate_manifest(manifest: dict) -> None:
    schema = json.loads(_MANIFEST_SCHEMA_PATH.read_text(encoding="utf-8"))
    jsonschema.Draft202012Validator(schema).validate(manifest)