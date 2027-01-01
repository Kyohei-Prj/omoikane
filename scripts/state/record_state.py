"""進捗記録専用：RunMachine のゲートを経由せず manifest の status / current_stage を更新する。"""

import json
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from state.manifest import load_manifest, save_manifest

_USAGE = ("usage: uv run python scripts/state/record_state.py <run_dir> <status> "
          "<current_stage> [--freeze]")


def _backup(run_dir: Path, status: str) -> None:
    logs = run_dir / "logs"
    logs.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(run_dir / "manifest.json", logs / f"manifest-pre-{status}.json")


def _freeze_mark() -> dict:
    return {"frozen_at": datetime.now(timezone.utc).isoformat()}


def record(run_dir: Path, status: str, stage: str, *, freeze: bool = False) -> dict:
    manifest = _mark(load_manifest(run_dir / "manifest.json"), status, stage, freeze)
    _backup(run_dir, status)
    save_manifest(run_dir / "manifest.json", manifest)
    return manifest


def _mark(manifest: dict, status: str, stage: str, freeze: bool) -> dict:
    manifest["status"], manifest["current_stage"] = status, stage
    if freeze:
        manifest["ontology_freeze"] = _freeze_mark()
    return manifest


def _from_argv(argv: list) -> dict:
    args = [arg for arg in argv[1:] if arg != "--freeze"]
    if len(args) != 3:
        raise ValueError(_USAGE)
    return record(Path(args[0]), args[1], args[2], freeze="--freeze" in argv)


def main(argv: list) -> int:
    try:
        print(json.dumps(_from_argv(argv), ensure_ascii=False, indent=2))
        return 0
    except Exception as exc:
        print(f"FAILED {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))