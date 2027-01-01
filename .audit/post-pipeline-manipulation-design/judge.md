# Cross-judge verdict — post-COMPLETED manipulation path

Independent of the candidates and the orchestrator's reading. One input to the pick.
All claims below were checked against the repo at HEAD and the precedent commit 7323b53.

## Score table

| # | Criterion | C1 (faithful rebuild) | C2 (surface-gated) | C3 (instruction-is-confirm) |
|---|---|---|---|---|
| 1 | State-machine purity | 3 | 3 | 3 |
| 2 | Reuse depth | 3 | 2 | 3 |
| 3 | Confirm safety | 2 | 3 | 1 |
| 4 | Lineage honesty | 3 | 3 | 3 |
| 5 | Surface minimalism | 2 | 2 | 3 |
| 6 | Testability | 3 | 3 | 3 |
| | **Total** | **16** | **16** | **16** |

### Justifications

1. **State-machine purity** — all 3. C1/C3 read `manifest["status"]` only (the old
   `assertChatAllowed`, verified at `7323b53:cli/main.ts:461`); C2 never writes it and its
   test asserts COMPLETED-after-apply. No candidate needs a REPAIRING-style state; the
   `run_validation_iteration` extraction is guard-free in all three.
2. **Reuse depth** — C1: 3 (applier table matches `TARGET_APPLIERS` gate-for-gate, verified
   against the deleted `cli/chat.ts`; snapshot/restore renamed from `repair.py`; validation
   iteration extracted from the real `_CHECKERS`; even improves the old CLI's write-then-gate
   order to repair.py's candidate-then-write). C2: 2 (scripts + ChildRunner + compiler +
   validator all reused, but duplicates `repair.py`'s snapshot/restore ~15 lines and parses
   the reply in-process instead of `extract_reply.py`). C3: 3 (deepest mechanical reuse:
   `PERSIST_WRITERS["sparql_files"]`, `check_repair_diff.py` as a gate, `extract_reply.py`
   per key, shared `_collect`, snapshot rename).
3. **Confirm safety** — C1: 2 (a confirm step exists — second user message, separate
   AgentRun, pending-status guard, idempotent re-apply refusal — but its interpretation is
   prompt-only: nothing structurally stops the orchestrator calling propose+apply in one
   turn; the prompt forbids it). C2: 3 (the only fully structural confirm: card click claimed
   code-only by `action_service`, single-decision enforcement, claim/409/action_id
   idempotence, surface-bound proposal id removes the wrong-id failure mode). C3: 1 (no
   confirm step at all; the user never sees the proposal before artifacts mutate; the
   verbatim-instruction rule is prompt-only by the design's own admission, fabrication
   detection is after-the-fact. Bounding is strongest of the three but that is the second
   clause of this criterion, not the first).
4. **Lineage honesty** — all 3. C1: PROP file + `pre/` + candidate/patch under the proposal
   dir + gate tees + iteration + result; patch-moved-to-proposal-dir is an improvement over
   the old CLI. C2: same + `post/` snapshot + a resume-text contract table. C3: same +
   `diff.json` minimality evidence + `gate_logs`/`validation` embedded in the proposal
   record itself. All flag stale DB artifact copies; all reconstruct a post-freeze change
   from the run dir alone (M8).
5. **Surface minimalism** — C1: 2 (two tools, largest new module: chat log, packet with
   `recent_chat`, applier table). C2: 2 (one tool, but widest module diff: models.py +
   action_service.py + tools.py + manipulation.py + prompt + pin). C3: 3 (one tool, no DB or
   service changes, mechanical repair.py rename, extends the existing live probe instead of
   adding a new script). All three touch exactly one existing test (the `AGENTTOOL_SURFACE`
   pin at `test_agenttool_flow.py:30`, verified) and leave the runbook flow alone.
6. **Testability** — all 3. Every candidate is StubChild + `build_run` + real scripts, no
   LLM (seams verified: `run_fixture.py` StubChild:104, build_run:47; all gate scripts exist).
   C2 has the most layers testable (module / closure / action_service with captured spawn);
   C3 is honest that the positive ontology path belongs to the live probe; C1's plan is
   complete. Each names a live-probe path for the Qwen4 routing question.

## Recommendation: Candidate 2 as base

The three tie at 16 with mirror-image profiles: C1 buys faithfulness with a weak confirm,
C2 buys a structural confirm with duplicated plumbing and the widest diff, C3 buys
minimalism by dropping the confirm. The tie-breaker is criterion 3, because it is the one
criterion where the candidates differ *structurally* rather than in taste, and because the
repo's own evidence points one way:

- The deleted CLI's confirm was a **separate human command**. C2 is the only candidate that
  keeps a human decision between proposal and mutation *structurally* (card + code-only
  claim, the review-gate precedent the grounding calls out). C1 keeps it in letter (a second
  message the LLM must interpret); C3 removes it.
- M8 makes post-freeze ontology changes an audit event. A code-only decision record
  (proposal file settled inside the claim transaction, Action row, resume text) is the
  strongest audit artifact of the three; "the orchestrator LLM decided the user confirmed"
  is the weakest.
- C1's queries path has a concrete contract gap (see refuted claims below): its applier
  requires `query_id` but nothing makes the child send it, so the queries target fails at
  the gate in production until the prompt is edited. C2's one-line `run-chat.md` edit is
  the most correct of the three (it names both `query_id` and `cq_id`, matching
  `check_sparql.py`'s `_REQUIRED_KEYS`).

C2's weaknesses are all additive-mechanism fixes from the losers (graft list below) — none
require reversing its stance. That is not true of the alternatives: grafting C2's confirm
onto C3 means splitting C3's fused one-call core, which C3's own rationale rejects as
"the two-tool lifecycle wearing a trench coat" — a base that fights its graft. Grafting
C2's confirm onto C1 is coherent but still leaves C1's two-tool surface and packet/chat-log
machinery to shrink, i.e. the same graft plus surface reduction. C2 accepts every graft
without a stance collision.

### What would break the tie (if the picker disagrees)

- **C1 over C2** if the arena rules that surface minimalism outranks confirm structure —
  e.g. if adding a `SurfaceKind` and an `action_service` branch is judged too much protocol
  surface for a spot-fix path. Then C1 must still fix the queries contract gap.
- **C3 over C2** if "no invalid state may persist" (restore-on-any-failure, validation as
  gate) is judged to outrank "no mutation without a human click" — i.e. if the arena reads
  the task as "apply minimal revisions safely" rather than "preserve propose→confirm→apply".
  C3's guarantee (run byte-identical unless every gate *and* the iteration pass) is genuinely
  the strongest; it just buys it by deleting the confirm the rubric names.
- **C1 vs C3** (both fail the confirm clause): C1 keeps a confirm step, C3 has none. On the
  rubric C1 > C3 here; on minimalism/reuse C3 > C1.

## Graft list (mechanisms, by source)

**From C3 → into C2's base:**

1. `_require_query_ids_preserved` + `_require_query_fields` — pre-write checks in the
   queries applier. C2's appliers honour `TARGET_APPLIERS` but have no bound on dropping or
   adding queries. Cheap, structural, pre-write.
2. The `check_repair_diff.py` minimality gate with a synthesized ARTIFACT-scope diagnosis
   (`_diff_gate` + `_diff_diagnosis`). C2 already snapshots `post/`, so it drops straight
   in; it proves family confinement and non-target axiom preservation using the repair
   path's own state-agnostic gate. C1 and C2 both skip this gate entirely.
3. The per-run-dir `asyncio.Lock` around propose/apply. C2's "one card per run ⇒ numbering
   never races" invariant is **TOCTOU-wrong**: the `_awaiting_for` pre-check and the surface
   publish are separate sessions, so two concurrent AgentRuns on one COMPLETED run can both
   pass the check, both run children, and both write `PROP-001.json`. C3's lock is the fix.
   (C1 has the same race and does not claim otherwise.)

**From C1 → into C2's base:**

4. Rename `repair.py`'s private `_snapshot`/`_restore` to public `snapshot_families` /
   `restore_families` and import them (verified: private, `_FAMILIES` at repair.py:12, and
   **no test references them** — the only grep hit is a test *name*). This deletes C2's
   duplicated ~15 lines; C2's own tradeoff concedes a third consumer would justify
   extraction, and C1/C3 both prove the rename is mechanical.
5. Per-key reply parsing via `extract_reply.py` (extract `kind`, then the branch keys),
   wrapped in C2's `Answer | Revision` dataclasses. C2's justification ("the reply needs the
   whole object") is weak: `repair.py`'s `_extract_patch`/`_extract_artifact` prove per-key
   extraction handles exactly this shape, and it is the repo convention in both the repair
   and validation paths.

**Keep from C2 (already correct):** the `run-chat.md` queries edit (names `query_id` **and**
`cq_id` — C3's edit drops the explicit `cq_id`, which `check_sparql.py` still requires);
the in-transaction claim-and-settle shape; the no-`--final` deviation (documented, and
`collect_validation.py` only writes `validation/final/` when passed — verified).

**Stance ruling for the picker (not a graft):** C3's validation-as-gate (iteration failure
→ restore) vs C1/C2's applied-and-recorded (old-CLI semantics). C3's is stricter; the cost
is that a validation flake rolls back a structurally valid change. C2's keeps the old CLI's
recorded outcome. Either is defensible; decide it explicitly, don't inherit it.

## Claims verified or refuted against the code

### The three specifically requested checks

1. **C2's "frontend needs zero changes" — VERIFIED functionally, with a type-level caveat.**
   `QuestionCard.tsx` renders `surface.messages` (the compiled definition) through a generic
   `MessageProcessor` — kind-agnostic; `handleOutboundMessage` handles `submit_choice`
   generically (line 91); `answeredRows` special-cases only `"review"` (line 82), so a
   `"manipulation"` kind falls into the generic options branch and works. `event-reducer.ts`
   stores `kind`/`items` from the `a2ui.message` event verbatim (lines 74–78);
   `run_service.emit_surface_event` forwards `kind` and `items` (lines 99, 103); `items` is
   an existing nullable JSON column already used by review surfaces (`tools.py:296`);
   `compile_choice_surface(surface_id, question_id, question, options)` matches C2's usage
   exactly (`compiler.py:9`). Caveat: the TS unions `kind: "choice" | "review"`
   (`types/chat.ts:31,54`, `types/agui.ts:16`) don't include `"manipulation"` — nothing does
   an exhaustive check and payloads arrive via casts, so there is no compile or runtime
   break, but the types become inaccurate. Honest phrasing: zero *functional* frontend
   changes; a three-line type widening is the truthful follow-up.

2. **C3's diff-gate claim — VERIFIED.** `check_repair_diff.py` usage is
   `<pre_dir> <post_dir> <diagnosis.json>` (matches C3's invocation); `_ALLOWED_BY_TYPE`
   contains all five of C3's type mappings (RULE/CQ/GLOSSARY_TERM/AXIOM/SPARQL_QUERY);
   ARTIFACT scope enforces family confinement via `_unexpected_files`; `_axiom_errors`
   enforces non-target axiom preservation against the synthesized diagnosis ids; the
   `{"failures": [...]}` batch shape is supported; SPARQL_QUERY allows `queries.json` plus
   all `.rq` files present in `pre/`. C3's `_diff_diagnosis` shape matches the script.
   **One correction to C3's justification:** "a dropped query is invisible to every checker"
   is wrong for drops — `check_sparql.py`'s `_coverage_errors` fails a required CQ with no
   covering query (visible unless the CQ is excluded or ABox). Adds carrying an existing
   `cq_id` *are* invisible (only duplicate `query_id`s are flagged). The id-set check is
   still justified — for adds, and for fail-fast pre-write — but the stated reason is
   overstated.

3. **C3's query-preservation claim — mechanism VERIFIED, justification partially refuted**
   (see above). The check is C3's own new pre-write code, not a script; `_require_query_fields`
   mirrors `repair.py`'s `_require_sparql_payload` (query_id + sparql, repair.py:230).

4. **C1's "`.pi/prompts/run-chat.md` needs no edit" — REFUTED as unproven/fragile.**
   The contract's explicit per-query fields are `cq_id` + `sparql` (run-chat.md line 46);
   `query_id` is only implied by the "既存クエリのフィールド（… など）" clause. Meanwhile
   `writers.write_sparql` hard-keys on `query_id` (`_materialize_query`, writers.py:59 —
   KeyError without it) and `check_sparql.py` requires
   `("query_id", "cq_id", "file", "expected_result_type", "expected_columns")` plus the
   `SQ-\d{3}` pattern. The real `queries.json` (RUN-20261231-002) carries both ids, so a
   well-behaved child echoing "existing fields verbatim" *would* include `query_id` — but
   the contract does not require it, and C1's own unit test passes `query_id` explicitly,
   proving nothing about the child. C1 is internally safe (its applier checks `query_id`
   first → gate failure → restore, no crash), but the queries target is likely to fail in
   production until the prompt is edited. C2's and C3's one-line edits are cheap insurance;
   C2's is the most correct.

### Other load-bearing claims checked

- **Precedent (7323b53):** `assertChatAllowed` = COMPLETED or NEEDS_REVIEW, guarding both
  `chat` and `apply-revision` (main.ts:461,481,498) — C1/C3 faithful, C2's COMPLETED-only is
  a deliberate tightening (flagged). `Proposal` interface field-for-field as all three
  describe; statuses pending/applied/failed/rejected; `TARGET_APPLIERS` gate-for-gate as
  C1/C2 claim; ontology patch at `logs/chat-patch-PROP-NNN.json` (C2 keeps, C1 moves — both
  flagged); `appliedProposal` sets status `applied` **regardless of `run.passed`** — C1's
  "marked applied even when the iteration fails is faithfulness, not oversight" is verified.
  Old CLI `validationSteps` = 5 checkers; repo now has 6 (`check_vocabulary` added) — C1's
  claim verified. Old CLI re-ran `--final` on pass (`collectFinal`) — C2's deviation note
  verified.
- **Repair machinery:** `_snapshot`/`_restore` private (repair.py:296,305), `_FAMILIES` =
  the 5 families, no test references (C1/C3 rename safe). `_require_sparql_payload`
  (repair.py:230) requires query_id + sparql. Candidate-then-write ordering in
  `_apply_artifact` (repair.py:252) as C1 claims. `run_repair` is state-coupled three ways
  (REPAIRING guard, ledger via retry.context, terminal transition) — C2's rationale accurate.
- **Validation:** `run_validation_cycle` mixes guard + checkers + transition via
  `_cycle_outcome` (validation.py:66–100) — the extraction all three propose is feasible;
  `_collect` extraction is behavior-identical. `collect_validation.py --final` writes
  `validation/final/validation.json` only when passed (lines 49–50).
- **Surfaces/protocol:** `SurfaceKind` StrEnum over a plain String column (models.py:34,87)
  — one line, no migration. `A2uiSurface.items` nullable JSON (models.py:91). `_claim`
  AWAITING_INPUT→ANSWERED with 409 (action_service.py:161–169); Action-row idempotence
  (54–56); review-gate shape `_apply_review → _write_back → _finish` (124–130); `ActionInvalid`
  = 422 (231). `request_approval` and `generate_report` guard state in the closure
  (tools.py:131–133, 182–183) — C2's precedent claim verified; `request_human_review` has
  no guard (matches grounding). Converter raises without `surface_id` on
  `awaiting_user_input` (converter.py:22–26) — C2's pause rides the protocol unchanged.
- **Seams:** `PERSIST_WRITERS["sparql_files"]` exists (stage_runner.py:108–117, C3's reuse
  valid); `stage_agents._declared_skills` + `run_stage_agent` exist and inline the
  `minimal-repair` skill from run-assistant.md frontmatter (C1's claim verified);
  `extract_reply.py`, `check_references.py`, `apply_repair.py`, `validate_artifact.py`,
  `check_provenance.py`, `check_vocabulary.py`, `OMOIKANE_ROOT`, `write_atomic`, `ScriptResult`,
  `StubChild`, `build_run` all exist. `AGENTTOOL_SURFACE` pin exists and is asserted
  (test_agenttool_flow.py:30,78). `run-assistant.md` carries the
  propose→confirm→apply rule — C3's "stale wording" open question is real.
- **C2's race claim:** "one card per run ⇒ proposal numbering never races" — refuted as
  stated (TOCTOU between the `_awaiting_for` pre-check and the publish/numbering; see graft
  3). C3's lock is the fix; C1 shares the race silently.