"""Ungated operations for the flexible orchestrator flow.

Preconditions are artifact existence, not manifest state. Failures come back as data
for the orchestrator to judge, and the manifest is only a progress record written
through record_state.py. Nothing here transitions a RunMachine."""

import json
from pathlib import Path

from app.pipeline import repair, stage_runner, validation
from app.pipeline.children import ChildRunner
from app.pipeline.diagnosis import DiagnosisError, write_diagnosis
from app.pipeline.failures import compact, load_failures
from app.pipeline.scripts import OMOIKANE_ROOT, record_state, run_script
from app.pipeline.stages import STAGE_TABLE, StageDef


def _manifest(run_dir: Path) -> dict:
    return json.loads((run_dir / "manifest.json").read_text(encoding="utf-8"))


async def run_stage(run_dir: Path, stage_name: str, run_child: ChildRunner, *,
                    root: Path = OMOIKANE_ROOT) -> dict:
    spec = STAGE_TABLE[stage_name]
    try:
        reply_path = await stage_runner._capture_reply(run_dir, spec, run_child, root)
    except FileNotFoundError as exc:
        return {"status": "missing_inputs", "stage": stage_name, "detail": str(exc)[:200]}
    return await _settle_stage(run_dir, spec, reply_path, root)


async def _settle_stage(run_dir: Path, spec: StageDef, reply_path: Path,
                        root: Path) -> dict:
    payload, error = await stage_runner._extract(run_dir, spec, reply_path, root)
    if error:
        return stage_runner._contract_failure(spec, error)
    artifact = stage_runner._persist(run_dir, spec, payload)
    if not await stage_runner._schema_ok(run_dir, spec, artifact, root):
        return stage_runner._contract_failure(spec, "schema validation failed")
    return await _after_contract(run_dir, spec, payload, root)


async def _after_contract(run_dir: Path, spec: StageDef, payload: dict,
                          root: Path) -> dict:
    failure = await _audit_or_gate_failure(run_dir, spec, payload, root)
    if failure is not None:
        return failure
    return await _stage_done(run_dir, spec, payload, root)


async def _audit_or_gate_failure(run_dir: Path, spec: StageDef, payload: dict,
                                 root: Path) -> dict | None:
    if spec.on_gate_failure == "audit_route" and not payload.get("passed"):
        return await _audit_failed(run_dir, root)
    gate = await stage_runner._first_gate_failure(run_dir, spec, root)
    if gate is None:
        return None
    return await _gate_failed(run_dir, spec, gate, root)


async def _stage_done(run_dir: Path, spec: StageDef, payload: dict, root: Path) -> dict:
    await stage_runner._post(run_dir, spec, root)
    next_state = spec.on_success.expect_state
    state = await record_state(run_dir, next_state, spec.stage,
                               freeze=next_state == "GENERATING_SPARQL")
    return {"status": "stage_complete", "stage": spec.stage, "state": state,
            "detail": stage_runner._detail(spec, payload)}


async def _gate_failed(run_dir: Path, spec: StageDef, gate, root: Path) -> dict:
    name, result = gate
    if spec.on_gate_failure != "design_repair":
        return stage_runner._gate_failed_report(spec, gate)
    return await _design_gate_failed(run_dir, spec, name, result, root)


async def _design_gate_failed(run_dir: Path, spec: StageDef, gate_name: str, result,
                              root: Path) -> dict:
    failure = stage_runner._synthesize_failure(gate_name, result)
    ledger = stage_runner._design_ledger_path(run_dir)
    try:
        await write_diagnosis(ledger, [failure], run_dir=run_dir, root=root,
                              tag="design-repair")
    except DiagnosisError as exc:
        return {"status": "gate_failed", "stage": spec.stage, "gate": gate_name,
                "detail": str(exc)[:400]}
    return {"status": "gate_failed", "stage": spec.stage, "gate": gate_name,
            "ledger": str(ledger.relative_to(run_dir)), "failures": [compact(failure)],
            "detail": (result.stderr or result.stdout).strip()[:200]}


async def _audit_failed(run_dir: Path, root: Path) -> dict:
    number = stage_runner._next_round(run_dir / "fidelity", "repair")
    result = await run_script("triage_fidelity.py", str(run_dir), f"{number:02d}",
                              run_dir=run_dir, log_name="triage-fidelity.txt", root=root)
    if not result.ok:
        return {"status": "audit_failed",
                "detail": (result.stderr or result.stdout).strip()[:400]}
    ledger = run_dir / "fidelity" / f"repair-{number:02d}" / "failures.json"
    failures = load_failures(ledger)
    return {"status": "audit_failed", "failures": [compact(f) for f in failures],
            "ledger": str(ledger.relative_to(run_dir))}


async def run_validation(run_dir: Path, *, root: Path = OMOIKANE_ROOT) -> dict:
    iteration, passed = await validation.run_validation_iteration(run_dir, root=root)
    if not passed:
        return {"status": "validation_failed", "iteration": iteration,
                "detail": validation._failure_detail(run_dir, iteration),
                "failures": validation._failed_results(run_dir, iteration)}
    state = await record_state(run_dir, "COMPLETED", "completed")
    return {"status": "completed", "state": state, "iteration": iteration,
            "detail": f"iteration {iteration:02d}: all validators PASSED"}


async def diagnose(run_dir: Path, run_child: ChildRunner, *,
                   root: Path = OMOIKANE_ROOT) -> dict:
    iteration = validation.next_iteration(run_dir) - 1
    if iteration < 1:
        return {"status": "error", "detail": "no validation iteration has run"}
    failures, error = await validation._extract_failures(run_dir, run_child, iteration, root)
    if error or not failures:
        return {"status": "contract_failed",
                "detail": error or "validation-analyst returned no failures"}
    return await _write_ledger(run_dir, failures, iteration, root)


async def _write_ledger(run_dir: Path, failures: list, iteration: int,
                        root: Path) -> dict:
    ledger = validation._iteration_dir(run_dir, iteration) / "diagnosis.json"
    try:
        await write_diagnosis(ledger, failures, run_dir=run_dir, root=root, tag="diagnosis")
    except DiagnosisError as exc:
        return {"status": "contract_failed", "detail": str(exc)}
    return {"status": "diagnosed", "failures": [compact(f) for f in failures],
            "ledger": str(ledger.relative_to(run_dir))}


async def run_repair(run_dir: Path, ledger_rel: str, run_child: ChildRunner, *,
                     root: Path = OMOIKANE_ROOT) -> dict:
    ledger = _ledger_path(run_dir, ledger_rel)
    if ledger is None:
        return {"status": "error", "detail": f"no ledger under the run: {ledger_rel}"}
    failures, error = _load_failures(ledger)
    if error:
        return {"status": "error", "detail": error}
    return await _repair_failures(run_dir, ledger, failures, run_child, root)


def _load_failures(ledger: Path) -> tuple[list, str]:
    try:
        return load_failures(ledger), ""
    except (OSError, ValueError, KeyError) as exc:
        return [], str(exc)[:400]


def _ledger_path(run_dir: Path, rel: str) -> Path | None:
    path = (run_dir / rel).resolve()
    if not path.is_file() or not path.is_relative_to(run_dir.resolve()):
        return None
    return path


async def _repair_failures(run_dir: Path, ledger: Path, failures: list,
                           run_child: ChildRunner, root: Path) -> dict:
    blocked = repair._blocked(failures, "ontology_freeze" in _manifest(run_dir))
    if blocked:
        return await _blocked_to_review(run_dir, blocked, root)
    await record_state(run_dir, "REPAIRING", "repairing")
    return await _apply_repairs(run_dir, ledger, failures, run_child, root)


async def _blocked_to_review(run_dir: Path, blocked: list, root: Path) -> dict:
    if any(f["repair"]["agent"] == "orchestrator" for f in blocked):
        await run_script("check_provenance.py", str(run_dir), run_dir=run_dir,
                         log_name="isolate-evidence.txt", root=root)
    state = await record_state(run_dir, "NEEDS_REVIEW", "needs_review")
    return {"status": "needs_human", "state": state,
            "failures": [compact(f) for f in blocked]}


async def _apply_repairs(run_dir: Path, ledger: Path, failures: list,
                         run_child: ChildRunner, root: Path) -> dict:
    for failure in failures:
        outcome = await repair._repair_one(run_dir, ledger.parent, failure, run_child, root)
        if outcome["status"] != "repaired":
            return outcome
    state = await record_state(run_dir, _post_repair_status(ledger), "repair")
    return {"status": "repaired", "state": state,
            "detail": f"{len(failures)} repairs applied; diff gate OK"}


def _post_repair_status(ledger: Path) -> str:
    return "VALIDATING" if ledger.parent.name.startswith("iteration") else "AUDITING_FIDELITY"


async def escalate(run_dir: Path) -> dict:
    state = await record_state(run_dir, "NEEDS_REVIEW", "needs_review")
    return {"status": "needs_review", "state": state}