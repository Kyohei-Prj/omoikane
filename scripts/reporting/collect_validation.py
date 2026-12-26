"""各検証器の共通形式結果（iteration-NN/<validator>.json）を統合し validation.json を生成する。"""
import json
import sys
from pathlib import Path

_USAGE = "usage: uv run python scripts/reporting/collect_validation.py <run_dir> <iteration> [--final]"
_OK_STATUSES = ("PASSED", "SKIPPED")


def _iteration_dir(run_dir: Path, iteration: str) -> Path:
    return run_dir / "validation" / f"iteration-{int(iteration):02d}"


def _result_files(iter_dir: Path) -> list[Path]:
    return [path for path in sorted(iter_dir.glob("*.json")) if path.name != "validation.json"]


def _load_entries(path: Path) -> list:
    entries = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(entries, list):
        raise ValueError(f"{path}: must be a JSON array of result entries")
    return entries


def _collect(iter_dir: Path) -> list:
    if not iter_dir.is_dir():
        raise ValueError(f"no iteration directory: {iter_dir}")
    return [entry for path in _result_files(iter_dir) for entry in _load_entries(path)]


def _passed(entries: list) -> bool:
    return bool(entries) and all(entry.get("status") in _OK_STATUSES for entry in entries)


def _write(path: Path, iteration: int, entries: list) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {"iteration": iteration, "passed": _passed(entries), "results": entries}
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _run(run_dir: Path, iteration: str, final: bool) -> int:
    try:
        entries = _collect(_iteration_dir(run_dir, iteration))
    except (OSError, ValueError) as exc:
        print(str(exc), file=sys.stderr)
        print("FAILED")
        return 1
    _write(_iteration_dir(run_dir, iteration) / "validation.json", int(iteration), entries)
    if final and _passed(entries):
        _write(run_dir / "validation" / "final" / "validation.json", int(iteration), entries)
    print("OK" if _passed(entries) else "FAILED")
    return 0 if _passed(entries) else 1


def main(argv: list[str]) -> int:
    final = "--final" in argv
    positional = [arg for arg in argv if arg != "--final"]
    if len(positional) != 3:
        print(_USAGE, file=sys.stderr)
        return 2
    return _run(Path(positional[1]), positional[2], final)


if __name__ == "__main__":
    sys.exit(main(sys.argv))
