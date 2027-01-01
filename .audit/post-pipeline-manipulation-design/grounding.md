# Grounding: post-COMPLETED manipulation path (option B)

## Goal

After a pipeline run reaches COMPLETED, the user issues spot-fix instructions from chat
("AX-0012 の filler を直して" etc.). The orchestrator should be able to apply minimal
revisions to the finished run's artifacts by reusing the existing repair machinery,
WITHOUT touching the 13-state machine. COMPLETED stays terminal. The manipulation
lineage must be durable and auditable.

The user framed the request as "let the orchestrator spot-call an AgentTool after
COMPLETED". The chosen option (B) is a parallel manipulation path beside the state
machine, not a reopen verb.

## The repo's own precedent: the deleted TypeScript CLI

Commit 7323b53 (ancestor of HEAD; CLI deleted in 38b839b "reduce the repo to pi and
Python") shipped exactly this flow. Recover with `git show 7323b53:cli/chat.ts` and
`git show 7323b53:cli/main.ts`. Surviving pieces on disk: `.pi/prompts/run-chat.md`
(the reply contract) and `.pi/agents/run-assistant.md` (agent definition, declares the
minimal-repair skill). Nothing in backend/ references them yet.

The old flow:

```text
chat <run_id> (stdin message)            <- guarded: run must be COMPLETED or NEEDS_REVIEW
├── packet: run_id, status, source_text, rules, cqs, glossary, assertions, ttl,
│           queries, fidelity, recent_chat (last 20 entries), user_message
├── child agent "run-assistant" with run-chat.md prompt + minimal-repair skill
├── reply {"kind": "answer", "text": ...}      -> append to chat/messages.jsonl
└── reply {"kind": "revise", instruction, summary, target, payload}
    -> write chat/proposals/PROP-NNN.json {proposal_id, status: "pending",
       created_at, instruction, summary, target, payload}
    -> append proposal entry to chat/messages.jsonl

apply-revision <run_id> <PROP-NNN>       <- the human confirm step (separate command)
├── guard: proposal.status must be "pending"
├── snapshot 5 families (rules cqs terminology ontology sparql)
│   -> chat/proposals/PROP-NNN/pre/
├── per-target applier:
│   ├── rules/cqs/glossary: replace whole artifact file
│   │   + schema gate (validate_artifact.py) + check_references.py
│   ├── ontology: write payload to logs/chat-patch-PROP-NNN.json
│   │   + apply_repair.py <run_dir> <patch> + check_provenance.py + parse_turtle.py
│   └── queries: persistSparql (write_sparql) + parse_turtle.py + check_sparql.py
├── any gate failure -> restore all 5 families from pre/ -> status "failed" + message
└── success -> run ONE full validation iteration (6 checkers + collect_validation.py,
    fresh validation/iteration-NN dir, NO state transition) -> status "applied"
```

Proposal statuses: pending / applied / failed / rejected. The run-chat.md prompt
forbids the child from applying anything: "あなたは提案を返すだけで、適用はしない".
The child replies exactly one JSON object; targets: rules, cqs, glossary, ontology,
queries with per-target payload contracts (full replacement for small artifacts,
upsert_axioms/remove_axiom_ids/optional ttl for ontology, queries+excluded_cqs for
SPARQL).

## Current architecture (traced this session by three explorers)

### Orchestrator and tool surface

- `backend/app/agent/factory.py` `build_agent(state)` dispatches on
  `settings.orchestrator_flow`: "runbook" -> ORCHESTRATOR_PROMPT + 11 closures
  (`tools.make_pipeline_tools`); "agenttool" -> AGENTTOOL_PROMPT +
  `agenttool.make_agenttool_tools(state)` (16 tools: pipeline_status, open_run, six
  AgentTool stage tools derived from STAGE_TABLE, plus the 9 non-stage closures).
  Both attach `after_tool_callback=make_audit(state)` -> JSONL at
  `<run_dir>/logs/tool-calls.jsonl`.
- AgentTool flow shape (branch feat/agenttool-flow, now the base of this work): each
  stage tool is `AgentTool(agent=_executor_agent(...))`; the executor is a pass-through
  shell whose only tool is a ZERO-ARG closure (`make_stage_execute`) with stage and run
  bound, so nothing the parent model writes reaches the manifest. The shell echoes the
  closure's dict as JSON text. ADK wraps non-dict tool results as {"result": value};
  `_response_status` in tools.py parses the echo for the audit.
- Tool closures resolve the run via `resolve_run_dir(state.thread_id)`
  (thread.pipeline_run_id -> settings.runs_dir/<id>); None -> {"status": "no_run"}.
- State guards live in the pipeline entry points, not the tools: run_stage checks
  manifest status == expect_state; run_validation_cycle/diagnose require VALIDATING;
  run_repair requires REPAIRING; generate_report requires COMPLETED.
- Post-COMPLETED today: a new chat message spawns a fresh chat AgentRun; the API layer
  has no pipeline-state knowledge; the only pipeline-touching tool that works is the
  idempotent generate_report. Every mutation path is closed.

### Repair machinery (the reuse target)

- `backend/app/pipeline/repair.py` `run_repair(run_dir, run_child)` requires REPAIRING
  and a failure ledger located via manifest retry.context. It snapshots the 5 artifact
  families, asks the repair child per failure, applies, gates, one bounce-back, restores
  on failure. The STATE coupling lives here; the machinery underneath is scripts.
- `_PLANS` maps affected artifact types to apply strategies: AXIOM/ONTOLOGY_TTL ->
  patch via apply_repair.py; RULE/CQ/GLOSSARY_TERM/SPARQL_QUERY -> whole-artifact
  replacement, schema-gated, minimality enforced post-hoc by check_repair_diff.py.
- `scripts/apply_repair.py` is fully standalone: `<run_dir> <patch.json>`, merges
  upsert_axioms/remove_axiom_ids into ontology/assertions.json, schema-validates the
  MERGED ledger, all-or-nothing, replaces ontology.ttl only when the patch carries ttl.
  No state check of its own. The REPAIRING guard lives in repair.py, not here.
- `scripts/check_repair_diff.py` compares pre/ vs post/ snapshot trees against a failure
  dict; allowed files per artifact type; non-target axiom preservation; per-entry checks
  for LOCAL/ENTITY scopes. State-agnostic.
- `scripts/check_provenance.py` (357 lines): assertions conform to axiom.schema.json;
  every axiom has evidence; derived_from resolves; TTL owl:Axiom annotations match the
  ledger 1:1 both directions; parsed TTL semantics match each expression.
- `scripts/rdf/parse_turtle.py`, `check_sparql.py`, `check_vocabulary.py`,
  `validate_shacl.py`, `execute_sparql.py`: the six VALIDATING checkers, standalone.
- `scripts/reporting/collect_validation.py <run_dir> <NN> [--final]`: aggregates
  iteration results; exit code is the contract.
- `backend/app/pipeline/writers.py` `write_sparql` materializes .rq files and rewrites
  queries.json; `canonicalize_axioms` normalises expression variants at the write
  boundary.
- `backend/app/pipeline/children.py` `ChildRunner = Callable[[str, str], Awaitable[str]]`
  is THE injectable seam; `stage_agents.run_stage_agent` builds a fresh ADK session +
  Runner per call from `.pi/agents/<name>.md` + declared `.pi/skills/*/SKILL.md` bodies.
  Tests pass StubChild. 400k packet cap; 1800s timeout.
- `backend/app/pipeline/scripts.py` `run_script` is the single subprocess boundary
  (`uv run python scripts/...`, exit code contract, output tee'd to logs/);
  `transition()` shells out to scripts/state/transition.py.

### State machine and freeze

- 13 states; TERMINAL_STATES = {COMPLETED, FAILED, NEEDS_REVIEW}; every RunMachine verb
  rejects terminal states. NO verb leaves COMPLETED. The backend never imports scripts/;
  it invokes transition.py as a subprocess.
- `ontology_freeze` is written inline by stage_complete when landing on
  GENERATING_SPARQL. It is a ROUTING rule, not a lock: failures.py needs_human sends
  ONTOLOGY_ISSUE/TERMINOLOGY_ISSUE to human review when frozen. Nothing prevents file
  edits. README line 51: post-freeze axiom changes are a design-audit deficiency signal.
- `record-artifact` verb bypasses RunMachine entirely: no terminal check, sets
  manifest["artifacts"][key] = relpath. It is the existing precedent for post-COMPLETED
  manifest bookkeeping without a state transition. generate_report uses it.
- generate_report.py and fingerprint.py already write post-COMPLETED without
  transitions. "COMPLETED freezes the state, not the files" is already true.
  logs/fingerprint.json records sha256s but NOTHING verifies them.
- The DB Artifact rows (artifacts.py publish_artifact) are publish-time content
  snapshots, separate from run-dir files; PATCH /api/artifacts edits the DB copy only.
  Nothing syncs a changed run-dir file back to the DB copy.

### Pause/resume protocol (must not change)

- Any tool response dict with status == "awaiting_user_input" MUST carry surface_id
  (converter raises otherwise); run_service breaks the loop; AgentRun -> WAITING_INPUT;
  surface emitted as CUSTOM a2ui.message.
- Resume: POST /api/threads/{id}/actions -> action_service claims the surface
  (AWAITING_INPUT -> ANSWERED, 409 if not awaiting; idempotent by action_id), applies
  the decision, marks the old AgentRun COMPLETED, spawns a NEW AgentRun whose first
  message is synthetic resume text. CHOICE surfaces resume with "The user chose: <labels>
  for <RUN-ID>. Continue the runbook." (or, for NEEDS_REVIEW manifests, "Call
  record_review_decision."). Review approval is code-only (no LLM turn participates).
- request_human_review has NO state guard: it publishes a CHOICE surface in any state.

### Test seams and verification

- backend/tests/run_fixture.py: StubChild (scripted reply queue, records calls) and
  build_run(tmp_path, state, run_id) driving the REAL RunMachine to any state with
  realistic artifacts. Tool tests call closures directly with asyncio.run; real scripts
  run for real in tests via subprocess.
- Current suites: backend 145 (137 pre-existing + 8 agenttool), root 206.
- Live probe pattern: backend/scripts/verify_pipeline.py (shared harness: Server with
  env seam, upload, SSE drive, review gate, restart, resume, COMPLETED assertions) and
  verify_agenttool_flow.py (own main, ORCHESTRATOR_FLOW=agenttool, routing verdict
  table, keeps the evidence dir).
- Real model: unsloth/Qwen4-35B-A3B-GGUF UD-Q4_K_XL at localhost:9931 via LiteLlm.

## Hard constraints

- M1. The 13-state machine is untouched: no new verbs, no new transitions, no edits to
  scripts/state/. COMPLETED stays terminal. The manipulation path never writes
  manifest["status"]. (Manifest bookkeeping, if any, may follow the record-artifact
  precedent.)
- M2. Artifact writes go through the existing script boundary (run_script /
  subprocess, exit-code contract): apply_repair.py, validate_artifact.py,
  check_provenance.py, parse_turtle.py, check_sparql.py, check_references.py,
  collect_validation.py. No parallel apply implementation.
- M3. Fresh-context guarantee: the run-assistant child gets an isolated session via the
  ChildRunner seam; artifact contents never ride the orchestrator's context.
- M4. Audit JSONL keeps recording the manipulation tool calls (make_audit already does
  this for any tool on the surface).
- M5. Pause/resume protocol unchanged if surfaces are involved.
- M6. Existing tests stay green untouched (backend 145 + root 206). The runbook flow's
  tool surface may stay untouched; exposure decisions are part of the design.
- M7. Minimalism per repo AGENTS.md: least code that produces the behavior; functions
  <= 5 lines where possible; self-documenting names; reuse over new machinery.
- M8. Post-freeze ontology changes are human-instruction-driven by definition (this path
  IS the explicit instruction). The lineage must make such changes auditable: what was
  asked, what changed, which gates passed, what validation said after.

## The design question

Where does the confirm step sit, and what is the tool surface? Candidate fork axes
(do not pick by habit; candidates should be structurally distinct):

1. Confirm model: chat-native (user's next message confirms; the orchestrator LLM
   interprets it) vs structured A2UI CHOICE surface (pause/resume protocol, code-only
   decision) vs no separate confirm (the fix instruction itself is the confirmation).
2. Tool surface shape: two tools (propose + apply) vs one tool (manipulate) vs
   AgentTool-wrapped specialist vs plain closures. Which flow(s) expose it (agenttool
   flow only, or also runbook).
3. Proposal lifecycle: full PROP-NNN lineage (old CLI contract) vs lighter record.
4. Post-apply verification: full validation iteration (old CLI) vs targeted gates only
   vs none (trust the apply gates).
5. DB artifact copies: re-publish changed artifacts vs leave DB copies stale vs out of
   scope.

## Rubric (picker's tool; candidates do not see scores)

1. State-machine purity: zero new verbs/transitions; manifest["status"] never written;
   the design does not need a REPAIRING-style state to apply.
2. Reuse depth: apply path goes through the existing scripts and the ChildRunner seam;
   no parallel apply/gate implementation; the old CLI's contract is honoured where it
   exists.
3. Confirm safety: the confirm step is structural, not prompt-only; a misfired or
   misinterpreted apply is bounded (proposal status guard, snapshot restore, lineage).
4. Lineage honesty: proposal, snapshots, gate results, and post-apply validation are
   durably recorded; a post-freeze ontology change is reconstructable from the run dir
   alone.
5. Surface minimalism: smallest tool surface and module diff that delivers the flow;
   runs inside the existing agenttool flow shape; existing tests untouched.
6. Testability: unit-testable with StubChild and build_run without an LLM; a live probe
   path exists for the Qwen4 question.