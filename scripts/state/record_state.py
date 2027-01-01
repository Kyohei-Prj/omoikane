"""進捗記録専用：RunMachine のゲートを経由せず manifest の status / current_stage を更新する。"""

import json
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from state.manifest import load_manifest, save_manifest

_USAGE = ("usage: uv run python scripts/state/record_state.py <run_dir> <status> <current_stage>")


def _backup(run_dir: Path, status: str) -> None:
    logs = run_dir / "logs"
    logs.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(run_dir / "manifest.json", logs / f"manifest-pre-{status}.json")


def record(run_dir: Path, status: str, stage: str) -> dict:
    manifest = load_manifest(run_dir / "manifest.json")
    _backup(run_dir, status)
    manifest["status"], manifest["current_stage"] = status, stage
    save_manifest(run_dir / "manifest.json", manifest)
    return manifest


def main(argv: list) -> int:
    try:
        if len(argv) != 4:
            raise ValueError(_USAGE)
        manifest = record(Path(argv[1]), argv[2], argv[3])
        print(json.dumps(manifest, ensure_ascii=False, indent=2))
        return 0
    except Exception as exc:
        print(f"FAILED {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))