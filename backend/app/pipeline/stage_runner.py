import json
from pathlib import Path
from typing import Awaitable, Callable

from app.pipeline import failures as failure_ledger
from app.pipeline.children import ChildRunner
from app.pipeline.diagnosis import DiagnosisError, write_diagnosis
from app.pipeline.scripts import OMOIKANE_ROOT, ScriptResult, run_script, transition, write_atomic
from app.pipeline.stages import GATE_FAILURE_VERB, STAGE_TABLE, StageDef
from app.pipeline.writers import canonicalize_axioms, renumber_findings, write_json, write_sparql

PromptReader = Callable[[Path], dict[str, str]]


def _manifest(run_dir: Path) -> dict:
    return json.loads((run_dir / "manifest.json").read_text(encoding="utf-8"))


def _text(run_dir: Path, rel: str) -> str:
    return (run_dir / rel).read_text(encoding="utf-8")


def _read_prompt(root: Path, spec: StageDef) -> str:
    return (root / ".pi" / "prompts" / f"{spec.prompt}.md").read_text(encoding="utf-8")


def _packet(root: Path, run_dir: Path, spec: StageDef) -> str:
    fields = INPUT_BUILDERS[spec.stage](run_dir)
    inline = "".join(f"\n\n{name}:\n{value}" for name, value in fields.items())
    return _read_prompt(root, spec) + _output_schema(root, spec) + inline


def _output_schema(root: Path, spec: StageDef) -> str:
    if spec.schema is None:
        return ""
    name = f"{spec.schema}.schema.json"
    text = (root / "schemas" / name).read_text(encoding="utf-8")
    return f"\n\nschemas/{name} (conform every item to this JSON Schema):\n{text}"


INPUT_BUILDERS: dict[str, PromptReader] = {
    "extract_rules": lambda run_dir: {"source_text": _text(run_dir, "source-normalized.txt")},
    "generate_cq": lambda run_dir: {"rules": _text(run_dir, "rules/rules.json")},
    "define_terms": lambda run_dir: {
        "source_text": _text(run_dir, "source-normalized.txt"),
        "rules": _text(run_dir, "rules/rules.json"),
        "cqs": _text(run_dir, "cqs/cqs.json")},
    "design_ontology": lambda run_dir: {
        "rules": _text(run_dir, "rules/rules.json"),
        "cqs": _text(run_dir, "cqs/cqs.json"),
        "glossary": _text(run_dir, "terminology/glossary.json")},
    "audit_fidelity": lambda run_dir: {
        "run_id": run_dir.name,
        "rules": _text(run_dir, "rules/rules.json"),
        "source_text": _text(run_dir, "source-normalized.txt"),
        "assertions": _text(run_dir, "ontology/assertions.json"),
        "ontology_ttl": _text(run_dir, "ontology/ontology.ttl")},
    "generate_sparql": lambda run_dir: {
        "cqs": _text(run_dir, "cqs/cqs.json"),
        "ontology_ttl": _text(run_dir, "ontology/ontology.ttl")},
}


async def _capture_reply(run_dir: Path, spec: StageDef, run_child: ChildRunner,
                         root: Path) -> Path:
    packet = _packet(root, run_dir, spec)
    reply = await run_child(spec.agent, packet)
    reply_path = run_dir / "logs" / f"agent-reply-{spec.stage}.txt"
    write_atomic(reply_path, reply)
    return reply_path


async def _extract(run_dir: Path, spec: StageDef, reply_path: Path,
                   root: Path) -> tuple[dict, str | None]:
    payload: dict = {}
    for key in spec.reply_keys:
        result = await run_script("extract_reply.py", key, str(reply_path),
                                  run_dir=run_dir, log_name=f"extract-{spec.stage}-{key}.txt",
                                  root=root)
        if not result.ok:
            return {}, result.stderr.strip() or f"extract key {key} failed"
        payload[key] = json.loads(result.stdout)
    return payload, None


def _persist(run_dir: Path, spec: StageDef, payload: dict) -> Path:
    return PERSIST_WRITERS[spec.persist](run_dir, payload)


def _write_assertions_and_ttl(run_dir: Path, payload: dict) -> Path:
    payload["assertions"] = canonicalize_axioms(payload["assertions"])
    write_json(run_dir / "ontology" / "assertions.json", payload["assertions"])
    write_atomic(run_dir / "ontology" / "ontology.ttl", payload["ttl"])
    return run_dir / "ontology" / "assertions.json"


def _write_fidelity(run_dir: Path, payload: dict) -> Path:
    renumber_findings(run_dir, payload["findings"])
    return write_json(run_dir / "fidelity" / "fidelity.json", payload)


def _write_sparql_files(run_dir: Path, payload: dict) -> Path:
    write_sparql(run_dir, payload["queries"])
    write_json(run_dir / "logs" / "excluded-cqs.txt", payload["excluded_cqs"])
    return run_dir / "sparql" / "queries.json"


PERSIST_WRITERS: dict[str, Callable[[Path, dict], Path]] = {
    "rules_json": lambda run_dir, payload: write_json(
        run_dir / "rules" / "rules.json", payload["rules"]),
    "cqs_json": lambda run_dir, payload: write_json(
        run_dir / "cqs" / "cqs.json", payload["cqs"]),
    "glossary_json": lambda run_dir, payload: write_json(
        run_dir / "terminology" / "glossary.json", payload["glossary"]),
    "assertions_and_ttl": _write_assertions_and_ttl,
    "fidelity_json": _write_fidelity,
    "sparql_files": _write_sparql_files,
}


async def _schema_ok(run_dir: Path, spec: StageDef, artifact: Path, root: Path) -> bool:
    if spec.schema is None:
        return True
    schema = root / "schemas" / f"{spec.schema}.schema.json"
    result = await run_script("validate_artifact.py", str(schema), str(artifact),
                              run_dir=run_dir, log_name=f"validate-{spec.stage}.txt", root=root)
    return result.ok


async def _first_gate_failure(run_dir: Path, spec: StageDef, root: Path):
    for gate in spec.gates:
        result = await GATES[gate](run_dir, root)
        if not result.ok:
            return gate, result
    return None


async def _gate(run_dir: Path, root: Path, script: str, log: str, *args: str) -> ScriptResult:
    return await run_script(script, *args, run_dir=run_dir, log_name=f"gate-{log}.txt", root=root)


GATES: dict[str, Callable[[Path, Path], Awaitable[ScriptResult]]] = {
    "references": lambda run_dir, root: _gate(run_dir, root, "check_references.py",
                                              "references", str(run_dir)),
    "provenance": lambda run_dir, root: _gate(run_dir, root, "check_provenance.py",
                                              "provenance", str(run_dir)),
    "parse_turtle": lambda run_dir, root: _gate(run_dir, root, "rdf/parse_turtle.py",
                                                "parse-turtle",
                                                str(run_dir / "ontology" / "ontology.ttl")),
    "vocabulary": lambda run_dir, root: _gate(run_dir, root, "rdf/check_vocabulary.py",
                                              "vocabulary", str(run_dir)),
    "check_sparql": lambda run_dir, root: _gate(run_dir, root, "rdf/check_sparql.py",
                                                "check-sparql", str(run_dir)),
}


async def _post(run_dir: Path, spec: StageDef, root: Path) -> None:
    if spec.post:
        await POST_STEPS[spec.post](run_dir, root)


POST_STEPS: dict[str, Callable[[Path, Path], Awaitable[None]]] = {
    "review_triage": lambda run_dir, root: run_script(
        "review_triage.py", str(run_dir), run_dir=run_dir,
        log_name="review-triage.txt", root=root),
}


async def _route_gate_failure(run_dir: Path, spec: StageDef, gate, root: Path) -> dict:
    if spec.on_gate_failure == "report":
        return _gate_failed_report(spec, gate)
    if spec.on_gate_failure != "design_repair":
        raise NotImplementedError(f"{spec.on_gate_failure} gate routing is not implemented")
    name, result = gate
    return await _route_design_failure(run_dir, spec, name, result, root)


def _gate_failed_report(spec: StageDef, gate) -> dict:
    name, result = gate
    return {"status": "gate_failed", "stage": spec.stage, "gate": name,
            "detail": (result.stderr or result.stdout).strip()[:400],
            "state": spec.expect_state}


async def _route_design_failure(run_dir: Path, spec: StageDef, gate_name: str,
                                result: ScriptResult, root: Path) -> dict:
    failure = _synthesize_failure(gate_name, result)
    ledger_path = _design_ledger_path(run_dir)
    try:
        await write_diagnosis(ledger_path, [failure], run_dir=run_dir, root=root,
                              tag="design-repair")
    except DiagnosisError as exc:
        return _contract_failure(spec, str(exc))
    state = await transition(run_dir, GATE_FAILURE_VERB["design_repair"],
                             failure["failure_id"], root=root)
    return _repairing(state, [failure], run_dir, ledger_path)


def _synthesize_failure(gate_name: str, result: ScriptResult) -> dict:
    excerpt = (result.stderr or result.stdout).strip()[:400]
    return {
        "failure_id": f"GATE-{gate_name}",
        "failure_type": "STRUCTURE_CONSTRAINT_VIOLATION",
        "root_cause": {"category": "ONTOLOGY_ISSUE", "confidence": 1.0,
                       "reason": f"{gate_name} gate failed on the designed ontology"},
        "affected_artifact": {"type": "ONTOLOGY_TTL", "id": "ontology.ttl",
                              "file": "ontology/ontology.ttl"},
        "evidence": [excerpt],
        "repair": {"agent": "ontology-engineer", "scope": "DEPENDENCY_CHAIN",
                   "target": "ontology.ttl", "change_type": "PATCH",
                   "instruction": f"{gate_name} gate output:\n{excerpt}",
                   "invariants": _REPAIR_INVARIANTS},
        "regression_tests": ["parse_turtle", "check_provenance", "check_repair_diff"],
    }


_REPAIR_INVARIANTS = ["対象外の公理・ルール・CQ のIDと意味を維持する",
                      "Evidence と derived_from の対応を維持する",
                      "成果物全体の再生成はしない（patch 単位のみ）"]


def _design_ledger_path(run_dir: Path) -> Path:
    number = _next_round(run_dir / "validation", "design-repair")
    return run_dir / "validation" / f"design-repair-{number:02d}" / "diagnosis.json"


def _next_round(parent: Path, prefix: str) -> int:
    numbers = [int(path.name.removeprefix(f"{prefix}-"))
               for path in parent.glob(f"{prefix}-*") if path.is_dir()]
    return max(numbers, default=0) + 1


async def _route_audit_failure(run_dir: Path, root: Path) -> dict:
    ledger_path, error = await _triage(run_dir, root)
    if error:
        return _contract_failure(STAGE_TABLE["audit_fidelity"], error)
    failures = failure_ledger.load_failures(ledger_path)
    return await _route_triaged(run_dir, failures, ledger_path, root)


async def _triage(run_dir: Path, root: Path) -> tuple[Path | None, str]:
    number = _manifest(run_dir)["retry"].get("audit_attempts", 0) + 1
    path = run_dir / "fidelity" / f"repair-{number:02d}" / "failures.json"
    result = await run_script("triage_fidelity.py", str(run_dir), f"{number:02d}",
                              run_dir=run_dir, log_name="triage-fidelity.txt", root=root)
    if result.ok:
        return path, ""
    return None, (result.stderr or result.stdout).strip()[:400]


async def _route_triaged(run_dir: Path, failures: list[dict],
                         ledger_path: Path, root: Path) -> dict:
    if not failures or any(f["repair"]["agent"] == "human" for f in failures):
        state = await transition(run_dir, "needs_review", root=root)
    else:
        state = await transition(run_dir, GATE_FAILURE_VERB["audit_route"],
                                 failures[0]["failure_id"], root=root)
    return _repairing(state, failures, run_dir, ledger_path)


def _repairing(state: str, failures: list[dict], run_dir: Path, ledger_path: Path) -> dict:
    status = "needs_review" if state == "NEEDS_REVIEW" else "repairing"
    return {"status": status, "state": state,
            "failures": [failure_ledger.compact(f) for f in failures],
            "ledger": str(ledger_path.relative_to(run_dir))}


def _contract_failure(spec: StageDef, detail: str) -> dict:
    return {"status": "contract_failed", "stage": spec.stage, "detail": detail[:400],
            "state": spec.expect_state}


def _mismatch(manifest: dict, spec: StageDef) -> dict:
    return {"status": "state_mismatch", "expected": spec.expect_state,
            "actual": manifest["status"], "stage": spec.stage}


async def run_stage(run_dir: Path, stage_name: str, run_child: ChildRunner,
                    *, root: Path = OMOIKANE_ROOT) -> dict:
    spec = STAGE_TABLE[stage_name]
    manifest = _manifest(run_dir)
    if manifest["status"] != spec.expect_state:
        return _mismatch(manifest, spec)
    reply_path = await _capture_reply(run_dir, spec, run_child, root)
    payload, error = await _extract(run_dir, spec, reply_path, root)
    if error:
        return _contract_failure(spec, error)
    artifact = _persist(run_dir, spec, payload)
    if not await _schema_ok(run_dir, spec, artifact, root):
        return _contract_failure(spec, "schema validation failed")
    if spec.on_gate_failure == "audit_route" and not payload.get("passed"):
        return await _route_audit_failure(run_dir, root)
    gate = await _first_gate_failure(run_dir, spec, root)
    if gate:
        return await _route_gate_failure(run_dir, spec, gate, root)
    await _post(run_dir, spec, root)
    new_state = await transition(run_dir, spec.on_success.verb, root=root)
    return {"status": "stage_complete", "stage": stage_name, "state": new_state,
            "detail": _detail(spec, payload)}


def _detail(spec: StageDef, payload: dict) -> str:
    first = payload.get(spec.reply_keys[0], []) if spec.reply_keys else []
    count = len(first) if isinstance(first, list) else 0
    return f"{spec.persist}: {count} items" if count else spec.persist