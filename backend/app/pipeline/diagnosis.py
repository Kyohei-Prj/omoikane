import json
from pathlib import Path

from app.pipeline.scripts import OMOIKANE_ROOT, run_script, write_atomic


class DiagnosisError(RuntimeError):
    pass


async def write_diagnosis(ledger_path: Path, failures: list[dict], *,
                          run_dir: Path, root: Path = OMOIKANE_ROOT,
                          tag: str) -> Path:
    items_path = ledger_path.with_name(f"{ledger_path.stem}-items.json")
    write_atomic(items_path, json.dumps(failures, ensure_ascii=False, indent=2) + "\n")
    await _schema_gate(items_path, run_dir, root, tag)
    write_atomic(ledger_path, json.dumps({"failures": failures}, ensure_ascii=False, indent=2) + "\n")
    return ledger_path


async def _schema_gate(items_path: Path, run_dir: Path, root: Path, tag: str) -> None:
    schema = root / "schemas" / "failure.schema.json"
    result = await run_script("validate_artifact.py", str(schema), str(items_path),
                              run_dir=run_dir, log_name=f"validate-{tag}.txt", root=root)
    if not result.ok:
        detail = (result.stderr or result.stdout).strip()[:300]
        raise DiagnosisError(f"diagnosis failed the schema gate: {detail}")