# Synthesis note — AgentTool orchestrator flow

Base: **Candidate 3** (minimal table-driven executor).
Judge: three-way tie 11/12; tie-break on "extend most easily without breaking invariants;
prefer cleaner boundary / smaller surface" (arena Phase D rule). Judge verdict:
/tmp/opencode/arena-agenttool/judge.md. Lead reading initially leaned Candidate 1 (the
wrapped agent should be the real specialist); the judge's tie-break convinced: C3 touches
nothing pinned, is structurally timeout-immune, and its diff is trivially deletable when
the experiment ends. Recorded as a resolved disagreement, not a consensus.

## Source-verified facts (ADK 2.17.1, installed venv + repo)

- Nested runs inherit the caller's RunConfig incl. http_options timeout; streaming forced
  NONE (agent_tool.py L409-433). C1's run_service timeout line was necessary for C1's
  shape only; C3 base is immune (heavy work stays in run_stage_agent's own 1800s RunConfig).
- output_schema mismatch raises ValidationError inside AgentTool.run_async, uncaught; with
  no on_tool_error_callback in the repo the run aborts (agent_tool.py L524-528,
  _schema_utils.py L546, _caller.py L579-613). Rejects C2's StageOutcome output_schema.
- Tool result = merged text of the child's last event (agent_tool.py L459-528). Text relay
  is the mechanism for both C1 and C3; sloppy echo needs a re-anchor fallback rule.
- input_schema validation failure returns a graceful error dict (agent_tool.py L269-274).
- Converter: string tool results render fine; pause detection is dict-only, so stage tools
  can never trigger a pause (judge-verified).
- run_stage tail (stage_runner.py L285-299) is a clean verbatim extraction candidate;
  not needed for the C3 base.
- make_audit records status=None for non-dict responses (tools.py L212); the _response_status
  graft restores real statuses for AgentTool text echoes (C5 measurement).

## Grafts adopted

- G1 (from C1): prompt tail rule — unreadable/missing outcome text -> call pipeline_status()
  and re-route from its state. Replaces C3's "report once; do not retry" echo rule.
- G2 (from C2): idempotency test — a stage tool called after the state moved returns
  state_mismatch (the machine refuses, not memory).
- G3 (from C1, if cheap): probe verdict table joins tool-calls.jsonl rows against the run's
  transition evidence (logs/manifest-pre-*.json backups or manifest state progression), so
  each hit/miss is checked against what actually happened.

## Rejected (with reasons)

- C2 output_schema/StageOutcome: aborts the run on echo mismatch (source-verified).
- C2 MAX_STAGE_SUBMISSIONS + agent-reply-<stage>-NN.txt: new non-machine budget, naming
  divergence from today's single reply file; bounds a child loop the base doesn't have.
- C2 child-side retry autonomy: conflates parent routing and child self-correction in the
  measurement. Legitimate as a SECOND experiment variant (grounding sanctions the axis).
- C1 run_service http_options line: base is timeout-immune; don't touch shared plumbing.
- C1 complete_stage/expect_state_ok extraction: unneeded surgery for the base.
- C1 StageRunRequest + two-tool child: the zero-arg closure strictly dominates for the
  passive stance.

## Design contract for implementation (C3 base + grafts)

1. config.py: `orchestrator_flow: Literal["runbook", "agenttool"] = "runbook"`.
2. factory.py: one branch on the setting; runbook branch byte-identical.
3. tools.py: `_resolve_run_dir` -> `resolve_run_dir` (rename, callers in-file);
   `make_pipeline_status(state, *, with_hint: bool = True)` (default preserves output);
   `_response_status(tool_response)` generic JSON-text status parse used by make_audit.
4. NEW app/agent/agenttool.py (~120 lines): `stage_tool_name(spec)` (single derivation:
   f"stage_{spec.stage}"), `AGENTTOOL_PROMPT` assembled at import (head = ORCHESTRATOR_PROMPT
   preamble+Step0 minus next_tool sentence; generated stage rows from STAGE_TABLE; tail =
   non-stage rows + Step 2 rules verbatim + G1 re-anchor rule + stop conditions),
   `make_agenttool_tools(state)` (pinned order, no run_stage), `make_stage_tools(state,
   run_child=stage_agents.run_stage_agent)` (C6 seam), `make_stage_execute(state, spec,
   run_child)` (ZERO-ARG closure: resolve run dir -> run_stage; no_run guard), `_executor_agent`
   (pass-through shell, _EXECUTOR_INSTRUCTION), `_description(spec)` derived from StageDef.
5. NEW tests/test_agenttool_flow.py: surface names/order, seam completes a real stage with
   StubChild, wrong-state refusal, prompt drift-binding, audit JSON-text status, with_hint,
   G2 resubmission idempotency. No LLM.
6. NEW scripts/verify_agenttool_flow.py: live probe over verify_pipeline public names with
   ORCHESTRATOR_FLOW=agenttool env; own main (vp.main rmtree's evidence on success); prints
   the routing verdict table (hit/miss/unmeasured per stage call + final manifest state +
   G3 ground-truth join if cheap); keeps the evidence dir.
7. Untouched: stages.py, stage_runner.py, stage_agents.py, children.py, validation.py,
   repair.py, run_service.py, converter, action_service, prompts.py's ORCHESTRATOR_PROMPT,
   all existing tests, everything under root scripts/ schemas/ .pi/.

Success criteria: cd backend && uv run pytest -> 138 existing + new tests green;
root uv run pytest -> 206 green; app imports; default flow byte-identical (no env var set).