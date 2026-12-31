# Grounding: AgentTool orchestrator flow for omoikane backend

## Goal

The repo's backend drives a 13-state ontology pipeline with a google-adk orchestrator
agent. Today the orchestrator LLM (Qwen4-35B, local llama-server, via LiteLlm) follows a
runbook prompt that routes manifest state to one of 11 deterministic tool closures; stage
child agents are invoked programmatically (fresh Runner + fresh session per call), never
via ADK `AgentTool`.

The user wants an EXPERIMENT: a second flow, selectable alongside the current one, where
stage agents are exposed to the orchestrator as ADK `AgentTool`s and **Qwen4 itself drives
the state transitions / pipeline sequencing through AgentTool calls**. The question the
experiment answers: how much state-transition handling can Qwen4 do correctly when the
routing decisions ride on AgentTool calls instead of the current `run_stage(stage)` enum
tool + `next_tool` hint routing?

Current flow stays fully intact and default. New flow is additive and selectable.

## Current architecture (traced)

### Orchestrator

- `backend/app/agent/factory.py` `build_agent(state)` -> single ADK `Agent`
  (name `pipeline_orchestrator`), `model=build_model()`, `instruction=ORCHESTRATOR_PROMPT`,
  `tools=make_pipeline_tools(state)` (11 closures), `after_tool_callback=make_audit(state)`
  (JSONL audit to `<run>/logs/tool-calls.jsonl`). No `sub_agents`.
- `backend/app/agent/model.py`: `LiteLlm(model="openai/<id>", api_base=settings.llm_base_url,
  api_key=settings.llm_api_key)`; model id auto-resolved from `GET /models` when `llm_model`
  empty. Live target: unsloth/Qwen4-35B-A3B-GGUF on localhost:9931. `llm_timeout_seconds=1800`.
- `backend/app/agent/prompts.py` `ORCHESTRATOR_PROMPT` (56 lines): Step 0 anchor
  (`pipeline_status()` first), Step 1 route-by-manifest-state table (6 stage states ->
  `run_stage("<stage>")`; VALIDATING -> `run_validation_cycle()`; REPAIRING -> `run_repair()`;
  AWAITING_APPROVAL -> `request_approval()`; NEEDS_REVIEW -> `record_review_decision()` or
  `request_human_review()`; COMPLETED -> `generate_report()`), Step 2 react-to-tool-result
  rules (`stage_complete` -> continue; `gate_failed`/`contract_failed` -> retry once then
  escalate; `repair_gate_failed` -> NEVER run_repair again; `state_mismatch` -> re-status),
  stop conditions.
- `backend/app/agent/tools.py` `make_pipeline_tools(state)` returns exactly 11 closures
  (order pinned by tests): `pipeline_status, open_run, run_stage, run_validation_cycle,
  diagnose_validation_failure, run_repair, request_approval, request_human_review,
  record_review_decision, generate_report, fail_run`.
  - `run_stage(stage: StageName)` delegates to `stage_runner.run_stage(run_dir, stage,
    stage_agents.run_stage_agent)`. `StageName = Literal[tuple(STAGE_TABLE)]` (dynamic enum).
  - `pipeline_status()` returns `{run_id, state, retry, artifacts, next_tool}`; `next_tool`
    is a routing hint from a `_NEXT_TOOL` table.
  - Human-gate tools publish `A2uiSurface` rows and return
    `{"status": "awaiting_user_input", "surface_id": ...}`.

### Stage execution (the deterministic core to preserve)

- `backend/app/pipeline/stages.py` `STAGE_TABLE`: 6 LLM stages as frozen dataclasses
  (`StageDef`: expect_state, agent, prompt, reply_keys, schema, persist, gates, post,
  on_success=Transition(verb, next_state), on_gate_failure). Stages: extract_rules,
  generate_cq, define_terms, design_ontology, audit_fidelity, generate_sparql. Backend
  never imports `scripts`; a drift-binding test simulates every declared transition against
  the real RunMachine.
- `backend/app/pipeline/stage_runner.py` `run_stage(run_dir, stage_name, run_child)`:
  1. manifest state must equal `spec.expect_state` else `{"status": "state_mismatch"}`
  2. build task packet = stage prompt + inlined output JSON schema + inlined input artifacts
     (`_packet`, INPUT_BUILDERS: source_text, rules, cqs, glossary, ontology_ttl, ...)
  3. `run_child(agent_name, packet)` -> reply text (saved to `logs/agent-reply-<stage>.txt`)
  4. `scripts/extract_reply.py` per reply_keys -> `contract_failed` on any failure
  5. persist writer (atomic; axioms canonicalised; FID renumbering; .rq materialisation)
  6. schema gate `scripts/validate_artifact.py` -> `contract_failed`
  7. audit short-circuit: audit_fidelity `passed=false` -> triage -> `audit_failed`/`needs_review`
  8. stage gates (check_references / check_provenance / parse_turtle / check_vocabulary /
     check_sparql), first failure short-circuits:
     - `report` stages: `{"status": "gate_failed", gate, detail}` (no transition; prompt
       allows one retry then human review)
     - design_ontology: synthesize `GATE-<gate>` failure -> diagnosis ledger ->
       `design_failed` verb -> `{"status": "repairing"}`
  9. success: `transition(run_dir, spec.on_success.verb)` -> `{"status": "stage_complete",
     "state": <next>, ...}`
- `backend/app/pipeline/children.py` `ChildRunner = Callable[[str, str], Awaitable[str]]`
  (agent_name, task_packet) -> reply. THE injectable seam; tests pass `StubChild`.
- `backend/app/pipeline/stage_agents.py` `run_stage_agent(agent_name, packet)`: fresh
  `InMemorySessionService` + fresh `Runner` per call; `PacketTooLarge` over 400k chars;
  `build_stage_agent` = ADK `Agent(name=sanitised, model=build_model(),
  instruction=.pi/agents/<name>.md body + .pi/skills bodies from frontmatter skills: line)`;
  stage agents have NO tools; `StreamingMode.NONE`, http timeout 1800s.
  Docstring guards the fresh-context guarantee: "no other actor can write to that session,
  and the task packet never passes through the orchestrator's context."

### State machine

- Authoritative: `scripts/state/state_machine.py` `RunMachine` + 13-state `PipelineState`
  (INGESTING, EXTRACTING_RULES, AWAITING_APPROVAL, GENERATING_CQ, DEFINING_TERMS,
  DESIGNING_ONTOLOGY, AUDITING_FIDELITY, GENERATING_SPARQL, VALIDATING, REPAIRING,
  COMPLETED, FAILED, NEEDS_REVIEW). Terminals: COMPLETED/FAILED/NEEDS_REVIEW.
- Single entry point: `scripts/state/transition.py` CLI (verb dispatch, pre-verb manifest
  backup to logs/, schema-validated save). Backend invokes it ONLY as subprocess
  (`backend/app/pipeline/scripts.py` `transition()`); exit code is the contract.
  Repo rule: no direct RunMachine import in backend.
- Manifest (`<run>/manifest.json`) is the single source of pipeline state; SQLite stores
  chat/agent-run bookkeeping only (Thread.pipeline_run_id binds chat -> run).
- Budgets live in the machine: repeat-failure limit 3 per failure id, max_attempts 5
  (validation+design), max_audit_attempts 2; AWAITING_APPROVAL blocks every progress event
  except `approve`; `repair_complete` routes by retry.context (validation -> VALIDATING,
  else -> AUDITING_FIDELITY).
- Validation/repair: `validation.py` (6 checkers + collect; success -> stage_complete ->
  COMPLETED; else diagnose via validation-analyst child -> failure ledger
  `{"failures": [...]}` schema-gated), `repair.py` (per-failure repair, snapshot/restore,
  one bounce-back max, `repair_gate_failed` on second failure).

### Pause / resume protocol (must not change)

- Any tool response dict with `status == "awaiting_user_input"` MUST carry `surface_id`
  (converter raises otherwise); run_service breaks the agent loop; AgentRun -> WAITING_INPUT;
  surface emitted as CUSTOM `a2ui.message`.
- Resume: `POST /api/threads/{id}/actions` -> action_service writes decisions back, runs
  `approve` transition, spawns a NEW AgentRun whose first message is
  "Review approved ... Continue the runbook." (exact strings pinned by tests).

### Run service / streaming

- `run_service.execute_run`: per-thread persistent ADK session (id == thread_id) in a
  module-global `InMemorySessionService`; history rebuilt from DB messages on session miss;
  fresh `Runner(agent=build_agent(state), ...)` per user turn; consumes `run_async` with
  SSE streaming; converter maps ADK events -> AG-UI events persisted to `agent_events`
  table; pause break; finalize emits surface + terminal status.
- Agent is rebuilt every turn from `build_agent(state)` where state = RunState(run_id,
  thread_id). Tool closures capture RunState.

### Test seams

- `backend/tests/run_fixture.py`: `StubChild` (scripted reply queue, records calls) passed
  as `run_child`; `build_run(tmp_path, state, run_id)` drives the REAL RunMachine to any
  state and writes realistic artifacts.
- Tool tests call closures directly with `asyncio.run(tools["name"](args))`; no ADK Runner,
  no LLM. `build_agent` called only to inspect tool names/schema enum.
- Real scripts (gates, transitions, extract, triage) run for real in tests via subprocess.
- Live e2e (only real-model path): `backend/scripts/verify_pipeline.py` spawns uvicorn with
  isolated DB/RUNS_DIR, uploads fixture doc, drives review gate over SSE, restarts, resumes
  with UNSPECIFIED, asserts COMPLETED + state progression + artifact titles + backup chain.
  Current backend suite: 138 tests; root suite: 206.

## ADK AgentTool semantics (ADK 2.17.1, from official docs)

- `AgentTool(agent=<agent>)` goes in the PARENT's `tools` list (not as the agent itself,
  else ValueError). Tool name = wrapped agent's name; tool description = agent's description;
  the parent's model reads both when deciding to call it.
- The wrapped agent runs in a SEPARATE session that ADK DISCARDS after each call. It never
  sees the parent's conversation. (Contrast: single-turn sub-agents run inside the parent
  session; `sub_agents` trees can transfer control.)
- Without `input_schema`, the tool takes a single required string argument named `request`;
  the parent model writes the request text and the wrapped agent receives it as its user
  message. With `input_schema` (pydantic model), the tool takes named arguments and returns
  a dict keyed by the output schema fields.
- The parent's model decides WHEN to call it, reads the returned answer, and continues.
  Control never passes to the specialist.
- Stage agent names must be valid Python identifiers (hyphens sanitised today).

## Hard constraints for the new flow

- C1. Current flow untouched and default. Selection via config (e.g. a new Settings field /
  env var) consulted where the agent is built. Existing 138 backend + 206 root tests green.
- C2. State changes ONLY through `scripts/state/transition.py` subprocess; schema/stage
  gates validate every artifact; retry budgets stay in RunMachine. The LLM must not be able
  to bypass a gate or hand-write the manifest.
- C3. Fresh-context guarantee: stage artifacts and task packets do NOT pass through the
  orchestrator's context; children get isolated sessions.
- C4. Pause/resume protocol unchanged (awaiting_user_input + surface_id; action_service
  resume texts).
- C5. Audit JSONL keeps recording tool calls.
- C6. Testable without a real LLM: the new flow's decision points must sit behind seams
  like `ChildRunner` (or equivalents) so StubChild-style tests work; live verification via
  a verify-script variant is acceptable for the "how well does Qwen4 drive transitions"
  question, but the machinery must be unit-testable.
- C7. Minimalism per repo AGENTS.md: least code that produces the behavior; reuse
  STAGE_TABLE, stage_runner, scripts.transition, the human-gate tools; no speculative options.

## The design question

Where does Qwen4's autonomy sit in the AgentTool flow, and what deterministic boundary
surrounds it? Candidate axes (do not pick by habit; the arena wants structurally distinct
shapes):

- Parent sequencing: orchestrator chooses which stage AgentTool to call and reacts to
  outcomes; children stay passive workers.
- Child autonomy: the wrapped stage agent itself decides sub-steps (reads inputs, submits
  artifact, even sees gate results and retries) within deterministic tool boundaries.
- How children get their inputs without the parent's context: request-string convention,
  child-side file-read tool scoped to the run dir, input_schema with run_id only, etc.
- How much of the existing 11-tool surface the new flow keeps (human gates, validation,
  repair, report) vs delegates.
- How the experiment is observed: outcome contract back to the parent, audit JSONL,
  a live-run probe script comparing transition correctness.

## Rubric (picker's tool; candidates do not see scores)

1. Autonomy placement: the design genuinely moves sequencing/transition decisions into
   AgentTool-calling LLM turns (the experiment's point), while C2 determinism holds —
   gates and transition.py remain the only write path.
2. Fresh-context mechanism: concrete, no artifacts through the orchestrator context (C3);
   child input provisioning is explicit and safe (run-dir scoped).
3. Non-invasiveness: current flow byte-identical in behavior; one config switch; existing
   tests untouched (C1); small diff surface.
4. Interface depth: reuses STAGE_TABLE / stage_runner / scripts / human-gate tools behind
   a small new surface; no pass-through layers; few new modules.
5. Failure semantics: outcome contract for the new flow covers gate_failed, contract_failed,
   state_mismatch, repair routing, pause (awaiting_user_input), escalation — mapped to what
   the parent LLM sees and does.
6. Verifiability: named test seams for unit tests without LLM + a live probe path for the
   actual experiment question.