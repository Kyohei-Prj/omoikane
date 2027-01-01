"""The orchestrator's tool closures: thin wrappers over the pipeline layer. State
changes happen only through transition.py subprocesses inside the pipeline modules;
nothing here writes an artifact or a manifest directly."""

import json
import re
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal

from sqlalchemy import select

from app.agent.model import current_model_id
from app.core.config import settings
from app.db.database import SessionLocal
from app.db.models import A2uiSurface, SurfaceKind, SurfaceStatus, Thread
from app.pipeline import artifacts, manipulation, repair, stage_agents, stage_runner, validation
from app.pipeline.children import ChildRunner
from app.pipeline.review import ReviewError, build_review_items
from app.pipeline.scripts import run_script, transition, write_atomic
from app.pipeline.stages import STAGE_TABLE
from app.protocols.agui.converter import AWAITING_STATUS, RunState
from app.protocols.a2ui.compiler import compile_choice_surface, compile_review_surface

StageName = Literal[tuple(STAGE_TABLE)]

_RUN_ID = re.compile(r"^RUN-\d{8}-\d{3}$")

_FINAL_ARTIFACTS = (
    ("report", "report/report.md", "Pipeline report", "markdown", None),
    ("ontology", "ontology/ontology.ttl", "Ontology (Turtle)", "code", "turtle"),
    ("validation", "validation/final/validation.json", "Final validation report", "code", "json"),
)

_NEXT_TOOL = {
    "VALIDATING": "run_validation_cycle()",
    "REPAIRING": "run_repair()",
    "AWAITING_APPROVAL": "request_approval()",
    "NEEDS_REVIEW": "request_human_review() or record_review_decision()",
    "COMPLETED": "generate_report()",
    "INGESTING": "fail_run(reason)",
}


def make_pipeline_tools(state: RunState) -> list:
    return [make_pipeline_status(state), make_open_run(state), make_run_stage(state),
            make_run_validation_cycle(state), make_diagnose_validation_failure(state),
            make_run_repair(state), make_request_approval(state), make_request_human_review(state),
            make_record_review_decision(state), make_generate_report(state), make_fail_run(state)]


def make_pipeline_status(state: RunState, *, with_hint: bool = True):
    async def pipeline_status() -> dict:
        """Show the pipeline run bound to this conversation, its state, and the next tool."""
        run_dir = await resolve_run_dir(state.thread_id)
        if run_dir is None:
            return {"status": "no_run"}
        return _status_payload(run_dir, _manifest(run_dir), with_hint)
    return pipeline_status


def _status_payload(run_dir: Path, manifest: dict, with_hint: bool) -> dict:
    payload = {"status": "ok", "run_id": run_dir.name, "state": manifest["status"],
               "retry": manifest["retry"], "artifacts": manifest["artifacts"]}
    if with_hint:
        payload["next_tool"] = _next_tool(manifest["status"])
    return payload


def make_open_run(state: RunState):
    async def open_run(run_id: str) -> dict:
        """Bind this conversation to an existing pipeline run and report its state."""
        if not _RUN_ID.match(run_id):
            return {"status": "error", "detail": f"not a run id: {run_id}"}
        run_dir = settings.runs_dir / run_id
        if not (run_dir / "manifest.json").is_file():
            return {"status": "error", "detail": f"no such run: {run_id}"}
        bound = await _bind_thread(state.thread_id, run_id)
        if bound is not None:
            return bound
        return {"status": "opened", "run_id": run_id, "state": _manifest(run_dir)["status"]}
    return open_run


def make_run_stage(state: RunState):
    async def run_stage(stage: StageName) -> dict:
        """Run one pipeline stage end to end: stage agent, contract, gates, transition."""
        run_dir = await resolve_run_dir(state.thread_id)
        if run_dir is None:
            return {"status": "no_run"}
        return await stage_runner.run_stage(run_dir, stage, stage_agents.run_stage_agent)
    return run_stage


def make_run_validation_cycle(state: RunState):
    async def run_validation_cycle() -> dict:
        """Run every validator once and collect the iteration report."""
        run_dir = await resolve_run_dir(state.thread_id)
        if run_dir is None:
            return {"status": "no_run"}
        return await validation.run_validation_cycle(run_dir)
    return run_validation_cycle


def make_diagnose_validation_failure(state: RunState):
    async def diagnose_validation_failure() -> dict:
        """Diagnose the failed validation iteration and route each failure to a repair."""
        run_dir = await resolve_run_dir(state.thread_id)
        if run_dir is None:
            return {"status": "no_run"}
        return await validation.diagnose_validation_failure(run_dir, stage_agents.run_stage_agent)
    return diagnose_validation_failure


def make_run_repair(state: RunState):
    async def run_repair() -> dict:
        """Apply the diagnosed repairs, then re-run the gates on the patched artifacts."""
        run_dir = await resolve_run_dir(state.thread_id)
        if run_dir is None:
            return {"status": "no_run"}
        return await repair.run_repair(run_dir, stage_agents.run_stage_agent)
    return run_repair


def make_request_approval(state: RunState):
    async def request_approval() -> dict:
        """Present the extracted rules for approval and wait for the user's decision."""
        run_dir = await resolve_run_dir(state.thread_id)
        if run_dir is None:
            return {"status": "no_run"}
        manifest = _manifest(run_dir)
        if manifest["status"] != "AWAITING_APPROVAL":
            return _mismatch(manifest, "AWAITING_APPROVAL")
        review, error = _load_json(run_dir / "review" / "review.json")
        if review is None:
            return {"status": "error", "detail": error}
        try:
            items = build_review_items(review)
        except (ReviewError, KeyError, TypeError) as exc:
            return {"status": "error", "detail": str(exc)[:400]}
        return await _publish_review_surface(state, run_dir.name, items)
    return request_approval


def make_request_human_review(state: RunState):
    async def request_human_review(question: str, option_labels: list[str]) -> dict:
        """Ask the user a decision question and wait for their choice."""
        options = _build_options(option_labels)
        run_dir = await resolve_run_dir(state.thread_id)
        pipeline_run_id = run_dir.name if run_dir else None
        return await _publish_choice_surface(state, question, options, pipeline_run_id)
    return request_human_review


def make_record_review_decision(state: RunState):
    async def record_review_decision() -> dict:
        """Record the user's ruling on a human-review question into the run log."""
        run_dir = await resolve_run_dir(state.thread_id)
        if run_dir is None:
            return {"status": "no_run"}
        manifest = _manifest(run_dir)
        if manifest["status"] != "NEEDS_REVIEW":
            return _mismatch(manifest, "NEEDS_REVIEW")
        decision, error = _load_json(run_dir / "review" / "needs-review-decision.json")
        if decision is None:
            return {"status": "error", "detail": error or "no decision recorded"}
        if not isinstance(decision, dict):
            return {"status": "error", "detail": "the decision file is not an object"}
        choice = str(decision.get("choice", ""))
        write_atomic(run_dir / "logs" / "needs-review-resolution.txt", choice)
        return {"status": "recorded", "state": "NEEDS_REVIEW", "decision": choice}
    return record_review_decision


def make_generate_report(state: RunState):
    async def generate_report() -> dict:
        """Write the pipeline report, fingerprint the run, and publish the final artifacts."""
        run_dir = await resolve_run_dir(state.thread_id)
        if run_dir is None:
            return {"status": "no_run"}
        manifest = _manifest(run_dir)
        if manifest["status"] != "COMPLETED":
            return _mismatch(manifest, "COMPLETED")
        return await _report_and_publish(state, run_dir, manifest["artifacts"])
    return generate_report


async def _report_and_publish(state: RunState, run_dir: Path, recorded: dict) -> dict:
    error = await _report_and_fingerprint(run_dir)
    if error:
        return {"status": "error", "detail": error}
    published, error = await _publish_final_artifacts(state, run_dir, recorded)
    if error:
        return {"status": "error", "detail": error}
    return {"status": "completed", "state": "COMPLETED", "artifacts": published}


_PROPOSAL_OPTIONS = [{"label": "適用する", "value": "apply"},
                     {"label": "却下する", "value": "reject"}]


def make_propose_revision(state: RunState,
                          run_child: ChildRunner = stage_agents.run_stage_agent):
    async def propose_revision(instruction: str) -> dict:
        """Ask the run assistant about this conversation's completed run; a revision
        proposal pauses the run on an apply/reject card. instruction is the user's
        message verbatim."""
        run_dir = await resolve_run_dir(state.thread_id)
        if run_dir is None:
            return {"status": "no_run"}
        manifest = _manifest(run_dir)
        if manifest["status"] != "COMPLETED":
            return _mismatch(manifest, "COMPLETED")
        existing = await _awaiting_surface_for(run_dir.name)
        if existing is not None:
            return {"status": AWAITING_STATUS, "surface_id": existing.id}
        return await _propose_outcome(state, run_dir, instruction, run_child)
    return propose_revision


async def _propose_outcome(state: RunState, run_dir: Path, instruction: str,
                           run_child: ChildRunner) -> dict:
    try:
        outcome = await manipulation.propose(run_dir, instruction, run_child)
    except manipulation.ReplyContractError as exc:
        return {"status": "contract_failed", "detail": str(exc)[:400]}
    except Exception as exc:
        return {"status": "error", "detail": str(exc)[:400]}
    if outcome["status"] == "answered":
        return {"status": "answered", "text": outcome["text"]}
    return await _publish_proposal_surface(state, run_dir.name, outcome["proposal"])


async def _publish_proposal_surface(state: RunState, pipeline_run_id: str,
                                    proposal: manipulation.Proposal) -> dict:
    question = f"修正提案 {proposal.proposal_id}（{proposal.target}）\n{proposal.summary}"
    async with SessionLocal() as db:
        existing = await _awaiting_surface(db, pipeline_run_id)
        if existing is not None:
            return {"status": AWAITING_STATUS, "surface_id": existing.id}
        surface_id = f"surface_{uuid.uuid4().hex[:12]}"
        question_id = f"q_{uuid.uuid4().hex[:12]}"
        db.add(A2uiSurface(id=surface_id, run_id=state.run_id,
                           kind=SurfaceKind.MANIPULATION, question_id=question_id,
                           question=question, options=_PROPOSAL_OPTIONS,
                           items=[{"proposal_id": proposal.proposal_id}],
                           pipeline_run_id=pipeline_run_id,
                           definition=compile_choice_surface(surface_id, question_id,
                                                             question, _PROPOSAL_OPTIONS)))
        await db.commit()
    return {"status": AWAITING_STATUS, "surface_id": surface_id,
            "proposal_id": proposal.proposal_id}


async def _awaiting_surface_for(pipeline_run_id: str) -> A2uiSurface | None:
    async with SessionLocal() as db:
        return await _awaiting_surface(db, pipeline_run_id)


def make_fail_run(state: RunState):
    async def fail_run(reason: str) -> dict:
        """Mark the pipeline run as failed and stop it."""
        run_dir = await resolve_run_dir(state.thread_id)
        if run_dir is None:
            return {"status": "no_run"}
        try:
            new_state = await transition(run_dir, "fail", reason)
        except RuntimeError as exc:
            return {"status": "error", "detail": str(exc)[:400]}
        return {"status": "failed", "state": new_state}
    return fail_run


def make_audit(state: RunState):
    async def audit_tool_call(tool, args, tool_context, tool_response) -> None:
        run_dir = await resolve_run_dir(state.thread_id)
        if run_dir is None:
            return
        status = _response_status(tool_response)
        _append_jsonl(run_dir / "logs" / "tool-calls.jsonl", {
            "ts": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "tool": tool.name, "args": args, "status": status})
    return audit_tool_call


def _response_status(tool_response) -> str | None:
    """ADK AgentTool responses are the wrapped agent's echoed JSON text, not a dict;
    parse it so stage calls keep a status in the audit."""
    if isinstance(tool_response, dict):
        return tool_response.get("status")
    if isinstance(tool_response, str):
        return _json_status(tool_response)
    return None


def _json_status(text: str) -> str | None:
    try:
        parsed = json.loads(text)
    except ValueError:
        return None
    return parsed.get("status") if isinstance(parsed, dict) else None


async def resolve_run_dir(thread_id: str) -> Path | None:
    async with SessionLocal() as db:
        thread = await db.get(Thread, thread_id)
        if thread is None or thread.pipeline_run_id is None:
            return None
        return settings.runs_dir / thread.pipeline_run_id


async def _bind_thread(thread_id: str, run_id: str) -> dict | None:
    async with SessionLocal() as db:
        thread = await db.get(Thread, thread_id)
        if thread is None:
            return {"status": "error", "detail": "conversation not found"}
        if thread.pipeline_run_id not in (None, run_id):
            return {"status": "error",
                    "detail": f"conversation is bound to {thread.pipeline_run_id}"}
        holder = (await db.execute(
            select(Thread.id).where(Thread.pipeline_run_id == run_id))).scalars().first()
        if holder is not None and holder != thread_id:
            return {"status": "error", "detail": f"run {run_id} belongs to another conversation"}
        thread.pipeline_run_id = run_id
        await db.commit()
    return None


def _manifest(run_dir: Path) -> dict:
    return json.loads((run_dir / "manifest.json").read_text(encoding="utf-8"))


def _load_json(path: Path) -> tuple[object, str]:
    try:
        return json.loads(path.read_text(encoding="utf-8")), ""
    except (OSError, ValueError) as exc:
        return None, str(exc)[:400]


def _mismatch(manifest: dict, expected: str) -> dict:
    return {"status": "state_mismatch", "expected": expected, "actual": manifest["status"]}


def _next_tool(status: str) -> str:
    for spec in STAGE_TABLE.values():
        if spec.expect_state == status:
            return f'run_stage("{spec.stage}")'
    return _NEXT_TOOL.get(status, "none")


async def _publish_review_surface(state: RunState, pipeline_run_id: str, items: list) -> dict:
    async with SessionLocal() as db:
        existing = await _awaiting_surface(db, pipeline_run_id)
        if existing is not None:
            return {"status": AWAITING_STATUS, "surface_id": existing.id, "items": len(items)}
        surface_id = f"surface_{uuid.uuid4().hex[:12]}"
        db.add(A2uiSurface(id=surface_id, run_id=state.run_id, kind=SurfaceKind.REVIEW,
                           question_id="", question="Rule review", options=[], items=items,
                           pipeline_run_id=pipeline_run_id,
                           definition=compile_review_surface(surface_id, items)))
        await db.commit()
    return {"status": AWAITING_STATUS, "surface_id": surface_id, "items": len(items)}


async def _publish_choice_surface(state: RunState, question: str, options: list,
                                  pipeline_run_id: str | None) -> dict:
    async with SessionLocal() as db:
        existing = await _awaiting_surface(db, pipeline_run_id) if pipeline_run_id else None
        if existing is not None:
            return {"status": AWAITING_STATUS, "surface_id": existing.id}
        surface_id = f"surface_{uuid.uuid4().hex[:12]}"
        question_id = f"q_{uuid.uuid4().hex[:12]}"
        db.add(A2uiSurface(id=surface_id, run_id=state.run_id, kind=SurfaceKind.CHOICE,
                           question_id=question_id, question=question, options=options,
                           pipeline_run_id=pipeline_run_id,
                           definition=compile_choice_surface(surface_id, question_id, question,
                                                             options)))
        await db.commit()
    return {"status": AWAITING_STATUS, "surface_id": surface_id}


async def _awaiting_surface(db, pipeline_run_id: str) -> A2uiSurface | None:
    return (await db.execute(select(A2uiSurface).where(
        A2uiSurface.pipeline_run_id == pipeline_run_id,
        A2uiSurface.status == SurfaceStatus.AWAITING_INPUT).limit(1))).scalar_one_or_none()


async def _report_and_fingerprint(run_dir: Path) -> str:
    result = await run_script("reporting/generate_report.py", str(run_dir), run_dir=run_dir,
                              log_name="generate-report.txt")
    if not result.ok:
        return _failure_detail(result)
    result = await run_script("reporting/fingerprint.py", str(run_dir), "--model",
                              current_model_id(), run_dir=run_dir, log_name="fingerprint.txt")
    return "" if result.ok else _failure_detail(result)


def _failure_detail(result) -> str:
    return (result.stderr or result.stdout).strip()[:400]


async def _publish_final_artifacts(state: RunState, run_dir: Path,
                                   recorded: dict) -> tuple[list[dict], str]:
    published = []
    for key, relpath, title, artifact_type, language in _FINAL_ARTIFACTS:
        if key in recorded:
            continue
        try:
            published.append(await artifacts.publish_artifact(
                state.thread_id, state.run_id, run_dir / relpath, title,
                artifact_type, language))
            await transition(run_dir, "record-artifact", key, relpath)
        except (RuntimeError, OSError) as exc:
            return published, str(exc)[:400]
    return published, ""


def _append_jsonl(path: Path, row: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(row, ensure_ascii=False, default=str) + "\n")


def _build_options(option_labels: list[str]) -> list[dict]:
    labels = [label.strip() for label in option_labels if label and label.strip()]
    distinct = list(dict.fromkeys(labels))
    if not 2 <= len(distinct) <= 6:
        raise ValueError("option_labels must contain 2-6 distinct entries")
    return [{"label": label, "value": label} for label in distinct]


async def load_surface(surface_id: str) -> A2uiSurface | None:
    async with SessionLocal() as db:
        return (
            await db.execute(select(A2uiSurface).where(A2uiSurface.id == surface_id))
        ).scalar_one_or_none()
