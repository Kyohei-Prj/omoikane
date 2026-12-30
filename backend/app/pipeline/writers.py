import json
import re
from pathlib import Path

from app.pipeline.scripts import write_atomic

_FID = re.compile(r"FID-(\d+)")


def write_json(path: Path, payload) -> Path:
    write_atomic(path, json.dumps(payload, ensure_ascii=False, indent=2) + "\n")
    return path


def write_sparql(run_dir: Path, queries: list) -> Path:
    materialized = [_materialize_query(run_dir, query) for query in queries]
    return write_json(run_dir / "sparql" / "queries.json", materialized)


def _materialize_query(run_dir: Path, query: dict) -> dict:
    entry = {key: value for key, value in query.items() if key != "sparql"}
    entry["file"] = f"sparql/{query['query_id']}.rq"
    write_atomic(run_dir / entry["file"], query["sparql"])
    return entry


def renumber_findings(run_dir: Path, findings: list) -> None:
    start = _global_fid_start(run_dir)
    for offset, finding in enumerate(findings):
        finding["finding_id"] = f"FID-{start + offset:03d}"


def _global_fid_start(run_dir: Path) -> int:
    used = _fid_numbers(run_dir / "fidelity" / "fidelity.json")
    for path in (run_dir / "fidelity").glob("repair-*/failures.json"):
        used |= _fid_numbers(path)
    return max(used, default=0) + 1


def _fid_numbers(path: Path) -> set:
    if not path.is_file():
        return set()
    return {int(number) for number in _FID.findall(path.read_text(encoding="utf-8"))}