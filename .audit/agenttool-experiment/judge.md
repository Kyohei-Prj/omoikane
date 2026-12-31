# Arena verdict — AgentTool orchestrator flow (cross-judge)

Judge: independent, wrote none of the candidates. Repo verified READ-ONLY at
`/home/kyohei/Projects/experiment/omoikane`; ADK source verified at
`backend/.venv/.../google/adk` (2.17.1, the installed version).

## Repo claims verified (decisive ones)

- `stage_runner.run_stage` returns exactly the outcome dicts all three candidates
  describe (`stage_complete/gate_failed/contract_failed/state_mismatch/repairing/
  needs_review`), and `run_stage` = precondition + `_capture_reply` + extract/persist/
  schema-gate/audit-short-circuit/gates/post/transition tail — Candidate 1's
  "verbatim tail extraction" (`complete_stage`) is a faithful sketch. TRUE.
- `build_agent(state)` is called fresh per user turn (`run_service.execute_run`,
  line 53). TRUE.
- `AgentTool(agent=..., skip_summarization=True)` is constructible
  (`agent_tool.py:177-190`); `Agent` (= `LlmAgent`) has `input_schema`/`output_schema`
  fields (`llm_agent.py:458-460`). With `input_schema`, args are validated and the
  child receives the schema JSON as its user message (`agent_tool.py:269-283`);
  without `output_schema` the tool result is the child's final text, with it, a
  validated dict (`agent_tool.py:524-528`). All three candidates' ADK mechanics: TRUE.
- Timeout chain (decisive for C1 vs C2/C3): `AgentTool` forwards the caller's
  `RunConfig` to the nested run (`agent_tool.py:409-433`, with an explicit comment
  that without forwarding there are "no ... HTTP options at all");
  `base_llm_flow.py:428-434` copies `run_config.http_options` into the LLM request;
  `lite_llm.py:5104-5117` reads `http_options.timeout` (ms→s). So Candidate 1's
  claim — nested children inherit the parent's RunConfig, and `run_service`'s current
  `RunConfig(streaming_mode=SSE)` carries no timeout, hence the one-line fix — is
  TRUE and necessary for C1's shape (the child does the heavy LLM work inside the
  nested run). Candidate 3 is structurally immune: its heavy work happens inside
  `stage_agents.run_stage_agent`, which builds its own Runner with the 1800s
  `_run_config()` (`stage_agents.py:73-78`); only the small shell call rides the
  parent's config. Candidate 2 left this hole open (its own risk list).
- Tool exceptions: `_caller.py:579-613` re-raises a tool exception unless an
  `on_tool_error_callback` handles it; the repo sets none. So a child echo that
  fails `output_schema` validation (`validate_schema` → `model_validate_json`
  raises, `_schema_utils.py:546-567`) propagates → `run_service` catches →
  `RunErrorEvent` → run FAILED. This answers Candidate 2's open question:
  **the run aborts**, and confirms Candidate 1's rejection of `output_schema`
  ("fails the whole run") as substantially TRUE.
- Converter: `_handle_tool_responses` json-dumps any response type; pause detection
  (`_handle_special_response`) is dict-only. String results from AgentTool relays
  render fine, and stage tools can never trigger a pause. Candidate 3's flagged
  "one untraced integration point" is SAFE per source.
- `verify_pipeline.py`: `_server_env`, `run_gate_phase`, `resume_with_unspecified`,
  `drive_resume_run`, `check_completed`, `check_backup_chain` exist; `Server.start`
  looks up `_server_env` at call time (monkeypatch works); `_succeed` rmtree's the
  evidence dir on success (Candidate 3's custom probe main is necessary). TRUE.
- Test seams: `StubChild`/`build_run` exist as described; `test_orchestrator.py:64`
  pins the 11-tool order; stage tests call `run_stage` with `StubChild` and pin
  outcome dicts, not internals — so C1's and C2's behavior-preserving extractions
  keep the suite green. `make_audit` records `status=None` for non-dict responses
  (C1's disclosed tradeoff is accurate). `LiteLlm` model-id caching in `model.py`.
  All TRUE.
- `ORCHESTRATOR_PROMPT` is 56 lines with the step-0/1/2 structure and the
  "Review approved" resume rule all three candidate prompts carry over. TRUE.

**No candidate claim about the repo verified as FALSE.** (Minor notes below.)

## Scores (0-2 per criterion; 1-6 rubric)

| # | Criterion | C1 submit-boundary | C2 autonomous child | C3 table-driven executor |
|---|---|---|---|---|
| 1 | Autonomy placement | 2 | 2 | 2 |
| 2 | Fresh-context mechanism | 2 | 2 | 2 |
| 3 | Non-invasiveness | 1 | 2 | 2 |
| 4 | Interface depth | 2 | 2 | 1 |
| 5 | Failure semantics | 2 | 1 | 2 |
| 6 | Verifiability | 2 | 2 | 2 |
| | **Total** | **11** | **11** | **11** |

### Candidate 1 — deep deterministic boundary (11)

1. **Autonomy (2):** parent is a "thin router: it picks a stage AgentTool and reacts
   to the outcome JSON"; every retry/escalation decision rides a parent turn, and the
   submit boundary keeps gates + `transition.py` the only write path (C2 holds;
   `complete_stage` is a verbatim extraction of the verified `run_stage` tail).
2. **Fresh context (2):** `StageRunRequest` — "One validated field, no artifacts (C3
   lives or dies here)" — plus call-time `stage_task` freshness (correctly argued:
   packets inline earlier-stage artifacts that don't exist at build time; run may be
   bound mid-turn by `open_run`). ADK source confirms the child only ever receives
   `{"run_id": ...}` in a discarded session.
3. **Non-invasiveness (1):** one config switch, all existing tests untouched — but
   the `run_service.py` `RunConfig` line means the default flow's effective parent
   timeout is no longer "byte-identical in behavior" (a benign, disclosed loosening;
   still the only candidate touching shared request plumbing).
4. **Interface depth (2):** one new module; `submit_stage_artifact` "hides ~200 lines
   of extraction, persistence, validation, routing, and transition policy"; both
   flows share `complete_stage`, so gate/routing policy has one implementation; the
   child does real work — no pass-through layer.
5. **Failure semantics (2):** complete outcome table incl. `state_mismatch`, `no_run`,
   and the unreadable-relay fallback ("`pipeline_status()`, re-route"); "`awaiting_user_input`
   never comes from a stage tool — structurally untouched" (verified: no such status
   in the vocabulary); double-submit idempotency argued and verified (precondition
   re-check → `state_mismatch`).
6. **Verifiability (2):** boundary closures called directly with `asyncio.run` against
   `build_run` fixtures — exactly the existing test pattern; "StubChild is not needed"
   is correct; live probe joins `tool-calls.jsonl` against transition logs.

### Candidate 2 — autonomous child (11)

1. **Autonomy (2):** parent "delegates whole stages, keeps the human gates ... and
   routes on a typed outcome dict"; child-side retry is a grounding-sanctioned axis;
   gates/`transition.py` remain the only write path; the budget is file-backed and
   "the LLM can spend it but not reset it" (child has no delete tool).
2. **Fresh context (2):** "packets and artifacts travel child-session ↔ run dir only";
   `read_inputs` reuses `stage_runner.packet` (INPUT_BUILDERS single source) and keeps
   the `MAX_PACKET_CHARS` guard; parent sees only its request string and a `StageOutcome`
   with no payload fields.
3. **Non-invasiveness (2):** no `run_service`/`prompts.py`/default-path changes;
   extract + renames are behavior-preserving; tests "pin outcomes, not internals"
   (verified). Smallest honest diff surface after C3.
4. **Interface depth (2):** `StageOutcome` "is simultaneously the child agent's
   `output_schema`, the audit row's `status` source, and the parent's routing
   vocabulary" — one type, three jobs; `submit_reply` is the shared write path; one
   new module.
5. **Failure semantics (1):** status mapping is complete and best-typed (incl.
   `budget_exhausted` → "never call that stage agent again"), but two verified
   hard-failure modes are flagged and left unresolved: a child echo failing
   `StageOutcome` validation raises inside `AgentTool` and — with no
   `on_tool_error_callback` in the repo — aborts the run (source-verified), and the
   `design_ontology` nested run inherits the SDK-default timeout (their own open
   question; C1 proved the mechanism and the fix, C3 proved immunity).
6. **Verifiability (2):** child closures unit-tested directly (submit → `stage_complete`,
   resubmit → `state_mismatch`, budget restart-stable); probe is the existing
   `verify_pipeline.py` with the env var — zero new probe code; audit rows carry a
   real `status` (verified: dict result → `make_audit` records it).

### Candidate 3 — minimal table-driven executor (11)

1. **Autonomy (2):** "every sequencing and retry judgment stays in the orchestrator's
   AgentTool-calling turns, so the experiment measures Qwen4's routing and nothing
   else"; the zero-arg closure is the strongest C2 encoding of the three — "nothing
   the parent writes can reach the manifest" — because the tool takes no arguments at
   all and `run_stage` is reused unmodified.
2. **Fresh context (2):** "zero-arg closure signature + the shell instruction ('it
   carries no data and you ignore it') + ADK's per-call session discard"; the packet is
   built inside the unchanged `run_stage` from the run dir; converter verified generic
   for string results and dict-only pause detection (C3-safe).
3. **Non-invasiveness (2):** smallest diff of the three — config +2, factory +4,
   `tools.py` ~15 lines, one new module; `stage_runner.py`, `stage_agents.py`,
   `prompts.py`, `run_service.py` untouched; `ORCHESTRATOR_PROMPT` byte-identical;
   `_response_status`'s str branch provably never fires for the dict-returning
   runbook tools.
4. **Interface depth (1):** one module, five public names, zero new data structures,
   everything derived from `STAGE_TABLE` — but the executor shell is a self-declared
   "pass-through executor shell": an extra LLM round-trip per stage that hides nothing
   and adds an echo-failure mode. The rubric's "no pass-through layers" clause is not
   met, even though the shell is minimal and forced by the AgentTool premise
   ("This looks like waste and is, by design").
5. **Failure semantics (2):** full table reusing `run_stage`'s verbatim outcome
   vocabulary — the richest of the three (`repairing` keeps `failures`/`ledger`, which
   C2's `StageOutcome` drops); pause structural; audit degrades to an explicit
   "unmeasured" bucket; timeout-immune (heavy work keeps `run_stage_agent`'s own
   1800s RunConfig). Weakest point: the added echo rule is "report the failure to the
   user once; do not retry" rather than a self-healing re-anchor.
6. **Verifiability (2):** `make_stage_execute(state, spec, run_child=StubChild(...))`
   mirrors the existing test seam exactly; drift-binding test pins the generated
   prompt rows against `stage_tool_name`; probe prints a hit/miss/unmeasured routing
   verdict table and keeps evidence (necessary — verified `vp.main` rmtree's on
   success; `_server_env` monkeypatch works — verified call-time lookup).

## Base recommendation: Candidate 3

Three-way tie at 11; the tie-break is "a future maintainer could extend most easily
without breaking invariants; prefer cleaner boundary / smaller surface."

- **C3 touches nothing pinned.** Zero changes to `stage_runner.py`, `stage_agents.py`,
  `prompts.py`, `run_service.py` (verified against the module map); the invariants are
  encoded in a zero-arg signature plus the *unmodified* `run_stage`; extension means
  editing one new module; the drift-binding test makes prompt/table disagreement
  unrepresentable. Its one weakness (shell tax) is confined, honest, and degrades
  gracefully.
- C1's boundary is the cleanest *concept* (one deep submit tool, a typed channel that
  makes C3 violations unrepresentable, shared `complete_stage`), but adopting it as
  base means surgery on the pinned core (extraction discipline) plus the shared
  `run_service` plumbing line — the only candidate not strictly byte-identical on the
  default path. It is the conceptual runner-up.
- C2 carries the most new concepts (budget files, `-NN` attempt naming diverging from
  today's single reply file, outcome shaping, an autonomous retry protocol) and the
  two unresolved failure modes; a maintainer must keep `StageOutcome`, the budget, and
  `submit_reply` in sync.

## Grafts

**From C1 → base:**
1. **The re-anchor fallback rule** — unreadable/missing outcome text → "call
   `pipeline_status()` and re-route" — replacing C3's "report once; do not retry"
   echo rule. One prompt line; turns a sloppy shell echo from a stalled run into a
   self-healing one. Best single graft in the arena.
2. **Probe strengthening (optional):** join `tool-calls.jsonl` rows against the
   transition logs for per-stage ground truth, so each hit/miss verdict is checked
   against what actually happened, not just the final manifest.

Reject from C1: the `run_service` `http_options` line (base is immune — heavy work
stays inside `run_stage_agent` with its own 1800s RunConfig; the line would touch
shared default-flow plumbing for no base benefit); the `complete_stage`/
`expect_state_ok` extraction (unneeded surgery — base reuses `run_stage` verbatim);
`StageRunRequest` + the two-tool child (the zero-arg closure strictly dominates it for
the passive stance).

**From C2 → base:**
1. **The post-success resubmission idempotency test** — "resubmission after success
   is refused by the machine state, not by memory" (`state_mismatch` on a second
   submit). Cheap; pins the double-call/crash semantics C3's probe and recovery story
   rely on but doesn't test.

Reject from C2: `StageOutcome`/`output_schema` (source-verified: echo mismatch raises
inside `AgentTool`, re-raises through `_caller.py` with no `on_tool_error_callback`,
and fails the run; heterogeneous outcome variants resist one schema — C3's rebuttal
holds); `MAX_STAGE_SUBMISSIONS` + `agent-reply-<stage>-NN.txt` convention (a new
non-machine budget and a naming divergence from today's single reply file, bounding a
child loop the base doesn't have); child-side retry autonomy as the base stance (it
conflates two Qwen4 agents' decisions in the measurement — legitimate as a *second*
experiment variant, since grounding explicitly sanctions the axis, but not as base).

**From C3 itself:** nothing to reject; the shell tax stays (forced by the AgentTool
premise) and graft #1 from C1 defuses its worst consequence.

## Flags

**False repo claims: none found.** All three candidates are accurate about the repo —
notably `run_stage`'s outcome dicts, per-turn `build_agent`, `AgentTool`
constructibility, the verify-script names and evidence-dir deletion, and the test
seams all check out. Three claims were upgraded from "asserted" to "source-verified"
during judging: C1's timeout-inheritance mechanism (true, and the fix is in the right
place), C1's "output_schema mismatch fails the whole run" (true), and C3's flagged
converter risk (safe — `_handle_tool_responses` handles strings; pause detection is
dict-only).

**Constraint notes (no C1-C7 violation found):**
- **C1 (strictness):** C1's `run_service` RunConfig line changes the default flow's
  effective parent timeout — disclosed in its tradeoffs, inert in practice, but the
  reason for its single non-invasiveness point.
- **C2:** clean in all three. C2's `MAX_STAGE_SUBMISSIONS` is a new budget outside
  RunMachine, but it removes none of RunMachine's budgets (acknowledged in its text);
  not a violation.
- **C3:** clean in all three. Gap (not violation): C1's `stage_task` omits the
  `MAX_PACKET_CHARS` guard that `run_stage_agent` enforces today — an over-large packet
  would enter the child's context instead of raising `PacketTooLarge`. C2 kept the
  guard; if C1's shape is ever revived, graft the guard.
- **C4/C5/C6/C7:** satisfied by all three. C5 is weakest in C1 (stage-tool audit rows
  carry `status: null` — acknowledged; calls are still recorded, which is what C5
  requires); C2 and C3 both restore a real status (structurally vs best-effort).

**Open questions the source resolved (for the record):**
- C2: "does ADK surface a tool error the parent can route on, or does the run abort?"
  → **Abort** (no `on_tool_error_callback` in the repo; `_caller.py:600-613` re-raises;
  `run_service` → `RunErrorEvent` → `RunStatus.FAILED`).
- C1: nested-run timeout inheritance → **confirmed** in ADK source; the one-line fix
  is correct *for C1's shape only*.
- C3: converter rendering of AgentTool string results → **safe** per source.
