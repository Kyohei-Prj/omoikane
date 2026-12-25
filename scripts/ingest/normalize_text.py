import sys
from pathlib import Path

_USAGE = "usage: uv run python scripts/ingest/normalize_text.py <in_txt_path> <out_txt_path>"


def _normalized(text: str) -> str:
    lines = (" ".join(line.split()) for line in text.splitlines())
    return "".join(f"{line}\n" for line in lines if line)


def _normalize(path: Path, out_path: Path) -> tuple[bool, str]:
    try:
        text = _normalized(path.read_text(encoding="utf-8"))
        out_path.write_text(text, encoding="utf-8")
        return True, ""
    except Exception as exc:
        return False, f"{path}: {exc}"


def _report(ok: bool, error: str) -> int:
    if not ok:
        print(error, file=sys.stderr)
    print("OK" if ok else "FAILED")
    return 0 if ok else 1


def main(argv: list[str]) -> int:
    if len(argv) != 3:
        print(_USAGE, file=sys.stderr)
        return 2
    return _report(*_normalize(Path(argv[1]), Path(argv[2])))


if __name__ == "__main__":
    sys.exit(main(sys.argv))