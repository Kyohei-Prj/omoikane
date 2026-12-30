import asyncio
import json
from pathlib import Path

import pytest

from app.core.config import settings
from app.pipeline.ingest import IngestError, RunIdTaken, UnsupportedDocument, start_run


def _use_runs_dir(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setattr(settings, "runs_dir", tmp_path)


def _load(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def test_txt_upload_reaches_extracting_rules(monkeypatch, tmp_path):
    _use_runs_dir(monkeypatch, tmp_path)
    result = asyncio.run(start_run("spec.txt", "係員は申請を承認する。\n".encode()))
    assert result["state"] == "EXTRACTING_RULES"
    run_dir = Path(result["run_dir"])
    assert (run_dir / "source-normalized.txt").is_file()
    assert _load(run_dir / "manifest.json")["status"] == "EXTRACTING_RULES"
    assert (run_dir / "logs" / "transition-stage_complete.txt").is_file()


def test_markdown_is_treated_as_plain_text(monkeypatch, tmp_path):
    _use_runs_dir(monkeypatch, tmp_path)
    result = asyncio.run(start_run("spec.md", "# 見出し\n本文".encode()))
    assert result["state"] == "EXTRACTING_RULES"
    assert (Path(result["run_dir"]) / "source.txt").read_text(encoding="utf-8") == "# 見出し\n本文"


def test_run_ids_increment_within_a_day(monkeypatch, tmp_path):
    _use_runs_dir(monkeypatch, tmp_path)
    first = asyncio.run(start_run("a.txt", b"x"))
    second = asyncio.run(start_run("b.txt", b"y"))
    assert first["run_id"].endswith("-001")
    assert second["run_id"].endswith("-002")


def test_unsupported_type_creates_no_run(monkeypatch, tmp_path):
    _use_runs_dir(monkeypatch, tmp_path)
    with pytest.raises(UnsupportedDocument):
        asyncio.run(start_run("spec.doc", b"x"))
    assert list(tmp_path.iterdir()) == []


def test_manifest_init_backup_is_recorded(monkeypatch, tmp_path):
    _use_runs_dir(monkeypatch, tmp_path)
    result = asyncio.run(start_run("spec.txt", "本文".encode()))
    assert (Path(result["run_dir"]) / "logs" / "manifest-init.json").is_file()


def test_requested_run_id_is_honoured(monkeypatch, tmp_path):
    _use_runs_dir(monkeypatch, tmp_path)
    result = asyncio.run(start_run("spec.txt", b"x", "RUN-20260101-007"))
    assert result["run_id"] == "RUN-20260101-007"


def test_taken_run_id_is_refused(monkeypatch, tmp_path):
    _use_runs_dir(monkeypatch, tmp_path)
    asyncio.run(start_run("a.txt", b"x", "RUN-20260101-007"))
    with pytest.raises(RunIdTaken):
        asyncio.run(start_run("b.txt", b"y", "RUN-20260101-007"))


def test_malformed_run_id_creates_no_run(monkeypatch, tmp_path):
    _use_runs_dir(monkeypatch, tmp_path)
    with pytest.raises(ValueError, match="RUN-YYYYMMDD-NNN"):
        asyncio.run(start_run("a.txt", b"x", "run-1"))
    assert list(tmp_path.iterdir()) == []


def test_docx_upload_extracts_text(monkeypatch, tmp_path):
    _use_runs_dir(monkeypatch, tmp_path)
    path = tmp_path / "spec.docx"
    _write_sample_docx(path)
    result = asyncio.run(start_run("spec.docx", path.read_bytes()))
    assert result["state"] == "EXTRACTING_RULES"
    source = (Path(result["run_dir"]) / "source.txt").read_text(encoding="utf-8")
    assert "係員は申請を承認する" in source


def test_corrupt_docx_failure_names_the_run(monkeypatch, tmp_path):
    _use_runs_dir(monkeypatch, tmp_path)
    with pytest.raises(IngestError, match="RUN-"):
        asyncio.run(start_run("spec.docx", b"not a real docx"))


def _write_sample_docx(path: Path) -> None:
    import docx

    document = docx.Document()
    document.add_paragraph("係員は申請を承認する。")
    document.save(path)