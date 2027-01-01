# Synthesis note — post-COMPLETED manipulation path

Base: **Candidate 2** (structured surface-gated confirm). Judge: three-way tie 16/16/16;
tie-break on confirm safety. Judge verdict: /tmp/opencode/arena-manipulation/judge.md.
The lead reading initially leaned Candidate 3 (smallest surface, strongest gate discipline,
in-run execution); the judge's verdict plus three verified facts flipped it:

1. The lead's main objection to C2 — tens of seconds of validation latency inside the
   action transaction — was measured and dissolved: the six checkers + collect take
   ~1.6-3s on a real COMPLETED run (timing on RUN-20261231-002, 2027-01-01).
2. C3's run-chat.md edit is incomplete: check_sparql.py `_REQUIRED_KEYS` demands
   `cq_id` alongside `query_id`; C3's edit drops cq_id and the queries target would
   fail in production. C2's edit (both ids) is the correct one. (Judge-verified,
   lead re-verified against scripts/rdf/check_sparql.py:11.)
3. `.pi/agents/run-assistant.md` is a living contract that prescribes
   propose->confirm->apply ("修正は必ず提案として返し、Orchestrator とユーザーの確認
   （propose→confirm->apply）を挟む"). C3's "the instruction IS the confirm" overrides
   it; C2 honours it with the repo's own code-only decision pattern (the review gate).

C3's "dropped queries are invisible to every checker" was also corrected: check_sparql's
`_coverage_errors` catches drops. The id-set check survives on a corrected rationale
(fail-fast before write; a second query for the same CQ passes check_sparql and needs
the id-set bound).

## Grafts adopted

- G1 (C3): `check_repair_diff.py` minimality gate for every target, with C3's
  synthesized diagnosis shape (ARTIFACT scope; one failure per patched axiom id for
  ontology; `{"failures": [...]}` batch). C2 already snapshots post/, so it drops in.
  This is the gate the repair path uses; the old CLI never had it.
- G2 (C3): pre-write query checks — query_id-set equality (fail-fast; same-CQ
  duplicate bound, corrected rationale) and per-entry query_id/cq_id/sparql field
  check, before any write.
- G3 (C3): the validation iteration is a gate, not a report. Iteration failure
  restores the five families and settles the proposal `failed`. `--final` on a
  passing iteration so `validation/final/validation.json` always describes the
  current artifacts (the consistent-story invariant; C2's record-not-restore and
  no---final choices leave final/ stale after a successful apply).
- G4 (C1): repair.py's `_snapshot`/`_restore` renamed public and imported instead of
  C2's ~15 duplicated lines. Keep C2's `_snapshot_once` wrapper semantics for pre/
  (a crashed attempt's snapshot must not be re-taken over modified artifacts).
- G5 (C1): per-key `extract_reply.py` reply parsing (the repair.py pattern) replacing
  C2's in-process first-object scan. kind, then the branch fields, one script call
  each, teed to logs.
- G6 (C3): per-run-dir asyncio lock around the propose operation (judge flagged C2's
  "numbering never races" invariant as TOCTOU-wrong under concurrent AgentRuns; the
  lock is cheap defense-in-depth).

## Rejected (with reasons)

- C1's two-tool chat-native confirm: prompt-dependent in both halves (don't-apply-yet
  and confirm-to-id mapping); dominated by C2's code-only decision and C3's structural
  bounds. Its graft-worthy pieces (G4, G5) are folded in.
- C3's one-tool no-confirm base: overrides the living .pi propose->confirm->apply
  contract; the lead's factual grounds for preferring it dissolved under verification
  (see above). Its gate discipline survives as G1-G3, G6.
- C3's run-chat.md edit dropping cq_id: refuted by check_sparql.py _REQUIRED_KEYS.
- C2's in-process reply scan: G5 replaces it (repair.py proves the script pattern).
- C2's duplicated snapshot/restore: G4 replaces it (single source of truth).
- C2's validation record-not-restore + no---final: G3 replaces them (a COMPLETED run
  whose final/ validation contradicts its artifacts is the silent inconsistency the
  state-machine explorer flagged; restore keeps the run dir telling one true story).
- C2's NEEDS_REVIEW exclusion: kept (deliberate tightening; NEEDS_REVIEW owns the
  escalation shape and has no exit verb; the goal is post-COMPLETED).

## Design contract for implementation (C2 base + grafts)

Surface: one tool `propose_revision(instruction)` on the agenttool flow only.
COMPLETED-only guard in the closure. Child via ChildRunner seam (run-assistant,
run-chat.md packet with recent_chat kept). Per-key extract_reply parsing. Answer ->
`{"status": "answered", "text": ...}`. Revise -> PROP-NNN pending proposal +
messages.jsonl entries + A2uiSurface(kind=MANIPULATION, items=[{"proposal_id": ...}],
apply/reject options, compiled by the existing CHOICE compiler) -> awaiting_user_input.

Card decision: action_service gains one kind branch; validate_choice (reused) +
single-decision check + _claim + manipulation.apply_proposal inside the claim
transaction; ProposalError -> ActionInvalid (422, claim rolls back); gate/validation
failure -> restore + failed status + summary (no raise); resume text begins
"Proposal PROP-".

Apply: _snapshot_once pre/ -> applier table (rules/cqs/glossary replace with
candidate-then-write + schema gate + check_references; ontology canonicalized patch
-> apply_repair.py -> parse_turtle -> check_provenance; queries pre-write field +
id-set checks -> write_sparql + parse_turtle + check_sparql) -> post/ snapshot ->
check_repair_diff (G1) -> validation iteration (G3: failure restores; pass collects
with --final) -> terminal proposal record.

Edits: models.py +1 (SurfaceKind.MANIPULATION); validation.py +run_validation_iteration
(no guard, no transition); repair.py rename-only; tools.py closure + surface publish;
agenttool.py surface entry + prompt rules; action_service.py branch; run-chat.md one
line (queries contract names query_id AND cq_id); frontend SurfaceState kind union
widened (3 lines, honest follow-up); AGENTTOOL_SURFACE pin += propose_revision.

Untouched: compiler.py, validator.py, converter.py, run_service.py, review.py,
stage_runner.py, writers.py, all scripts/, STAGE_TABLE, the state machine, the
runbook flow, every other test.

Success criteria: cd backend && uv run pytest -> 145 existing (one pin line widened)
+ new tests green; root uv run pytest -> 206 green; app imports; manifest status
never written by the manipulation path (grep-checkable: no transition import in
manipulation.py).