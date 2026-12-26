"""再現性・監査可能性のために run 成果物のハッシュと実行環境を記録する。"""
import hashlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

_USAGE = "usage: uv run python scripts/reporting/fingerprint.py <run_dir> [--model <model>]"
_EXCLUDED_DIRS = ("logs", ".git", "__pycache__", ".pytest_cache")


def _digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _run_files(run_dir: Path) -> dict:
    files = {}
    for path in sorted(run_dir.rglob("*")):
        if not path.is_file() or any(part in _EXCLUDED_DIRS for part in path.parts):
            continue
        files[path.relative_to(run_dir).as_posix()] = _digest(path)
    return files


def _model_of(argv: list[str]) -> str:
    return argv[argv.index("--model") + 1] if "--model" in argv else ""


def _payload(run_dir: Path, model: str) -> dict:
    return {"generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "model": model, "files": _run_files(run_dir)}


def _run(run_dir: Path, model: str) -> int:
    if not run_dir.is_dir():
        print(f"not a directory: {run_dir}", file=sys.stderr)
        print("FAILED")
        return 1
    payload = _payload(run_dir, model)
    out = run_dir / "logs" / "fingerprint.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"OK files={len(payload['files'])}")
    return 0


def _positional(argv: list[str]) -> list[str]:
    positional, skip = [], False
    for arg in argv:
        if skip:
            skip = False
        elif arg == "--model":
            skip = True
        else:
            positional.append(arg)
    return positional


def main(argv: list[str]) -> int:
    positional = _positional(argv)
    if len(positional) != 2:
        print(_USAGE, file=sys.stderr)
        return 2
    return _run(Path(positional[1]), _model_of(argv))


if __name__ == "__main__":
    sys.exit(main(sys.argv))
