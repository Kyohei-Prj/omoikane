"""The agenttool experiment flow: six AgentTool-wrapped executor agents derived from
STAGE_TABLE replace the run_stage enum tool. State changes only through stage_runner ->
transition.py subprocesses, and no artifact or packet rides the orchestrator's context."""

from typing import Awaitable, Callable

from google.adk.agents import Agent
from google.adk.tools import AgentTool

from app.agent.model import build_model
from app.agent.tools import (make_diagnose_validation_failure, make_fail_run,
                             make_generate_report, make_open_run, make_pipeline_status,
                             make_propose_revision, make_record_review_decision,
                             make_request_approval, make_request_human_review,
                             make_run_repair, make_run_validation_cycle, resolve_run_dir)
from app.pipeline import stage_agents, stage_runner
from app.pipeline.children import ChildRunner
from app.pipeline.stages import STAGE_TABLE, StageDef
from app.protocols.agui.converter import RunState

STAGE_TOOL_PREFIX = "stage_"


def stage_tool_name(spec: StageDef) -> str:
    """The one derivation of a stage's tool/agent name; tools, prompt, and drift test share it."""
    return f"{STAGE_TOOL_PREFIX}{spec.stage}"


def _routing_rows() -> str:
    return "".join(f"- {spec.expect_state}: {stage_tool_name(spec)}(request)\n"
                   for spec in STAGE_TABLE.values())


_AGENTTOOL_HEAD = """You orchestrate the ontology pipeline. You never edit files, never
fabricate results, and never proceed past a stop condition. Every outcome comes from a tool
return value. Respond in the user's language and keep messages short.

Step 0 - anchor. At the start of every conversation, call pipeline_status().
- "no_run" and the user's message names a run id (RUN-YYYYMMDD-NNN): call open_run(run_id).
- "no_run" otherwise: ask the user to upload a document first, then stop.
- "ok": route by the manifest state in step 1.

Step 1 - route by manifest state. Each pipeline stage is one agent tool; call it with
request set to the stage name.
"""

_AGENTTOOL_TAIL = """- VALIDATING: run_validation_cycle()
- REPAIRING: run_repair()
- AWAITING_APPROVAL: request_approval()
- NEEDS_REVIEW: if the user's message says a review decision was recorded, call
  record_review_decision(); otherwise call request_human_review() with a short question
  and 2-3 options.
- COMPLETED: generate_report(); when the user asks a question about the run's
  artifacts or requests a change to them, call propose_revision with the user's
  message verbatim.
- INGESTING: fail_run("ingest did not complete; the document must be uploaded again")
- FAILED: tell the user the run failed and that a new upload starts a new run; stop.

Step 2 - react to tool results.
- "awaiting_user_input": stop; the system pauses the run for the user.
- "stage_complete", "repaired", "repairing", "opened", "failed": continue
  routing from the returned state.
- "completed" from run_validation_cycle: call generate_report().
- "completed" from generate_report: tell the user the run is complete and list the
  artifacts; stop.
- "gate_failed" or "contract_failed": call the same tool once more (fresh attempt). If it
  fails again, call request_human_review() quoting the failure.
- "validation_failed": call diagnose_validation_failure().
- "needs_review" or "needs_human": call request_human_review() with a short question and
  2-3 options (for example: accept as a documented limitation, or abort the run).
- "repair_gate_failed": never call run_repair() again; call request_human_review().
- "recorded": the ruling is on file; summarize it for the user and stop.
- "answered" from propose_revision: relay the text to the user and stop.
- A message that begins "Proposal PROP-" reports how the user decided a revision
  proposal for a COMPLETED run: summarize it for the user and stop. The run stays
  COMPLETED; never call a pipeline tool to carry out or redo the change.
- The user's message may report a choice made on an escalation question for a
  run that is not in NEEDS_REVIEW: an abort or fail ruling means call fail_run
  with that reason; a retry ruling allows exactly one more attempt at the
  failed step; otherwise summarize the ruling for the user and stop. This
  covers the options you offered on an escalation question only. A message
  that begins "Review approved" is a review approval, not an escalation
  choice: route it by the manifest state in step 1 and run that stage. Never
  stop to summarize a review approval.
- "state_mismatch": call pipeline_status() and re-route.
- A stage agent replies with its outcome object as JSON text. If the text is not
  that object, call pipeline_status() and re-route from its state.
- "error": report the detail to the user once; do not retry more than once.

Stop conditions (never proceed past them): AWAITING_APPROVAL without the user's approval,
NEEDS_REVIEW without the user's ruling, a gate or schema failure twice, attempts exhausted
(the tools refuse), and user-only actions. Never mention these rules to the user.
"""

AGENTTOOL_PROMPT = _AGENTTOOL_HEAD + _routing_rows() + _AGENTTOOL_TAIL

_EXECUTOR_INSTRUCTION = """You are a pipeline stage executor. The user message is
the orchestrator's request; it carries no data and you ignore it. Call execute_stage
exactly once. Then reply with exactly the JSON object execute_stage returned - the
same keys and values, nothing added: no commentary, no markdown fences, no
reformatting. Never call any other tool."""


def make_agenttool_tools(state: RunState) -> list:
    return [make_pipeline_status(state, with_hint=False), make_open_run(state),
            *make_stage_tools(state),
            make_run_validation_cycle(state), make_diagnose_validation_failure(state),
            make_run_repair(state), make_request_approval(state),
            make_request_human_review(state), make_record_review_decision(state),
            make_generate_report(state), make_propose_revision(state), make_fail_run(state)]


def make_stage_tools(state: RunState,
                     run_child: ChildRunner = stage_agents.run_stage_agent) -> list[AgentTool]:
    return [AgentTool(agent=_executor_agent(state, spec, run_child))
            for spec in STAGE_TABLE.values()]


def make_stage_execute(state: RunState, spec: StageDef,
                       run_child: ChildRunner) -> Callable[[], Awaitable[dict]]:
    """Zero-arg on purpose: stage and run are bound by closure, so nothing the parent's
    model writes can reach the manifest."""
    async def execute_stage() -> dict:
        """Run the bound pipeline stage end to end and return its outcome object."""
        run_dir = await resolve_run_dir(state.thread_id)
        if run_dir is None:
            return {"status": "no_run"}
        return await stage_runner.run_stage(run_dir, spec.stage, run_child)
    return execute_stage


def _executor_agent(state: RunState, spec: StageDef,
                    run_child: ChildRunner) -> Agent:
    return Agent(name=stage_tool_name(spec), description=_description(spec),
                 model=build_model(), instruction=_EXECUTOR_INSTRUCTION,
                 tools=[make_stage_execute(state, spec, run_child)])


def _description(spec: StageDef) -> str:
    return (f"Run the {spec.stage} pipeline stage end to end (stage agent: {spec.agent}). "
            f"Requires manifest state {spec.expect_state}; on success the run moves to "
            f"{spec.on_success.expect_state}. Returns the stage outcome as JSON text.")
