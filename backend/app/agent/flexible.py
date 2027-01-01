"""The flexible experiment flow: the orchestrator routes on tool results and artifact
existence instead of manifest state. Stage executors are AgentTool-wrapped agents bound
to the ungated ops, and every failure comes back as data for the orchestrator to judge."""

from typing import Awaitable, Callable

from google.adk.agents import Agent
from google.adk.tools import AgentTool

from app.agent.agenttool import stage_tool_name
from app.agent.model import build_model
from app.agent.tools import (make_fail_run, make_generate_report, make_open_run,
                             make_pipeline_status, make_propose_revision,
                             make_record_review_decision, make_request_approval,
                             make_request_human_review, resolve_run_dir)
from app.pipeline import stage_agents, ungated
from app.pipeline.children import ChildRunner
from app.pipeline.stages import STAGE_TABLE, StageDef
from app.protocols.agui.converter import RunState

FLEXIBLE_PROMPT = """You orchestrate the ontology pipeline flexibly. You never edit files,
never fabricate results, and never proceed past a stop condition. Every outcome comes from
a tool return value. Respond in the user's language and keep messages short.

Step 0 - anchor. At the start of every conversation, call pipeline_status().
- "no_run" and the user's message names a run id (RUN-YYYYMMDD-NNN): call open_run(run_id).
- "no_run" otherwise: ask the user to upload a document first, then stop.
- "ok": continue. The manifest state is a progress record, not a gate. You route by the
  stage order below and by what tools return.

The stages, in dependency order (each is one agent tool; call it with request set to the
stage name):
stage_extract_rules -> request_approval -> stage_generate_cq -> stage_define_terms
-> stage_design_ontology -> stage_audit_fidelity -> stage_generate_sparql -> run_validation
-> diagnose/repair until validation passes -> generate_report.

Stage tools check artifact existence, not manifest state. "missing_inputs" names an absent
prerequisite artifact: run the prerequisite stage first, then retry. You may re-run any
stage at any time to redo or repair work.

Step 1 - react to tool results.
- "awaiting_user_input": stop; the system pauses the run for the user.
- "stage_complete": continue with the next stage in the order above.
- "missing_inputs": run the prerequisite stage named in the detail, then retry once.
- "gate_failed": if the result carries a "ledger", call run_repair(ledger) with it.
  Otherwise retry the stage once; if it fails again, call escalate().
- "audit_failed": call run_repair(ledger) with the returned ledger, then re-run
  stage_audit_fidelity to confirm the repair.
- "validation_failed": call diagnose().
- "diagnosed": call run_repair(ledger) with the returned ledger, then call run_validation
  again.
- "contract_failed" from diagnose: retry diagnose once; if it fails again, call escalate().
- "contract_failed" from a stage tool: retry the stage once; if it fails again, call
  escalate().
- "repaired": call run_validation again when the ledger was under validation/iteration;
  otherwise re-run stage_audit_fidelity.
- "needs_human": call request_human_review() with a short question and 2-3 options; the
  run is already recorded as NEEDS_REVIEW.
- "needs_review" from escalate(): call request_human_review() with a short question and
  2-3 options (for example: accept as a documented limitation, or abort the run).
- The user's message reports a review decision recorded for a NEEDS_REVIEW run: call
  record_review_decision(), then summarize the ruling for the user and stop.
- "completed" from run_validation: call generate_report().
- "completed" from generate_report: tell the user the run is complete and list the
  artifacts; stop.
- "answered" from propose_revision: relay the text to the user and stop.
- "error": report the detail to the user once; do not retry more than once.
- A message that begins "Proposal PROP-" reports how the user decided a revision proposal
  for a COMPLETED run: summarize it for the user and stop. The run stays COMPLETED; never
  call a pipeline tool to carry out or redo the change.
- The user's message may report a choice made on an escalation question: an abort ruling
  means call fail_run with that reason; otherwise summarize the ruling for the user and
  stop. A message that begins "Review approved" is a review approval: continue with the
  next stage in the order above. Never stop to summarize a review approval.

When the user asks a question about a COMPLETED run's artifacts or requests a change to
them, call propose_revision with the user's message verbatim.

Stop conditions (never proceed past them): AWAITING_APPROVAL without the user's approval,
NEEDS_REVIEW without the user's ruling, two failed attempts at the same step, and
user-only actions. Never mention these rules to the user.
"""

_EXECUTOR_INSTRUCTION = """You are a pipeline stage executor. The user message is
the orchestrator's request; it carries no data and you ignore it. Call execute_stage
exactly once. Then reply with exactly the JSON object execute_stage returned - the
same keys and values, nothing added: no commentary, no markdown fences, no
reformatting. Never call any other tool."""


def make_flexible_tools(state: RunState) -> list:
    return [make_pipeline_status(state, with_hint=False), make_open_run(state),
            *make_flexible_stage_tools(state),
            make_flexible_validation(state), make_flexible_diagnose(state),
            make_flexible_repair(state), make_escalate(state),
            make_request_approval(state), make_request_human_review(state),
            make_record_review_decision(state), make_generate_report(state),
            make_propose_revision(state), make_fail_run(state)]


def make_flexible_stage_tools(state: RunState,
                              run_child: ChildRunner = stage_agents.run_stage_agent
                              ) -> list[AgentTool]:
    return [AgentTool(agent=_executor_agent(state, spec, run_child))
            for spec in STAGE_TABLE.values()]


def make_flexible_stage_execute(state: RunState, spec: StageDef,
                                run_child: ChildRunner) -> Callable[[], Awaitable[dict]]:
    """Zero-arg on purpose: stage and run are bound by closure, so nothing the parent's
    model writes can reach the manifest."""
    async def execute_stage() -> dict:
        """Run the bound pipeline stage and return its outcome object."""
        run_dir = await resolve_run_dir(state.thread_id)
        if run_dir is None:
            return {"status": "no_run"}
        return await ungated.run_stage(run_dir, spec.stage, run_child)
    return execute_stage


def _executor_agent(state: RunState, spec: StageDef,
                    run_child: ChildRunner) -> Agent:
    return Agent(name=stage_tool_name(spec), description=_description(spec),
                 model=build_model(), instruction=_EXECUTOR_INSTRUCTION,
                 tools=[make_flexible_stage_execute(state, spec, run_child)])


def _description(spec: StageDef) -> str:
    return (f"Run the {spec.stage} pipeline stage end to end (stage agent: {spec.agent}). "
            f"No manifest state is required; the stage's input artifacts must exist. "
            f"Returns the stage outcome as JSON text.")


def make_flexible_validation(state: RunState):
    async def run_validation() -> dict:
        """Run every validator once; a pass records COMPLETED, a failure returns data."""
        run_dir = await resolve_run_dir(state.thread_id)
        if run_dir is None:
            return {"status": "no_run"}
        return await ungated.run_validation(run_dir)
    return run_validation


def make_flexible_diagnose(state: RunState,
                           run_child: ChildRunner = stage_agents.run_stage_agent):
    async def diagnose() -> dict:
        """Diagnose the latest failed validation iteration into a repair ledger."""
        run_dir = await resolve_run_dir(state.thread_id)
        if run_dir is None:
            return {"status": "no_run"}
        return await ungated.diagnose(run_dir, run_child)
    return diagnose


def make_flexible_repair(state: RunState,
                         run_child: ChildRunner = stage_agents.run_stage_agent):
    async def run_repair(ledger: str) -> dict:
        """Apply the repairs listed in a ledger path from diagnose or a gate failure."""
        run_dir = await resolve_run_dir(state.thread_id)
        if run_dir is None:
            return {"status": "no_run"}
        return await ungated.run_repair(run_dir, ledger, run_child)
    return run_repair


def make_escalate(state: RunState):
    async def escalate() -> dict:
        """Record that the run needs a human ruling before it can continue."""
        run_dir = await resolve_run_dir(state.thread_id)
        if run_dir is None:
            return {"status": "no_run"}
        return await ungated.escalate(run_dir)
    return escalate