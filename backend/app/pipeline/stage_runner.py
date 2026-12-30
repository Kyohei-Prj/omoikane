"""The generic stage runner: one implementation, driven by STAGE_TABLE.

Each stage executes the runbook §4 protocol — capture reply, extract, schema gate,
stage gates, post-step, transition — through the subprocess boundary. State changes go
only through ``transition.py``; this module never imports ``scripts`` and never mutates
the manifest directly.
"""

import json
from pathlib import Path
from typing import Awaitable, Callable

from app.pipeline.children import ChildRunner
from app.pipeline.scripts import OMOIKANE_ROOT, ScriptResult, run_script, write_atomic
from app.pipeline.stages import STAGE_TABLE, StageDef

PromptReader = Callable[[Path], dict[str, str]]


def _manifest(run_dir: Path) -> dict:
    return json.loads((run_dir / "manifest.json").read_text(encoding="utf-8"))


def _read_prompt(root: Path, spec: StageDef) -> str:
    return (root / ".pi" / "prompts" / f"{spec.prompt}.md").read_text(encoding="utf-8")


def _packet(root: Path, run_dir: Path, spec: StageDef) -> str:
    fields = INPUT_BUILDERS[spec.stage](run_dir)
    inline = "".join(f"\n\n{name}:\n{value}" for name, value in fields.items())
    return _read_prompt(root, spec) + inline


INPUT_BUILDERS: dict[str, PromptReader] = {
    "extract_rules": lambda run_dir: {
        "source_text": (run_dir / "source-normalized.txt").read_text(encoding="utf-8")},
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


def _write_json(run_dir: Path, rel: str, payload: dict) -> Path:
    path = run_dir / rel
    write_atomic(path, json.dumps(payload, ensure_ascii=False, indent=2) + "\n")
    return path


PERSIST_WRITERS: dict[str, Callable[[Path, dict], Path]] = {
    "rules_json": lambda run_dir, payload: _write_json(
        run_dir, "rules/rules.json", payload["rules"]),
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


GATES: dict[str, Callable[[Path, Path], Awaitable[ScriptResult]]] = {}


async def _post(run_dir: Path, spec: StageDef, root: Path) -> None:
    if spec.post:
        await POST_STEPS[spec.post](run_dir, root)


POST_STEPS: dict[str, Callable[[Path, Path], Awaitable[None]]] = {
    "review_triage": lambda run_dir, root: run_script(
        "review_triage.py", str(run_dir), run_dir=run_dir,
        log_name="review-triage.txt", root=root),
}


async def _transition(run_dir: Path, spec: StageDef, root: Path) -> str:
    result = await run_script("state/transition.py", spec.on_success.verb, str(run_dir),
                              run_dir=run_dir, log_name=f"transition-{spec.on_success.verb}.txt",
                              root=root)
    if not result.ok:
        raise RuntimeError(f"transition {spec.on_success.verb} failed: {result.stderr.strip()}")
    return _manifest(run_dir)["status"]


async def _route_gate_failure(run_dir: Path, spec: StageDef, gate, root: Path) -> dict:
    if spec.on_gate_failure != "report":
        raise NotImplementedError(f"{spec.on_gate_failure} routing lands with the repair unit")
    name, result = gate
    return {"status": "gate_failed", "stage": spec.stage, "gate": name,
            "detail": (result.stderr or result.stdout).strip()[:400],
            "state": spec.expect_state}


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
    gate = await _first_gate_failure(run_dir, spec, root)
    if gate:
        return await _route_gate_failure(run_dir, spec, gate, root)
    await _post(run_dir, spec, root)
    new_state = await _transition(run_dir, spec, root)
    return {"status": "stage_complete", "stage": stage_name, "state": new_state,
            "detail": _detail(spec, payload)}


def _detail(spec: StageDef, payload: dict) -> str:
    first = payload.get(spec.reply_keys[0], []) if spec.reply_keys else []
    count = len(first) if isinstance(first, list) else 0
    return f"{spec.persist}: {count} items" if count else spec.persist