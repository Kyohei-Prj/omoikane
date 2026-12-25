import sys
from pathlib import Path

from docx import Document

_USAGE = "usage: uv run python scripts/ingest/extract_docx.py <docx_path> <out_txt_path>"


def _document_text(path: Path) -> str:
    return "\n".join(paragraph.text for paragraph in Document(path).paragraphs)


def _extract(path: Path, out_path: Path) -> tuple[bool, str]:
    try:
        out_path.write_text(_document_text(path), encoding="utf-8")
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