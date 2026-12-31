"""Live probe for the AgentTool flow: verify_pipeline's full run with
ORCHESTRATOR_FLOW=agenttool, evidence kept (never rmtree'd), plus a routing-
correctness table read from the run's tool-call audit log.

Usage (from backend/, needs the live model service):
    uv run python scripts/verify_agenttool_flow.py
"""

import json
import sys
import tempfile
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))
sys.path.insert(0, str(BACKEND / "scripts"))

import verify_pipeline as vp

from app.agent.agenttool import STAGE_TOOL_PREFIX, stage_tool_name
from app.pipeline.stages import STAGE_TABLE

def _agenttool_env(state_dir: Path) -> dict:
    return {**vp._server_env(state_dir), "ORCHESTRATOR_FLOW": "agenttool"}


def main() -> None:
    state_dir = Path(tempfile.mkdtemp(prefix="verify-agenttool-"))
    server = vp.Server(state_dir, vp._free_port(), env=_agenttool_env(state_dir))
    print(f"state dir: {state_dir}", flush=True)
    run_dir = _run_guarded(server, state_dir)
    server.stop()
    print_verdicts(run_dir)
    print(f"evidence kept in {state_dir}")


def _run_guarded(server: vp.Server, state_dir: Path) -> Path:
    try:
        vp.require(vp.FIXTURE.is_file(), "fixture present", str(vp.FIXTURE))
        server.start()
        return _drive(server)
    except vp.Abort as exc:
        server.stop()
        vp._fail(state_dir, exc)
    except BaseException:
        server.stop()
        raise


def _drive(server: vp.Server) -> Path:
    thread_id, gate_run, surface, run_dir = vp.run_gate_phase(server)
    server.restart()
    _checks(run_dir, vp.run_resume_phase(server, thread_id, gate_run, surface))
    return run_dir


def _checks(run_dir: Path, events: list[dict]) -> None:
    vp.check_completed(run_dir, events)
    vp.check_backup_chain(run_dir)


def print_verdicts(run_dir: Path) -> None:
    calls = _stage_calls(run_dir)
    print("\nrouting verdicts:")
    for row in calls:
        print(f"  {row['tool']}: {_verdict(row.get('status'))}")
    _check_order(run_dir, calls)


def _stage_calls(run_dir: Path) -> list[dict]:
    rows = [json.loads(line) for line in
            (run_dir / "logs" / "tool-calls.jsonl").read_text(encoding="utf-8").splitlines()]
    return [row for row in rows if str(row.get("tool", "")).startswith(STAGE_TOOL_PREFIX)]


def _verdict(status) -> str:
    if status == "stage_complete":
        return "hit"
    if status == "state_mismatch":
        return "miss"
    return "unmeasured"


def _check_order(run_dir: Path, calls: list[dict]) -> None:
    expected = [stage_tool_name(spec) for spec in STAGE_TABLE.values()]
    actual = [row["tool"] for row in calls]
    match = "matches" if actual == expected else f"DIFFERS from {expected}"
    print(f"stage-call order {match}; actual: {actual}")
    print(f"final manifest state: {_final_state(run_dir)}")


def _final_state(run_dir: Path) -> str:
    return (_read_json(run_dir / "manifest.json") or {}).get("status", "(unreadable)")


def _read_json(path: Path) -> dict | None:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


if __name__ == "__main__":
    main()
