"""Live end-to-end check of the ADK-orchestrated ontology pipeline.

Spawns its own uvicorn backend on a free port with an isolated SQLite DB and
runs dir, uploads tests/fixtures/sample_business_rules.txt, drives the
pipeline to the review gate, restarts the backend, resumes with every
judgment question answered UNSPECIFIED, and asserts COMPLETED with published
artifacts, an SSE-visible state progression, a complete manifest backup
chain, and a tool-call audit log. Needs the live Ollama model service.

Usage (from backend/): uv run python scripts/verify_pipeline.py
"""

import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import uuid
from pathlib import Path

import httpx

BACKEND = Path(__file__).resolve().parents[1]
REPO_ROOT = BACKEND.parent
FIXTURE = REPO_ROOT / "tests" / "fixtures" / "sample_business_rules.txt"
TERMINAL = frozenset({"RUN_FINISHED", "RUN_ERROR"})
GATE_BUDGET = 1_500
RESUME_BUDGET = 5_400
PROGRESSION = frozenset({"DEFINING_TERMS", "DESIGNING_ONTOLOGY", "AUDITING_FIDELITY",
                         "GENERATING_SPARQL", "VALIDATING", "COMPLETED"})
FINAL_TITLES = frozenset({"Pipeline report", "Ontology (Turtle)", "Final validation report"})

sys.path.insert(0, str(REPO_ROOT / "scripts"))
from state.state_machine import PipelineState


class Abort(Exception):
    pass


def require(ok: bool, label: str, detail: str = "") -> None:
    print(f"{'PASS' if ok else 'FAIL'}: {label}" + (f" ({detail})" if detail else ""))
    if not ok:
        raise Abort(label)


def _server_env(state_dir: Path) -> dict:
    return {**os.environ, "DB_PATH": str(state_dir / "chat.db"),
            "RUNS_DIR": str(state_dir / "runs")}


class Server:
    def __init__(self, state_dir: Path, port: int, env: dict | None = None) -> None:
        self.state_dir = state_dir
        self.port = port
        self.base = f"http://127.0.0.1:{port}"
        self.env = env
        self.process: subprocess.Popen | None = None

    def start(self) -> None:
        argv = [sys.executable, "-m", "uvicorn", "app.main:app", "--port", str(self.port)]
        with (self.state_dir / "server.log").open("a") as log:
            self.process = subprocess.Popen(argv, cwd=BACKEND,
                                            env=self.env or _server_env(self.state_dir),
                                            stdout=log, stderr=subprocess.STDOUT)
        self.wait_health()

    def wait_health(self, timeout: float = 90) -> None:
        deadline = time.time() + timeout
        while time.time() < deadline and not self._healthy():
            time.sleep(0.5)
        require(self._healthy(), f"backend healthy on :{self.port}")

    def _healthy(self) -> bool:
        try:
            return httpx.get(f"{self.base}/health", timeout=2).status_code == 200
        except httpx.HTTPError:
            return False

    def restart(self) -> None:
        self.process.terminate()
        self.process.wait(timeout=20)
        self.start()

    def stop(self) -> None:
        if self.process is None or self.process.poll() is not None:
            return
        self.process.terminate()
        try:
            self.process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            self.process.kill()


def stream_run(client: httpx.Client, run_id: str, budget: float, on_event) -> list[dict]:
    events: list[dict] = []
    try:
        with client.stream("GET", f"/api/runs/{run_id}/events",
                           timeout=httpx.Timeout(30.0, read=120.0)) as response:
            for event in _event_stream(response, budget, run_id, on_event):
                events.append(event)
    except httpx.HTTPError as exc:
        raise Abort(f"stream of run {run_id} failed: {exc}") from exc
    return events


def _event_stream(response, budget: float, run_id: str, on_event):
    for line in _data_lines(response, budget, run_id):
        event = json.loads(line)
        on_event(event)
        yield event
        if event["type"] in TERMINAL:
            return


def _data_lines(response, budget: float, run_id: str):
    deadline = time.time() + budget
    for line in response.iter_lines():
        if time.time() > deadline:
            raise Abort(f"run {run_id} exceeded its {budget:.0f}s budget")
        if line.startswith("data:"):
            yield line[5:]


def report_progress(event: dict) -> None:
    kind = event["type"]
    if kind == "TOOL_CALL_START":
        print(f"  tool {event['toolCallName']}", flush=True)
    elif kind == "TOOL_CALL_RESULT":
        print(f"    {_brief(event.get('content', ''))}", flush=True)
    elif kind == "RUN_ERROR":
        print(f"  RUN_ERROR: {event.get('message', '')}", flush=True)


def _brief(content: str) -> str:
    payload = _unwrap_result(_json(content))
    if not isinstance(payload, dict):
        return str(content)[:100]
    keep = {k: payload[k] for k in ("status", "state", "stage", "detail") if k in payload}
    return json.dumps(keep, ensure_ascii=False)[:160]


def _json(text: str):
    try:
        return json.loads(text)
    except ValueError:
        return None


def _unwrap_result(payload):
    # ADK normalises non-dict tool results to {"result": value}; AgentTool echoes text.
    if (isinstance(payload, dict) and set(payload) == {"result"}
            and isinstance(payload["result"], str)):
        inner = _json(payload["result"])
        if isinstance(inner, dict):
            return inner
    return payload


def observed_states(events: list[dict]) -> set[str]:
    results = (e for e in events if e["type"] == "TOOL_CALL_RESULT")
    payloads = (_unwrap_result(_json(e.get("content", ""))) for e in results)
    return {p["state"] for p in payloads
            if isinstance(p, dict) and isinstance(p.get("state"), str)}


def upload_document(client: httpx.Client) -> dict:
    content = FIXTURE.read_bytes()
    response = client.post("/api/documents",
                           files={"file": (FIXTURE.name, content, "text/plain")})
    require(response.status_code == 200, "upload accepted", response.text[:200])
    body = response.json()
    require(body["state"] == "EXTRACTING_RULES", "upload lands in EXTRACTING_RULES",
            str(body["state"]))
    return body


def create_thread(client: httpx.Client) -> str:
    response = client.post("/api/threads", json={"title": "verify pipeline"})
    require(response.status_code == 200, "thread created", response.text[:200])
    return response.json()["id"]


def _start_orchestrator_run(client: httpx.Client, thread_id: str, run_id: str) -> str:
    message = f"Run the ontology pipeline on {run_id}"
    response = client.post(f"/api/threads/{thread_id}/runs", json={"message": message})
    require(response.status_code == 200, "orchestrator run started", response.text[:200])
    gate_run = response.json()["run_id"]
    print(f"  gate run {gate_run}", flush=True)
    return gate_run


def drive_to_gate(client: httpx.Client, thread_id: str, run_id: str) -> tuple[str, dict]:
    gate_run = _start_orchestrator_run(client, thread_id, run_id)
    events = stream_run(client, gate_run, GATE_BUDGET, report_progress)
    require(_finished_cleanly(events), "gate run paused at the review surface", _tail(events))
    surface = _surface_event(events)
    require("AWAITING_APPROVAL" in observed_states(events), "AWAITING_APPROVAL seen over SSE")
    _check_pause_visible(client, thread_id, gate_run, surface, "at the gate")
    return gate_run, surface


def _finished_cleanly(events: list[dict]) -> bool:
    types = [event["type"] for event in events]
    return "RUN_FINISHED" in types and "RUN_ERROR" not in types


def _tail(events: list[dict]) -> str:
    return str([event["type"] for event in events[-3:]])


def _surface_event(events: list[dict]) -> dict:
    event = next((e for e in events if e["type"] == "CUSTOM" and e.get("name") == "a2ui.message"),
                 None)
    require(event is not None, "a2ui.message review surface emitted")
    value = event["value"]
    require(value.get("kind") == "review", "surface kind is review", str(value.get("kind")))
    require(len(value.get("items", [])) >= 1, "review surface carries rule items")
    return value


def _run_status(detail: dict, run_id: str):
    return next((r["status"] for r in detail["runs"] if r["id"] == run_id), None)


def _surface_row(detail: dict, surface_id: str) -> dict:
    return next((s for s in detail["surfaces"] if s["id"] == surface_id), {"status": "missing"})


def _check_pause_visible(client: httpx.Client, thread_id: str, gate_run: str,
                         surface: dict, when: str) -> None:
    detail = client.get(f"/api/threads/{thread_id}").json()
    require(_run_status(detail, gate_run) == "waiting_input", f"run waiting_input {when}",
            str(_run_status(detail, gate_run)))
    require(_surface_row(detail, surface["surfaceId"])["status"] == "awaiting_input",
            f"surface awaiting_input {when}")


def check_survives_restart(client: httpx.Client, thread_id: str, gate_run: str,
                            surface: dict) -> None:
    _check_pause_visible(client, thread_id, gate_run, surface, "after restart")
    replay = stream_run(client, gate_run, 60, lambda event: None)
    require(bool(replay) and replay[-1]["type"] == "RUN_FINISHED",
            "event history replays after restart", str(len(replay)))


def _unspecified_answers(surface: dict) -> dict:
    return {q["question_id"]: ["UNSPECIFIED"]
            for item in surface["items"] for q in item["questions"]}


def _resume_run_id(outcome: dict) -> str:
    require(not outcome["duplicate"] and bool(outcome.get("run_id")), "resume run created",
            str(outcome))
    return outcome["run_id"]


def resume_with_unspecified(client: httpx.Client, thread_id: str, surface: dict) -> str:
    answers = _unspecified_answers(surface)
    body = {"action_id": f"verify_{uuid.uuid4().hex[:8]}", "surface_id": surface["surfaceId"],
            "action": {"name": "submit_review", "context": {"answers": answers}}}
    response = client.post(f"/api/threads/{thread_id}/actions", json=body)
    require(response.status_code == 200, "review decisions accepted", response.text[:200])
    print(f"  {len(answers)} judgment question(s) answered UNSPECIFIED", flush=True)
    return _resume_run_id(response.json())


def drive_resume_run(client: httpx.Client, resume_run: str) -> list[dict]:
    print(f"  resume run {resume_run}", flush=True)
    events = stream_run(client, resume_run, RESUME_BUDGET, report_progress)
    require(_finished_cleanly(events), "pipeline run finished cleanly", _tail(events))
    return events


def check_completed(run_dir: Path, events: list[dict]) -> None:
    manifest = json.loads((run_dir / "manifest.json").read_text())
    require(manifest["status"] == "COMPLETED", "manifest reaches COMPLETED",
            str(manifest["status"]))
    _require_progression(events)
    titles = _artifact_titles(events)
    require(FINAL_TITLES <= titles, "final artifacts published over SSE", str(sorted(titles)))


def _require_progression(events: list[dict]) -> None:
    missing = PROGRESSION - observed_states(events)
    require(not missing, "SSE shows the full state progression", str(sorted(missing)))


def _artifact_titles(events: list[dict]) -> set[str]:
    return {event["value"]["title"] for event in events
            if event["type"] == "CUSTOM" and event.get("name") == "artifact.created"}


def check_persisted(client: httpx.Client, thread_id: str) -> None:
    detail = client.get(f"/api/threads/{thread_id}").json()
    require(len(detail["artifacts"]) >= 3, "artifacts restored in thread detail",
            str(len(detail["artifacts"])))
    report = next((a for a in detail["artifacts"] if a["title"] == "Pipeline report"), None)
    require(report is not None and len(report["content"]) > 50, "report artifact has content")
    require(any(m["role"] == "assistant" for m in detail["messages"]),
            "assistant messages persisted")


def check_backup_chain(run_dir: Path) -> None:
    logs = run_dir / "logs"
    _check_init_backup(logs)
    _check_approve_backup(logs)
    _check_backup_states(logs)
    _check_audit_log(logs)


def _check_init_backup(logs: Path) -> None:
    init = _read_json(logs / "manifest-init.json") or {}
    require(init.get("status") == "INGESTING", "init manifest backup", str(init.get("status")))


def _check_approve_backup(logs: Path) -> None:
    approve = _read_json(logs / "manifest-pre-approve.json") or {}
    require(approve.get("status") == "AWAITING_APPROVAL", "approve backup captures the gate",
            str(approve.get("status")))


def _check_backup_states(logs: Path) -> None:
    valid = {state.value for state in PipelineState}
    bad = [p.name for p in logs.glob("manifest-pre-*.json")
           if (_read_json(p) or {}).get("status") not in valid]
    require(not bad, "every pre-transition backup holds a valid state", str(bad))


def _check_audit_log(logs: Path) -> None:
    path = logs / "tool-calls.jsonl"
    lines = path.read_text().splitlines() if path.is_file() else []
    require(len(lines) >= 8, "tool-call audit log covers the run", str(len(lines)))


def _read_json(path: Path):
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError):
        return None


def run_gate_phase(server: Server) -> tuple[str, str, dict, Path]:
    with httpx.Client(base_url=server.base, timeout=60) as client:
        upload = upload_document(client)
        thread_id = create_thread(client)
        gate_run, surface = drive_to_gate(client, thread_id, upload["run_id"])
        return thread_id, gate_run, surface, Path(upload["run_dir"])


def run_resume_phase(server: Server, thread_id: str, gate_run: str,
                     surface: dict) -> list[dict]:
    with httpx.Client(base_url=server.base, timeout=60) as client:
        check_survives_restart(client, thread_id, gate_run, surface)
        resume_run = resume_with_unspecified(client, thread_id, surface)
        events = drive_resume_run(client, resume_run)
        check_persisted(client, thread_id)
        return events


def _run_all(server: Server, state_dir: Path) -> None:
    thread_id, gate_run, surface, run_dir = run_gate_phase(server)
    server.restart()
    events = run_resume_phase(server, thread_id, gate_run, surface)
    check_completed(run_dir, events)
    check_backup_chain(run_dir)


def _log_tail(state_dir: Path) -> str:
    path = state_dir / "server.log"
    if not path.is_file():
        return "(no server log)"
    return "\n".join(path.read_text().splitlines()[-15:])


def _fail(state_dir: Path, exc: Abort) -> None:
    print(f"ABORTED: {exc}")
    print(_log_tail(state_dir))
    print(f"evidence kept in {state_dir}")
    sys.exit(1)


def _succeed(server: Server, state_dir: Path) -> None:
    server.stop()
    shutil.rmtree(state_dir, ignore_errors=True)
    print("all checks passed")


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def main() -> None:
    state_dir = Path(tempfile.mkdtemp(prefix="verify-pipeline-"))
    server = Server(state_dir, _free_port())
    print(f"state dir: {state_dir}", flush=True)
    _run_guarded(server, state_dir)
    _succeed(server, state_dir)


def _run_guarded(server: Server, state_dir: Path) -> None:
    try:
        _boot(server, state_dir)
    except BaseException as exc:
        _fail_or_stop(server, state_dir, exc)


def _boot(server: Server, state_dir: Path) -> None:
    require(FIXTURE.is_file(), "fixture present", str(FIXTURE))
    server.start()
    _run_all(server, state_dir)


def _fail_or_stop(server: Server, state_dir: Path, exc: BaseException) -> None:
    server.stop()
    if not isinstance(exc, Abort):
        raise exc
    _fail(state_dir, exc)


if __name__ == "__main__":
    main()
