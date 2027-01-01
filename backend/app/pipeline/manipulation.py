"""The post-COMPLETED manipulation path. Nothing here moves the state machine or
writes manifest["status"]; COMPLETED stays terminal."""

import asyncio
import json
import re
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path

from app.pipeline import validation
from app.pipeline.children import ChildRunner
from app.pipeline.repair import restore_families, snapshot_families
from app.pipeline.scripts import OMOIKANE_ROOT, run_script, write_atomic
from app.pipeline.stage_runner import PERSIST_WRITERS
from app.pipeline.writers import canonicalize_axioms, write_json

_TARGETS = ("rules", "cqs", "glossary", "ontology", "queries")
_LIST_TARGETS = ("rules", "cqs", "glossary", "queries")
_ONTOLOGY_KEYS = ("upsert_axioms", "remove_axiom_ids", "ttl")
_PROPOSAL_KEYS = ("proposal_id", "status", "created_at", "instruction",
                  "summary", "target", "payload")
_PROPOSAL_FILE = re.compile(r"PROP-(\d+)\.json$")
_LIST_ARTIFACTS = {"rules": ("rules/rules.json", "rule", "rule_id"),
                   "cqs": ("cqs/cqs.json", "cq", "cq_id"),
                   "glossary": ("terminology/glossary.json", "glossary", "term"),
                   "queries": ("sparql/queries.json", None, "query_id")}
_DIFF_TYPES = {"rules": "RULE", "cqs": "CQ", "glossary": "GLOSSARY_TERM",
               "ontology": "AXIOM", "queries": "SPARQL_QUERY"}
_LOCKS: dict[Path, asyncio.Lock] = {}


class ProposalError(RuntimeError):
    """The proposal cannot be settled as asked (guard violation, bad binding)."""


class ReplyContractError(RuntimeError):
    """The run-assistant reply violates the run-chat.md contract."""


class _GateFailure(RuntimeError):
    """An apply gate rejected the change; the caller restores and settles failed."""


@dataclass(frozen=True)
class Proposal:
    proposal_id: str
    status: str
    created_at: str
    instruction: str
    summary: str
    target: str
    payload: dict
    result: str | None = None

    @classmethod
    def load(cls, path: Path) -> "Proposal":
        try:
            record = json.loads(path.read_text(encoding="utf-8"))
        except ValueError as exc:
            raise ProposalError(f"proposal {path.name} is not valid JSON: {exc}") from exc
        missing = [key for key in _PROPOSAL_KEYS if key not in record]
        if missing:
            raise ProposalError(f"proposal {path.name} is missing keys: {missing}")
        return cls(**{key: record[key] for key in _PROPOSAL_KEYS},
                   result=record.get("result"))


async def propose(run_dir: Path, instruction: str, run_child: ChildRunner, *,
                  root: Path = OMOIKANE_ROOT) -> dict:
    """Locked per run dir: proposal numbering reads the max existing id, so
    concurrent proposes would collide."""
    async with _LOCKS.setdefault(run_dir, asyncio.Lock()):
        return await _propose(run_dir, instruction, run_child, root)


async def _propose(run_dir: Path, instruction: str, run_child: ChildRunner,
                   root: Path) -> dict:
    reply_path = run_dir / "logs" / "agent-reply-run-chat.txt"
    write_atomic(reply_path, await run_child("run-assistant", _packet(run_dir, instruction, root)))
    _append_chat(run_dir, {"role": "user", "kind": "message", "text": instruction})
    kind = await _extract(run_dir, reply_path, "kind", root)
    if kind == "answer":
        return await _answer_outcome(run_dir, reply_path, root)
    if kind == "revise":
        return await _revise_outcome(run_dir, reply_path, instruction, root)
    raise ReplyContractError(f'reply.kind must be "answer" or "revise": {kind!r}')


async def _answer_outcome(run_dir: Path, reply_path: Path, root: Path) -> dict:
    text = await _extract(run_dir, reply_path, "text", root)
    if not isinstance(text, str) or not text.strip():
        raise ReplyContractError("answer reply needs a non-empty text")
    _append_chat(run_dir, {"role": "assistant", "kind": "message", "text": text})
    return {"status": "answered", "text": text}


async def _revise_outcome(run_dir: Path, reply_path: Path, instruction: str,
                          root: Path) -> dict:
    summary = await _extract(run_dir, reply_path, "summary", root)
    target = await _extract(run_dir, reply_path, "target", root)
    payload = await _extract(run_dir, reply_path, "payload", root)
    if target not in _TARGETS:
        raise ReplyContractError(f"unsupported revision target: {target!r}")
    _check_payload(target, payload)
    proposal = _record_proposal(run_dir, instruction, summary, target, payload)
    return {"status": "proposed", "proposal": proposal}


def _check_payload(target: str, payload) -> None:
    if not isinstance(payload, dict):
        raise ReplyContractError("payload must be an object")
    if target in _LIST_TARGETS:
        items = payload.get(target)
        if not isinstance(items, list) or not items:
            raise ReplyContractError(f"payload.{target} must be a non-empty list")
    elif not any(payload.get(key) is not None for key in _ONTOLOGY_KEYS):
        raise ReplyContractError(
            "ontology payload needs upsert_axioms, remove_axiom_ids, or ttl")


def _record_proposal(run_dir: Path, instruction: str, summary: str, target: str,
                     payload: dict) -> Proposal:
    proposal = Proposal(proposal_id=_next_proposal_id(run_dir), status="pending",
                        created_at=_now(), instruction=instruction, summary=summary,
                        target=target, payload=payload)
    write_json(_proposal_path(run_dir, proposal.proposal_id), asdict(proposal))
    _append_chat(run_dir, {"role": "assistant", "kind": "proposal",
                           "proposal_id": proposal.proposal_id, "summary": summary,
                           "target": target})
    return proposal


def load_proposal(run_dir: Path, proposal_id: str) -> Proposal:
    path = _proposal_path(run_dir, proposal_id)
    if not path.is_file():
        raise ProposalError(f"no proposal {proposal_id} in {run_dir.name}")
    return Proposal.load(path)


async def apply_proposal(run_dir: Path, proposal_id: str, decision: str, *,
                         root: Path = OMOIKANE_ROOT) -> str:
    """Settle a pending proposal per the card decision; return the user-visible
    summary. State-agnostic by design: COMPLETED's terminality is the precondition,
    checked at propose time; there is no REPAIRING-style state to guard."""
    proposal = load_proposal(run_dir, proposal_id)
    if proposal.status != "pending":
        return proposal.result or f"Proposal {proposal_id} is already {proposal.status}."
    if decision == "reject":
        return _settle(run_dir, proposal, "rejected",
                       f"Proposal {proposal_id} rejected; no artifacts changed.")
    if decision != "apply":
        raise ProposalError(f"decision must be apply or reject: {decision!r}")
    return await _apply(run_dir, proposal, root=root)


async def _apply(run_dir: Path, proposal: Proposal, *, root: Path) -> str:
    if proposal.target not in _APPLIERS:
        raise ProposalError(f"proposal target is not applyable: {proposal.target!r}")
    work = run_dir / "chat" / "proposals" / proposal.proposal_id
    _snapshot_once(run_dir, work / "pre")
    try:
        await _APPLIERS[proposal.target](run_dir, proposal, work, root)
        snapshot_families(run_dir, work / "post")
        await _diff_gate(run_dir, proposal, work, root)
        iteration, passed = await validation.run_validation_iteration(run_dir, root=root)
    except _GateFailure as exc:
        restore_families(run_dir, work / "pre")
        return _settle(run_dir, proposal, "failed",
                       f"Proposal {proposal.proposal_id} failed: {exc}. "
                       "Artifacts restored to their pre-apply state.")
    if not passed:
        restore_families(run_dir, work / "pre")
        return _settle(run_dir, proposal, "failed",
                       f"Proposal {proposal.proposal_id} failed: validation iteration "
                       f"{iteration:02d} FAILED. Artifacts restored to their pre-apply state.")
    return _settle(run_dir, proposal, "applied",
                   f"Proposal {proposal.proposal_id} applied ({proposal.target}); "
                   f"gates passed; validation iteration {iteration:02d} PASSED.")


def _settle(run_dir: Path, proposal: Proposal, status: str, result: str) -> str:
    write_json(_proposal_path(run_dir, proposal.proposal_id),
               {**asdict(proposal), "status": status, "result": result})
    _append_chat(run_dir, {"role": "system", "kind": "proposal",
                           "proposal_id": proposal.proposal_id, "status": status,
                           "result": result})
    return result


def _snapshot_once(run_dir: Path, dest: Path) -> None:
    """A crashed attempt's pre/ must not be re-taken over modified artifacts."""
    if not dest.exists():
        snapshot_families(run_dir, dest)


def _make_replacer(target: str):
    relpath, schema, _ = _LIST_ARTIFACTS[target]

    async def replace(run_dir: Path, proposal: Proposal, work: Path, root: Path) -> None:
        items = proposal.payload[target]
        candidate = work / "candidate.json"
        write_json(candidate, items)
        await _gate(run_dir, f"chat-validate-{proposal.proposal_id}", root,
                    "validate_artifact.py",
                    str(root / "schemas" / f"{schema}.schema.json"), str(candidate))
        _require_ids_preserved(target, items, run_dir)
        write_json(run_dir / relpath, items)
        await _gate(run_dir, f"chat-check-references-{proposal.proposal_id}", root,
                    "check_references.py", str(run_dir))
    return replace


async def _apply_ontology(run_dir: Path, proposal: Proposal, work: Path,
                          root: Path) -> None:
    patch = {key: proposal.payload[key] for key in _ONTOLOGY_KEYS
             if key in proposal.payload}
    if isinstance(patch.get("upsert_axioms"), list):
        patch["upsert_axioms"] = canonicalize_axioms(patch["upsert_axioms"])
    patch_path = work / "patch.json"
    write_json(patch_path, patch)
    pid = proposal.proposal_id
    await _gate(run_dir, f"chat-apply-ontology-{pid}", root,
                "apply_repair.py", str(run_dir), str(patch_path))
    await _gate(run_dir, f"chat-parse-turtle-{pid}", root,
                "rdf/parse_turtle.py", str(run_dir / "ontology" / "ontology.ttl"))
    await _gate(run_dir, f"chat-check-provenance-{pid}", root,
                "check_provenance.py", str(run_dir))


async def _apply_queries(run_dir: Path, proposal: Proposal, work: Path,
                         root: Path) -> None:
    queries = proposal.payload["queries"]
    _require_query_fields(queries)
    _require_ids_preserved("queries", queries, run_dir)
    PERSIST_WRITERS["sparql_files"](run_dir, {"queries": queries,
                                              "excluded_cqs": _excluded_cqs(proposal, run_dir)})
    pid = proposal.proposal_id
    await _gate(run_dir, f"chat-parse-turtle-{pid}", root,
                "rdf/parse_turtle.py", str(run_dir / "ontology" / "ontology.ttl"))
    await _gate(run_dir, f"chat-check-sparql-{pid}", root,
                "rdf/check_sparql.py", str(run_dir))


_APPLIERS = {"rules": _make_replacer("rules"), "cqs": _make_replacer("cqs"),
             "glossary": _make_replacer("glossary"),
             "ontology": _apply_ontology, "queries": _apply_queries}


def _require_query_fields(queries: list) -> None:
    for query in queries:
        if not isinstance(query, dict) or not query.get("query_id") \
                or not query.get("cq_id") or not isinstance(query.get("sparql"), str):
            raise _GateFailure("every query needs query_id, cq_id, and sparql text")


def _require_ids_preserved(target: str, items: list, run_dir: Path) -> None:
    relpath, _, key = _LIST_ARTIFACTS[target]
    before = _id_set(_current_entries(run_dir, relpath), key)
    after = _id_set(items, key)
    if before != after:
        raise _GateFailure(f"{target}: entries may be edited in place only; id set changed "
                           f"(dropped {sorted(before - after)}, added {sorted(after - before)})")


def _id_set(entries: list, key: str) -> set:
    return {entry[key] for entry in entries
            if isinstance(entry, dict) and key in entry}


def _current_entries(run_dir: Path, relpath: str) -> list:
    return json.loads((run_dir / relpath).read_text(encoding="utf-8"))


def _excluded_cqs(proposal: Proposal, run_dir: Path) -> list:
    if isinstance(proposal.payload.get("excluded_cqs"), list):
        return proposal.payload["excluded_cqs"]
    path = run_dir / "logs" / "excluded-cqs.txt"
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else []


async def _diff_gate(run_dir: Path, proposal: Proposal, work: Path, root: Path) -> None:
    diagnosis = work / "diff.json"
    write_json(diagnosis, _diff_diagnosis(proposal))
    await _gate(run_dir, f"chat-check-repair-diff-{proposal.proposal_id}", root,
                "check_repair_diff.py", str(work / "pre"), str(work / "post"), str(diagnosis))


def _diff_diagnosis(proposal: Proposal) -> dict:
    ids = _patched_axiom_ids(proposal.payload) if proposal.target == "ontology" else [""]
    return {"failures": [{"affected_artifact": {"type": _DIFF_TYPES[proposal.target],
                                                "id": axiom_id},
                          "repair": {"scope": "ARTIFACT"}}
                         for axiom_id in ids or [""]]}


def _patched_axiom_ids(payload: dict) -> list:
    upserts = [axiom.get("axiom_id") for axiom in payload.get("upsert_axioms") or []
               if isinstance(axiom, dict)]
    removes = [axiom_id for axiom_id in payload.get("remove_axiom_ids") or []]
    return list(dict.fromkeys([*upserts, *removes]))


async def _gate(run_dir: Path, log_name: str, root: Path, script: str,
                *args: str) -> None:
    result = await run_script(script, *args, run_dir=run_dir,
                              log_name=f"{log_name}.txt", root=root)
    if not result.ok:
        raise _GateFailure(f"{script} failed: "
                           f"{(result.stderr or result.stdout).strip()[:300]}")


def _proposal_path(run_dir: Path, proposal_id: str) -> Path:
    return run_dir / "chat" / "proposals" / f"{proposal_id}.json"


def _next_proposal_id(run_dir: Path) -> str:
    numbers = [int(match.group(1))
               for path in (run_dir / "chat" / "proposals").glob("PROP-*.json")
               if (match := _PROPOSAL_FILE.search(path.name))]
    return f"PROP-{max(numbers, default=0) + 1:03d}"


async def _extract(run_dir: Path, reply_path: Path, key: str, root: Path):
    result = await run_script("extract_reply.py", key, str(reply_path), run_dir=run_dir,
                              log_name=f"extract-chat-{key}.txt", root=root)
    if not result.ok:
        raise ReplyContractError(f"extract {key} failed: "
                                 f"{(result.stderr or result.stdout).strip()[:200]}")
    return json.loads(result.stdout)


def _append_chat(run_dir: Path, entry: dict) -> None:
    path = run_dir / "chat" / "messages.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps({"ts": _now(), **entry}, ensure_ascii=False) + "\n")


def _packet(run_dir: Path, instruction: str, root: Path) -> str:
    prompt = (root / ".pi" / "prompts" / "run-chat.md").read_text(encoding="utf-8")
    fields = _packet_fields(run_dir, instruction)
    return prompt + "".join(f"\n\n{name}:\n{value}" for name, value in fields.items())


def _packet_fields(run_dir: Path, instruction: str) -> dict:
    return {"run_id": run_dir.name,
            "status": _manifest(run_dir)["status"],
            "source_text": _text(run_dir, "source-normalized.txt"),
            "rules": _text(run_dir, "rules/rules.json"),
            "cqs": _text(run_dir, "cqs/cqs.json"),
            "glossary": _text(run_dir, "terminology/glossary.json"),
            "assertions": _text(run_dir, "ontology/assertions.json"),
            "ttl": _text(run_dir, "ontology/ontology.ttl"),
            "queries": _text(run_dir, "sparql/queries.json"),
            "fidelity": _fidelity(run_dir),
            "recent_chat": _recent_chat(run_dir),
            "user_message": instruction}


def _manifest(run_dir: Path) -> dict:
    return json.loads((run_dir / "manifest.json").read_text(encoding="utf-8"))


def _text(run_dir: Path, rel: str) -> str:
    return (run_dir / rel).read_text(encoding="utf-8")


def _fidelity(run_dir: Path) -> str:
    path = run_dir / "fidelity" / "fidelity.json"
    return _text(run_dir, "fidelity/fidelity.json") if path.is_file() else "null"


def _recent_chat(run_dir: Path, limit: int = 20) -> str:
    path = run_dir / "chat" / "messages.jsonl"
    if not path.is_file():
        return ""
    return "\n".join(path.read_text(encoding="utf-8").splitlines()[-limit:])


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")