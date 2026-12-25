import sys
from pathlib import Path

from pypdf import PdfReader

_USAGE = "usage: uv run python scripts/ingest/extract_pdf.py <pdf_path> <out_txt_path>"


def _pdf_text(path: Path) -> str:
    reader = PdfReader(path)
    return "\n".join(page.extract_text() or "" for page in reader.pages)


def _extract(path: Path, out_path: Path) -> tuple[bool, str]:
    try:
        out_path.write_text(_pdf_text(path), encoding="utf-8")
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
    return _report(*_extract(Path(argv[1]), Path(argv[2])))


if __name__ == "__main__":
    sys.exit(main(sys.argv))