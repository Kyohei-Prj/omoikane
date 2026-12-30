import asyncio
import json
from pathlib import Path

import pytest

from app.core.config import settings
from app.pipeline.ingest import UnsupportedDocument, start_run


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