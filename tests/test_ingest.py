import subprocess
import sys
from pathlib import Path

from docx import Document

REPO_ROOT = Path(__file__).resolve().parents[1]

JAPANESE_LINES = [
    "申請者は申請を提出できる。",
    "承認者は申請を承認できる。",
    "却下された申請は確定できない。",
]
PDF_TEXT = "Applicant may submit an application."


def _run(script: str, *args: str) -> subprocess.CompletedProcess:
    command = [sys.executable, f"scripts/ingest/{script}", *args]
    return subprocess.run(command, cwd=REPO_ROOT, capture_output=True, text=True)


def _write_docx(path: Path, lines: list[str]) -> None:
    document = Document()
    for line in lines:
        document.add_paragraph(line)
    document.save(path)


def _pdf_objects(stream: bytes) -> list[bytes]:
    return [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792]"
        b" /Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        b"<< /Length %d >>\nstream\n%s\nendstream" % (len(stream), stream),
    ]


def _xref_table(offsets: list[int]) -> bytes:
    entries = b"0000000000 65535 f \n" + b"".join(b"%010d 00000 n \n" % o for o in offsets)
    return b"xref\n0 %d\n%s" % (len(offsets) + 1, entries)


def _object_sections(objects: list[bytes]) -> tuple[list[bytes], list[int]]:
    parts, offsets = [b"%PDF-1.4\n"], []
    for number, body in enumerate(objects, start=1):
        offsets.append(sum(map(len, parts)))
        parts.append(b"%d 0 obj\n%s\nendobj\n" % (number, body))
    return parts, offsets


def _pdf_tail(parts: list[bytes], offsets: list[int], xref_at: int) -> bytes:
    parts.append(_xref_table(offsets))
    parts.append(b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n"
                 % (len(offsets) + 1, xref_at))
    return b"".join(parts)


def _pdf_with_text(text: str) -> bytes:
    stream = f"BT /F1 12 Tf 72 720 Td ({text}) Tj ET".encode("ascii")
    parts, offsets = _object_sections(_pdf_objects(stream))
    return _pdf_tail(parts, offsets, sum(map(len, parts)))


def test_extract_docx_writes_japanese_lines(tmp_path):
    source = tmp_path / "rules.docx"
    _write_docx(source, JAPANESE_LINES)
    out = tmp_path / "extracted.txt"
    result = _run("extract_docx.py", str(source), str(out))
    assert result.returncode == 0 and result.stdout.strip() == "OK"
    text = out.read_text(encoding="utf-8")
    assert all(line in text for line in JAPANESE_LINES)


def test_extract_pdf_roundtrips_ascii_text(tmp_path):
    source = tmp_path / "rules.pdf"
    source.write_bytes(_pdf_with_text(PDF_TEXT))
    out = tmp_path / "extracted.txt"
    result = _run("extract_pdf.py", str(source), str(out))
    assert result.returncode == 0 and result.stdout.strip() == "OK"
    assert out.read_text(encoding="utf-8").strip() == PDF_TEXT


def test_normalize_collapses_whitespace_and_drops_blank_lines(tmp_path):
    source = tmp_path / "raw.txt"
    source.write_text("  申請者   は 申請を提出できる。  \n\n\n承認者\tは申請を承認できる。\n  \n",
                      encoding="utf-8")
    out = tmp_path / "normalized.txt"
    result = _run("normalize_text.py", str(source), str(out))
    assert result.returncode == 0 and result.stdout.strip() == "OK"
    expected = "申請者 は 申請を提出できる。\n承認者 は申請を承認できる。\n"
    assert out.read_text(encoding="utf-8") == expected


def test_normalize_missing_input_exits_1(tmp_path):
    result = _run("normalize_text.py", str(tmp_path / "absent.txt"), str(tmp_path / "out.txt"))
    assert result.returncode == 1 and "FAILED" in result.stdout


def test_extract_docx_wrong_argc_exits_2():
    result = _run("extract_docx.py", "only-one-arg")
    assert result.returncode == 2 and "usage" in result.stderr


def test_extract_pdf_wrong_argc_exits_2():
    result = _run("extract_pdf.py")
    assert result.returncode == 2 and "usage" in result.stderr


def test_normalize_wrong_argc_exits_2():
    result = _run("normalize_text.py", "a", "b", "c")
    assert result.returncode == 2 and "usage" in result.stderr