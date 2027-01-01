import json
import re
import shutil
from dataclasses import dataclass
from pathlib import Path

from app.pipeline import failures as failure_ledger
from app.pipeline.children import ChildRunner
from app.pipeline.scripts import OMOIKANE_ROOT, ScriptResult, run_script, transition, write_atomic
from app.pipeline.writers import canonicalize_axioms, write_json, write_sparql

_FAMILIES = ("rules", "cqs", "terminology", "ontology", "sparql")
_FRONTMATTER = re.compile(r"\A---\n.*?\n---\n", re.S)
_PATCH_KEYS = ("upsert_axioms", "remove_axiom_ids", "ttl")
_MISSING = object()


class _ContractError(RuntimeError):
    pass


class _GateError(RuntimeError):
    pass


@dataclass(frozen=True)
class ApplyPlan:
    patch: bool = False
    reply_key: str = ""
    schema: str = ""
    relpath: str = ""


_PLANS = {
    "AXIOM": ApplyPlan(patch=True),
    "ONTOLOGY_TTL": ApplyPlan(patch=True),
    "RULE": ApplyPlan(reply_key="rules", schema="rule", relpath="rules/rules.json"),
    "CQ": ApplyPlan(reply_key="cqs", schema="cq", relpath="cqs/cqs.json"),
    "GLOSSARY_TERM": ApplyPlan(reply_key="glossary", schema="glossary",
                               relpath="terminology/glossary.json"),
    "SPARQL_QUERY": ApplyPlan(reply_key="queries", relpath="sparql/queries.json"),
}


async def run_repair(run_dir: Path, run_child: ChildRunner, *,
                     root: Path = OMOIKANE_ROOT) -> dict:
    mismatch = _state_mismatch(run_dir)
    if mismatch:
        return mismatch
    try:
        failures = failure_ledger.load_failures(_find_ledger(run_dir))
    except (OSError, ValueError, KeyError) as exc:
        return {"status": "error", "state": "REPAIRING", "detail": str(exc)[:400]}
    return await _repair_round(run_dir, failures, run_child, root)


def _manifest(run_dir: Path) -> dict:
    return json.loads((run_dir / "manifest.json").read_text(encoding="utf-8"))


def _text(run_dir: Path, rel: str) -> str:
    return (run_dir / rel).read_text(encoding="utf-8")


def _state_mismatch(run_dir: Path) -> dict | None:
    manifest = _manifest(run_dir)
    if manifest["status"] == "REPAIRING":
        return None
    return {"status": "state_mismatch", "expected": "REPAIRING",
            "actual": manifest["status"]}


def _find_ledger(run_dir: Path) -> Path:
    context = _manifest(run_dir)["retry"].get("context")
    if context == "validation":
        return _latest_with(run_dir / "validation", "iteration-*", "diagnosis.json")
    if context == "audit":
        return _latest_with(run_dir / "fidelity", "repair-*", "failures.json")
    if context == "design":
        return _latest_with(run_dir / "validation", "design-repair-*", "diagnosis.json")
    raise ValueError(f"REPAIRING without a retry context: {context!r}")


def _latest_with(parent: Path, pattern: str, filename: str) -> Path:
    candidates = [path for path in parent.glob(pattern) if (path / filename).is_file()]
    if not candidates:
        raise FileNotFoundError(f"no {pattern} ledger with {filename} under {parent}")
    return max(candidates, key=lambda path: _trailing_number(path.name)) / filename


def _trailing_number(name: str) -> int:
    match = re.search(r"(\d+)$", name)
    return int(match.group(1)) if match else 0


async def _repair_round(run_dir: Path, failures: list[dict],
                        run_child: ChildRunner, root: Path) -> dict:
    blocked = _blocked(failures, "ontology_freeze" in _manifest(run_dir))
    if blocked:
        return await _route_blocked(run_dir, blocked, root)
    ledger_dir = _find_ledger(run_dir).parent
    for failure in failures:
        outcome = await _repair_one(run_dir, ledger_dir, failure, run_child, root)
        if outcome["status"] != "repaired":
            return outcome
    state = await transition(run_dir, "repair_complete", root=root)
    return {"status": "repaired", "state": state,
            "detail": f"{len(failures)} repairs applied; diff gate OK"}


def _blocked(failures: list[dict], frozen: bool) -> list[dict]:
    return [failure for failure in failures
            if failure_ledger.needs_human(failure, frozen)
            or failure["affected_artifact"]["type"] not in _PLANS]


async def _route_blocked(run_dir: Path, blocked: list[dict], root: Path) -> dict:
    if any(failure["repair"]["agent"] == "orchestrator" for failure in blocked):
        await run_script("check_provenance.py", str(run_dir), run_dir=run_dir,
                         log_name="isolate-evidence.txt", root=root)
    state = await transition(run_dir, "needs_review", root=root)
    return {"status": "needs_human", "state": state,
            "failures": [failure_ledger.compact(f) for f in blocked]}


async def _repair_one(run_dir: Path, ledger_dir: Path, failure: dict,
                      run_child: ChildRunner, root: Path) -> dict:
    work = ledger_dir / "repair" / failure["failure_id"]
    snapshot_families(run_dir, work / "pre")
    status, detail = await _attempt(run_dir, work, failure, None, False, run_child, root)
    if status == "repaired":
        return {"status": "repaired", "state": "REPAIRING",
                "detail": f"{failure['failure_id']} repaired; diff gate OK"}
    if status == "contract":
        return _outcome("contract_failed", detail)
    restore_families(run_dir, work / "pre")
    return await _bounce_back(run_dir, work, failure, detail, run_child, root)


async def _bounce_back(run_dir: Path, work: Path, failure: dict, rejected: str,
                       run_child: ChildRunner, root: Path) -> dict:
    status, detail = await _attempt(run_dir, work, failure, rejected, True, run_child, root)
    if status == "repaired":
        return {"status": "repaired", "state": "REPAIRING",
                "detail": f"{failure['failure_id']} repaired after one bounce-back"}
    restore_families(run_dir, work / "pre")
    name = "repair_gate_failed" if status == "gate" else "contract_failed"
    return _outcome(name, detail)


def _outcome(status: str, detail: str) -> dict:
    return {"status": status, "state": "REPAIRING", "detail": detail}


async def _attempt(run_dir: Path, work: Path, failure: dict, note: str | None, retry: bool,
                   run_child: ChildRunner, root: Path) -> tuple[str, str]:
    plan = _PLANS[failure["affected_artifact"]["type"]]
    try:
        payload = await _capture_payload(run_dir, work, failure, plan, note, retry,
                                         run_child, root)
        await _apply(run_dir, work, failure, plan, payload, root)
        await _gate(run_dir, work, failure, plan, root)
    except _ContractError as exc:
        return "contract", str(exc)[:400]
    except _GateError as exc:
        return "gate", str(exc)[:400]
    return "repaired", ""


async def _capture_payload(run_dir: Path, work: Path, failure: dict, plan: ApplyPlan,
                           note: str | None, retry: bool, run_child: ChildRunner,
                           root: Path) -> list | dict:
    agent = failure["repair"]["agent"]
    packet = _repair_packet(run_dir, failure, plan, note, root)
    reply = await run_child(agent, packet)
    reply_path = _save_reply(run_dir, failure, reply, retry)
    if plan.patch:
        return await _extract_patch(run_dir, reply_path, root)
    return await _extract_artifact(run_dir, plan, reply_path, root)


def _save_reply(run_dir: Path, failure: dict, reply: str, retry: bool) -> Path:
    suffix = "-retry" if retry else ""
    path = run_dir / "logs" / f"agent-reply-repair-{failure['failure_id']}{suffix}.txt"
    write_atomic(path, reply)
    return path


async def _extract_patch(run_dir: Path, reply_path: Path, root: Path) -> dict:
    patch = {}
    for key in _PATCH_KEYS:
        value = await _extract_optional(run_dir, key, reply_path, root)
        if value is not _MISSING:
            patch[key] = value
    if not patch:
        raise _ContractError("repair reply contains none of the patch keys")
    return patch


async def _extract_optional(run_dir: Path, key: str, reply_path: Path, root: Path):
    result = await run_script("extract_reply.py", key, str(reply_path), run_dir=run_dir,
                              log_name=f"extract-repair-{key}.txt", root=root)
    return json.loads(result.stdout) if result.ok else _MISSING


async def _extract_artifact(run_dir: Path, plan: ApplyPlan, reply_path: Path,
                            root: Path) -> list:
    result = await run_script("extract_reply.py", plan.reply_key, str(reply_path),
                              run_dir=run_dir, log_name=f"extract-repair-{plan.reply_key}.txt",
                              root=root)
    if not result.ok:
        raise _ContractError((result.stderr or result.stdout).strip()[:300])
    payload = json.loads(result.stdout)
    if not isinstance(payload, list):
        raise _ContractError(f"repair reply key {plan.reply_key} is not a list")
    return payload


async def _apply(run_dir: Path, work: Path, failure: dict, plan: ApplyPlan,
                 payload, root: Path) -> None:
    if plan.patch:
        await _apply_patch(run_dir, work, payload, root)
    elif plan.relpath == "sparql/queries.json":
        _require_sparql_payload(payload)
        write_sparql(run_dir, payload)
    else:
        await _apply_artifact(run_dir, work, plan, payload, root)


def _require_sparql_payload(payload: list) -> None:
    for query in payload:
        if not isinstance(query, dict) or not query.get("query_id") \
                or not isinstance(query.get("sparql"), str):
            raise _ContractError("every repaired query needs query_id and sparql text")


async def _apply_patch(run_dir: Path, work: Path, patch: dict, root: Path) -> None:
    patch = _canonical_upserts(patch)
    patch_path = work / "patch.json"
    write_json(patch_path, patch)
    result = await run_script("apply_repair.py", str(run_dir), str(patch_path),
                              run_dir=run_dir, log_name="apply-repair.txt", root=root)
    _must_ok(result, "apply_repair")


def _canonical_upserts(patch: dict) -> dict:
    if isinstance(patch.get("upsert_axioms"), list):
        patch["upsert_axioms"] = canonicalize_axioms(patch["upsert_axioms"])
    return patch


async def _apply_artifact(run_dir: Path, work: Path, plan: ApplyPlan,
                          payload: list, root: Path) -> None:
    candidate = work / "candidate.json"
    write_json(candidate, payload)
    schema = root / "schemas" / f"{plan.schema}.schema.json"
    checked = await run_script("validate_artifact.py", str(schema), str(candidate),
                               run_dir=run_dir, log_name=f"validate-repair-{plan.schema}.txt",
                               root=root)
    _must_ok(checked, f"schema {plan.schema}")
    write_json(run_dir / plan.relpath, payload)


async def _gate(run_dir: Path, work: Path, failure: dict, plan: ApplyPlan,
                root: Path) -> None:
    if plan.patch:
        await _structure_gates(run_dir, root)
    snapshot_families(run_dir, work / "post")
    await _diff_gate(run_dir, work, failure, root)


async def _structure_gates(run_dir: Path, root: Path) -> None:
    ttl = str(run_dir / "ontology" / "ontology.ttl")
    parsed = await run_script("rdf/parse_turtle.py", ttl, run_dir=run_dir,
                              log_name="gate-repair-parse-turtle.txt", root=root)
    _must_ok(parsed, "parse_turtle")
    provenance = await run_script("check_provenance.py", str(run_dir), run_dir=run_dir,
                                  log_name="gate-repair-provenance.txt", root=root)
    _must_ok(provenance, "provenance")


async def _diff_gate(run_dir: Path, work: Path, failure: dict, root: Path) -> None:
    diagnosis = work / "diff.json"
    write_json(diagnosis, failure)
    result = await run_script("check_repair_diff.py", str(work / "pre"), str(work / "post"),
                              str(diagnosis), run_dir=run_dir,
                              log_name=f"diff-gate-{failure['failure_id']}.txt", root=root)
    _must_ok(result, "check_repair_diff")


def _must_ok(result: ScriptResult, what: str) -> None:
    if not result.ok:
        raise _GateError(f"{what} gate failed: {(result.stderr or result.stdout).strip()[:300]}")


def snapshot_families(run_dir: Path, dest: Path) -> None:
    if dest.exists():
        shutil.rmtree(dest)
    for family in _FAMILIES:
        source = run_dir / family
        if source.is_dir():
            shutil.copytree(source, dest / family)


def restore_families(run_dir: Path, snapshot: Path) -> None:
    for family in _FAMILIES:
        _restore_family(run_dir / family, snapshot / family)


def _restore_family(target: Path, source: Path) -> None:
    if target.exists():
        shutil.rmtree(target)
    if source.is_dir():
        shutil.copytree(source, target)


def _repair_packet(run_dir: Path, failure: dict, plan: ApplyPlan,
                   note: str | None, root: Path) -> str:
    fields = {"minimal_repair_policy": _skill_body(root),
              "repair": json.dumps(failure["repair"], ensure_ascii=False, indent=2),
              "regression_tests": json.dumps(failure["regression_tests"], ensure_ascii=False)}
    fields.update(_target_fields(run_dir, failure, plan))
    if plan.reply_key:
        fields["reply_contract"] = f'the reply is {{"{plan.reply_key}": [...]}} and nothing else'
    if note:
        fields["previous_attempt_rejected_by_gate"] = note
    return "".join(f"\n\n{name}:\n{value}" for name, value in fields.items()).lstrip()


def _skill_body(root: Path) -> str:
    path = root / ".pi" / "skills" / "minimal-repair" / "SKILL.md"
    return _FRONTMATTER.sub("", path.read_text(encoding="utf-8"), count=1)


def _target_fields(run_dir: Path, failure: dict, plan: ApplyPlan) -> dict:
    kind = failure["affected_artifact"]["type"]
    if kind in ("AXIOM", "ONTOLOGY_TTL"):
        return {"assertions": _text(run_dir, "ontology/assertions.json"),
                "ontology_ttl": _text(run_dir, "ontology/ontology.ttl")}
    if kind == "SPARQL_QUERY":
        return _sparql_fields(run_dir, failure["affected_artifact"]["id"])
    return {plan.reply_key: _text(run_dir, plan.relpath)}


def _sparql_fields(run_dir: Path, query_id: str) -> dict:
    text = _text(run_dir, "sparql/queries.json")
    matches = [query for query in json.loads(text)
               if isinstance(query, dict) and query.get("query_id") == query_id and query.get("file")]
    fields = {"queries": text}
    if matches:
        fields["target_query_rdf"] = _text(run_dir, matches[0]["file"])
    return fields