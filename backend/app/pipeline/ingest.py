"""Runbook §1-2 as code."""

import json
import re
import shutil
from datetime import date
from pathlib import Path

from app.core.config import settings
from app.pipeline.scripts import OMOIKANE_ROOT, ScriptResult, run_script

_RUN_SUBDIRS = ("logs", "rules", "review", "cqs", "terminology", "ontology",
                "sparql", "validation", "fidelity", "report")
_PLAIN_TEXT = {".txt", ".md"}
_EXTRACTION = {".docx": "ingest/extract_docx.py", ".pdf": "ingest/extract_pdf.py"}
_RUN_ID = re.compile(r"^RUN-\d{8}-\d{3}$")


class IngestError(RuntimeError):
    pass


class UnsupportedDocument(ValueError):
    pass


class RunIdTaken(IngestError):
    pass


async def start_run(filename: str, content: bytes, run_id: str | None = None) -> dict:
    suffix = Path(filename).suffix.lower()
    if suffix not in _PLAIN_TEXT | _EXTRACTION.keys():
        raise UnsupportedDocument(f"unsupported document type: {suffix or '(none)'}")
    if run_id is not None and not _RUN_ID.match(run_id):
        raise ValueError("run_id must match RUN-YYYYMMDD-NNN")
    run_dir = _create_run_dir(run_id)
    try:
        await _init_run_dir(run_dir, content, suffix)
        await _normalize(run_dir)
        state = json.loads((await _transition(run_dir, "stage_complete")).stdout)["status"]
    except IngestError as exc:
        raise IngestError(f"{run_dir.name}: {exc}") from exc
    return {"run_id": run_dir.name, "state": state, "run_dir": str(run_dir)}


def _create_run_dir(requested: str | None) -> Path:
    if requested is not None:
        run_dir = settings.runs_dir / requested
        try:
            run_dir.mkdir(parents=True)
        except FileExistsError:
            raise RunIdTaken(f"run {requested} already exists") from None
        return run_dir
    day = date.today().strftime("%Y%m%d")
    seq = len(list(settings.runs_dir.glob(f"RUN-{day}-*"))) + 1
    while True:
        run_dir = settings.runs_dir / f"RUN-{day}-{seq:03d}"
        try:
            run_dir.mkdir(parents=True)
            return run_dir
        except FileExistsError:
            seq += 1


async def _init_run_dir(run_dir: Path, content: bytes, suffix: str) -> None:
    for name in _RUN_SUBDIRS:
        (run_dir / name).mkdir(parents=True, exist_ok=True)
    await _write_source(run_dir, content, suffix)
    await _transition(run_dir, "init")
    shutil.copyfile(run_dir / "manifest.json", run_dir / "logs" / "manifest-init.json")


async def _write_source(run_dir: Path, content: bytes, suffix: str) -> None:
    if suffix in _PLAIN_TEXT:
        (run_dir / "source.txt").write_bytes(content)
        return
    raw = run_dir / f"source{suffix}"
    raw.write_bytes(content)
    result = await run_script(_EXTRACTION[suffix], str(raw), str(run_dir / "source.txt"),
                              run_dir=run_dir, log_name=f"extract{suffix}.txt",
                              root=OMOIKANE_ROOT)
    _check(result, f"extract{suffix}")


async def _normalize(run_dir: Path) -> None:
    result = await run_script("ingest/normalize_text.py", str(run_dir / "source.txt"),
                              str(run_dir / "source-normalized.txt"), run_dir=run_dir,
                              log_name="normalize.txt", root=OMOIKANE_ROOT)
    _check(result, "normalize")


async def _transition(run_dir: Path, verb: str) -> ScriptResult:
    result = await run_script("state/transition.py", verb, str(run_dir), run_dir=run_dir,
                              log_name=f"transition-{verb}.txt", root=OMOIKANE_ROOT)
    _check(result, verb)
    return result


def _check(result: ScriptResult, what: str) -> None:
    if not result.ok:
        raise IngestError(f"{what} failed: {(result.stderr or result.stdout).strip()[:400]}")