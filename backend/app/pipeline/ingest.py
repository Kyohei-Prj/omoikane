"""Runbook §1-2 as code."""

import json
from datetime import date
from pathlib import Path

from app.core.config import settings
from app.pipeline.scripts import OMOIKANE_ROOT, ScriptResult, run_script

_RUN_SUBDIRS = ("logs", "rules", "review", "cqs", "terminology", "ontology",
                "sparql", "validation", "fidelity", "report")
_PLAIN_TEXT = {".txt", ".md"}
_EXTRACTION = {".docx": "ingest/extract_docx.py", ".pdf": "ingest/extract_pdf.py"}


class IngestError(RuntimeError):
    pass


class UnsupportedDocument(ValueError):
    pass


async def start_run(filename: str, content: bytes) -> dict:
    suffix = Path(filename).suffix.lower()
    if suffix not in _PLAIN_TEXT | _EXTRACTION.keys():
        raise UnsupportedDocument(f"unsupported document type: {suffix or '(none)'}")
    run_dir = _new_run_dir()
    await _init_run_dir(run_dir, content, suffix)
    await _normalize(run_dir)
    state = json.loads((await _transition(run_dir, "stage_complete")).stdout)["status"]
    return {"run_id": run_dir.name, "state": state, "run_dir": str(run_dir)}


def _new_run_dir() -> Path:
    day = date.today().strftime("%Y%m%d")
    seq = len(list(settings.runs_dir.glob(f"RUN-{day}-*"))) + 1
    run_dir = settings.runs_dir / f"RUN-{day}-{seq:03d}"
    while run_dir.exists():
        seq += 1
        run_dir = settings.runs_dir / f"RUN-{day}-{seq:03d}"
    return run_dir


async def _init_run_dir(run_dir: Path, content: bytes, suffix: str) -> None:
    for name in _RUN_SUBDIRS:
        (run_dir / name).mkdir(parents=True, exist_ok=True)
    await _write_source(run_dir, content, suffix)
    await _transition(run_dir, "init")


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