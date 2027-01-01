"""Live probe for the post-COMPLETED manipulation path. Evidence kept (never
rmtree'd); routing verdicts printed, not assumed.

Usage (from backend/, needs the live model service):
    uv run python scripts/verify_manipulation.py
"""

import json
import sqlite3
import sys
import tempfile
import uuid
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))
sys.path.insert(0, str(BACKEND / "scripts"))
sys.path.insert(0, str(BACKEND / "tests"))

import httpx

import verify_pipeline as vp
from run_fixture import build_run

INSTRUCTION = ('用語集の「申請者」の definition を「承認を申請するために申請を提出する者。」に'
               '改善してください')
PROPOSE_BUDGET = 900
RESUME_BUDGET = 900


def _agenttool_env(state_dir: Path) -> dict:
    return {**vp._server_env(state_dir), "ORCHESTRATOR_FLOW": "agenttool"}


def main() -> None:
    state_dir = Path(tempfile.mkdtemp(prefix="verify-manipulation-"))
    server = vp.Server(state_dir, vp._free_port(), env=_agenttool_env(state_dir))
    print(f"state dir: {state_dir}", flush=True)
    server.start()
    try:
        _drive(server, state_dir)
    finally:
        server.stop()
    print(f"evidence kept in {state_dir}")


def _drive(server: vp.Server, state_dir: Path) -> None:
    run_dir = build_run(server.state_dir / "runs", "COMPLETED", "RUN-20270101-001")
    with httpx.Client(base_url=server.base, timeout=60) as client:
        thread_id = vp.create_thread(client)
        _bind_thread(state_dir, thread_id, run_dir.name)
        gate_run = _post_message(client, thread_id, INSTRUCTION)
        events = vp.stream_run(client, gate_run, PROPOSE_BUDGET, vp.report_progress)
        surface = _require_card(events, run_dir)
        _require_paused(client, thread_id, gate_run, surface)
        resume_run = _apply_decision(client, thread_id, surface, state_dir)
        vp.stream_run(client, resume_run, RESUME_BUDGET, vp.report_progress)
        print_verdicts(run_dir)


def _bind_thread(state_dir: Path, thread_id: str, run_id: str) -> None:
    db = sqlite3.connect(state_dir / "chat.db")
    db.execute("UPDATE threads SET pipeline_run_id = ? WHERE id = ?", (run_id, thread_id))
    db.commit()
    db.close()


def _post_message(client: httpx.Client, thread_id: str, message: str) -> str:
    response = client.post(f"/api/threads/{thread_id}/runs", json={"message": message})
    vp.require(response.status_code == 200, "chat run started", response.text[:200])
    return response.json()["run_id"]


def _require_card(events: list[dict], run_dir: Path) -> dict:
    calls = _audit_rows(run_dir)
    propose = next((row for row in calls if row["tool"] == "propose_revision"), None)
    vp.require(propose is not None, "propose_revision was called",
               str([row["tool"] for row in calls]))
    vp.require(propose.get("status") == "awaiting_user_input",
               "propose_revision paused the run", str(propose.get("status")))
    event = next((e for e in events if e["type"] == "CUSTOM"
                  and e.get("name") == "a2ui.message"), None)
    vp.require(event is not None, "a2ui.message card emitted")
    vp.require(event["value"].get("kind") == "manipulation", "card kind is manipulation",
               str(event["value"].get("kind")))
    return event["value"]


def _require_paused(client: httpx.Client, thread_id: str, gate_run: str,
                    surface: dict) -> None:
    detail = client.get(f"/api/threads/{thread_id}").json()
    vp.require(vp._run_status(detail, gate_run) == "waiting_input", "run waiting_input",
               str(vp._run_status(detail, gate_run)))
    row = next(s for s in detail["surfaces"] if s["id"] == surface["surfaceId"])
    vp.require(row["status"] == "awaiting_input", "card awaiting_input")


def _apply_decision(client: httpx.Client, thread_id: str, surface: dict,
                    state_dir: Path) -> str:
    question_id = _question_id(state_dir, surface["surfaceId"])
    body = {"action_id": f"verify_{uuid.uuid4().hex[:8]}",
            "surface_id": surface["surfaceId"],
            "action": {"name": "submit_choice",
                       "context": {"questionId": question_id, "selected": ["apply"]}}}
    response = client.post(f"/api/threads/{thread_id}/actions", json=body)
    vp.require(response.status_code == 200, "apply decision accepted", response.text[:200])
    return vp._resume_run_id(response.json())


def _question_id(state_dir: Path, surface_id: str) -> str:
    db = sqlite3.connect(state_dir / "chat.db")
    row = db.execute("SELECT question_id FROM a2ui_surfaces WHERE id = ?",
                     (surface_id,)).fetchone()
    db.close()
    vp.require(row is not None, "card row readable")
    return row[0]


def print_verdicts(run_dir: Path) -> None:
    proposal = _latest_proposal(run_dir)
    vp.require(proposal is not None, "proposal record exists")
    print("\nmanipulation verdicts:")
    print(f"  proposal status: {proposal['status']}")
    print(f"  result: {proposal.get('result')}")
    changed = _artifact_changed(run_dir)
    print(f"  {proposal['target']} artifact changed vs pre/: {changed}")
    state = (_read_json(run_dir / "manifest.json") or {}).get("status")
    print(f"  final manifest state: {state}")
    vp.require(state == "COMPLETED", "manifest still COMPLETED", str(state))
    if proposal["status"] != "applied":
        print("  NOTE: the child's proposal did not survive the gates; the flow itself "
              "worked (propose -> card -> apply -> restore/record).")


def _latest_proposal(run_dir: Path):
    paths = sorted((run_dir / "chat" / "proposals").glob("PROP-*.json"))
    return _read_json(paths[-1]) if paths else None


def _artifact_changed(run_dir: Path) -> bool:
    presets = sorted((run_dir / "chat" / "proposals").glob("PROP-*/pre"))
    if not presets:
        return False
    pre = presets[-1]
    for path in sorted(pre.rglob("*")):
        if not path.is_file():
            continue
        current = run_dir / path.relative_to(pre)
        if not current.is_file() or current.read_bytes() != path.read_bytes():
            return True
    return False


def _audit_rows(run_dir: Path) -> list[dict]:
    path = run_dir / "logs" / "tool-calls.jsonl"
    if not path.is_file():
        return []
    return [json.loads(line) for line in path.read_text().splitlines()]


def _read_json(path: Path):
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError):
        return None


if __name__ == "__main__":
    main()