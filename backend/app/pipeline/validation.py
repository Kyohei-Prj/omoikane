import json
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from app.pipeline.children import ChildRunner
from app.pipeline.diagnosis import DiagnosisError, write_diagnosis
from app.pipeline.failures import compact, routes_to_human
from app.pipeline.scripts import OMOIKANE_ROOT, ScriptResult, run_script, transition, write_atomic


@dataclass(frozen=True)
class _Checker:
    script: str
    name: str
    args: Callable[[Path, int, Path, str], tuple]


def _args_iteration(run_dir: Path, iteration: int, iter_dir: Path, name: str) -> tuple:
    return (str(run_dir), str(iteration))


def _args_ttl(run_dir: Path, iteration: int, iter_dir: Path, name: str) -> tuple:
    return (str(run_dir / "ontology" / "ontology.ttl"), "--json", str(iter_dir / f"{name}.json"))


def _args_run(run_dir: Path, iteration: int, iter_dir: Path, name: str) -> tuple:
    return (str(run_dir), "--json", str(iter_dir / f"{name}.json"))


_CHECKERS = (
    _Checker("rdf/validate_shacl.py", "shacl", _args_iteration),
    _Checker("rdf/execute_sparql.py", "sparql", _args_iteration),
    _Checker("rdf/parse_turtle.py", "parse-turtle", _args_ttl),
    _Checker("rdf/check_sparql.py", "check-sparql", _args_run),
    _Checker("check_provenance.py", "check-provenance", _args_run),
    _Checker("rdf/check_vocabulary.py", "check-vocabulary", _args_run),
)


def next_iteration(run_dir: Path) -> int:
    root = run_dir / "validation"
    numbers = [int(path.name.split("-")[1]) for path in root.glob("iteration-*") if path.is_dir()]
    return max(numbers, default=0) + 1


def _manifest(run_dir: Path) -> dict:
    return json.loads((run_dir / "manifest.json").read_text(encoding="utf-8"))


def _iteration_dir(run_dir: Path, iteration: int) -> Path:
    return run_dir / "validation" / f"iteration-{iteration:02d}"


def _text(run_dir: Path, rel: str) -> str:
    return (run_dir / rel).read_text(encoding="utf-8")


def _state_mismatch(run_dir: Path, expected: str) -> dict | None:
    manifest = _manifest(run_dir)
    if manifest["status"] == expected:
        return None
    return {"status": "state_mismatch", "expected": expected, "actual": manifest["status"]}


async def run_validation_cycle(run_dir: Path, *, root: Path = OMOIKANE_ROOT) -> dict:
    mismatch = _state_mismatch(run_dir, "VALIDATING")
    if mismatch:
        return mismatch
    iteration, passed = await run_validation_iteration(run_dir, root=root)
    return await _cycle_outcome(run_dir, iteration, passed, root)


async def run_validation_iteration(run_dir: Path, *,
                                   root: Path = OMOIKANE_ROOT) -> tuple[int, bool]:
    """No state guard and no transition: the caller owns the state."""
    iteration = next_iteration(run_dir)
    results = await _run_checkers(run_dir, iteration, root)
    all_ok = all(result.ok for result in results)
    collected = await run_script("reporting/collect_validation.py", str(run_dir), str(iteration),
                                 *("--final",) if all_ok else (), run_dir=run_dir,
                                 log_name="collect-validation.txt", root=root)
    return iteration, all_ok and collected.ok


async def _run_checkers(run_dir: Path, iteration: int, root: Path) -> list[ScriptResult]:
    _iteration_dir(run_dir, iteration).mkdir(parents=True, exist_ok=True)
    return [await _run_checker(checker, run_dir, iteration, root) for checker in _CHECKERS]


async def _run_checker(checker: _Checker, run_dir: Path, iteration: int, root: Path) -> ScriptResult:
    iter_dir = _iteration_dir(run_dir, iteration)
    args = checker.args(run_dir, iteration, iter_dir, checker.name)
    return await run_script(checker.script, *args, run_dir=run_dir,
                            log_name=f"checker-{checker.name}.txt", root=root)


async def _cycle_outcome(run_dir: Path, iteration: int, passed: bool,
                         root: Path) -> dict:
    if passed:
        state = await transition(run_dir, "stage_complete", root=root)
        return {"status": "completed", "state": state, "iteration": iteration,
                "detail": f"iteration {iteration:02d}: all validators PASSED"}
    return {"status": "validation_failed", "state": "VALIDATING", "iteration": iteration,
            "detail": _failure_detail(run_dir, iteration),
            "failures": _failed_results(run_dir, iteration)}


def _report(run_dir: Path, iteration: int) -> dict:
    path = _iteration_dir(run_dir, iteration) / "validation.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}


def _failed_results(run_dir: Path, iteration: int) -> list[dict]:
    entries = _report(run_dir, iteration).get("results", [])
    failed = [entry for entry in entries if entry.get("status") in ("FAILED", "ERROR")]
    return [{"validator": entry["validator"], "target": entry.get("target_id"),
             "failure_type": entry.get("failure_type")} for entry in failed[:5]]


def _failure_detail(run_dir: Path, iteration: int) -> str:
    failed = _failed_results(run_dir, iteration)
    summary = "; ".join(f"{item['validator']}:{item['failure_type']}" for item in failed)
    return summary or "checkers failed without a collected report"


async def diagnose_validation_failure(run_dir: Path, run_child: ChildRunner, *,
                                      root: Path = OMOIKANE_ROOT) -> dict:
    mismatch = _state_mismatch(run_dir, "VALIDATING")
    if mismatch:
        return mismatch
    iteration = next_iteration(run_dir) - 1
    if iteration < 1:
        return {"status": "contract_failed", "state": "VALIDATING",
                "detail": "no validation iteration has run"}
    return await _diagnose(run_dir, run_child, iteration, root)


async def _diagnose(run_dir: Path, run_child: ChildRunner, iteration: int,
                    root: Path) -> dict:
    failures, error = await _extract_failures(run_dir, run_child, iteration, root)
    if error:
        return {"status": "contract_failed", "state": "VALIDATING", "detail": error}
    if not failures:
        return {"status": "contract_failed", "state": "VALIDATING",
                "detail": "validation-analyst returned no failures"}
    ledger_path = _iteration_dir(run_dir, iteration) / "diagnosis.json"
    try:
        await write_diagnosis(ledger_path, failures, run_dir=run_dir, root=root, tag="diagnosis")
    except DiagnosisError as exc:
        return {"status": "contract_failed", "state": "VALIDATING", "detail": str(exc)}
    return await _route_diagnosis(run_dir, failures, ledger_path, root)


async def _extract_failures(run_dir: Path, run_child: ChildRunner,
                            iteration: int, root: Path) -> tuple[list, str]:
    packet = _diagnose_packet(run_dir, iteration, root)
    reply_path = _save_reply(run_dir, await run_child("validation-analyst", packet))
    result = await run_script("extract_reply.py", "failures", str(reply_path),
                              run_dir=run_dir, log_name="extract-failures.txt", root=root)
    return _decoded(result)


def _decoded(result: ScriptResult) -> tuple[list, str]:
    if not result.ok:
        return [], (result.stderr or result.stdout).strip()[:400] or "extract failures failed"
    return json.loads(result.stdout), ""


def _save_reply(run_dir: Path, reply: str) -> Path:
    path = run_dir / "logs" / "agent-reply-diagnose.txt"
    write_atomic(path, reply)
    return path


def _diagnose_packet(run_dir: Path, iteration: int, root: Path) -> str:
    prompt = (root / ".pi" / "prompts" / "analyze-errors.md").read_text(encoding="utf-8")
    report = _report(run_dir, iteration)
    fields = {"run_id": run_dir.name,
              "validation_report": json.dumps(report.get("results", []), ensure_ascii=False)}
    fields.update(_artifact_fields(run_dir))
    inline = "".join(f"\n\n{name}:\n{value}" for name, value in fields.items())
    return prompt + _failure_schema(root) + inline


def _failure_schema(root: Path) -> str:
    text = (root / "schemas" / "failure.schema.json").read_text(encoding="utf-8")
    return ("\n\nschemas/failure.schema.json (conform every failure item to this "
            "JSON Schema):\n" + text)


def _artifact_fields(run_dir: Path) -> dict:
    return {"rules": _text(run_dir, "rules/rules.json"),
            "cqs": _text(run_dir, "cqs/cqs.json"),
            "assertions": _text(run_dir, "ontology/assertions.json"),
            "ttl": _text(run_dir, "ontology/ontology.ttl"),
            "queries": _text(run_dir, "sparql/queries.json")}


async def _route_diagnosis(run_dir: Path, failures: list[dict],
                           ledger_path: Path, root: Path) -> dict:
    frozen = "ontology_freeze" in _manifest(run_dir)
    if routes_to_human(failures, frozen):
        state = await transition(run_dir, "needs_review", root=root)
    else:
        state = await transition(run_dir, "validation_failed",
                                 failures[0]["failure_id"], root=root)
    status = "needs_review" if state == "NEEDS_REVIEW" else "repairing"
    return {"status": status, "state": state, "failures": [compact(f) for f in failures],
            "ledger": str(ledger_path.relative_to(run_dir))}