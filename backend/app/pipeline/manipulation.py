"""The post-COMPLETED manipulation path. Nothing here moves the state machine or
writes manifest["status"]; COMPLETED stays terminal."""

import asyncio
import json
import re
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path

from app.pipeline.children import ChildRunner
from app.pipeline.scripts import OMOIKANE_ROOT, run_script, write_atomic
from app.pipeline.writers import write_json

_TARGETS = ("rules", "cqs", "glossary", "ontology", "queries")
_LIST_TARGETS = ("rules", "cqs", "glossary", "queries")
_ONTOLOGY_KEYS = ("upsert_axioms", "remove_axiom_ids", "ttl")
_PROPOSAL_KEYS = ("proposal_id", "status", "created_at", "instruction",
                  "summary", "target", "payload")
_PROPOSAL_FILE = re.compile(r"PROP-(\d+)\.json$")
_LOCKS: dict[Path, asyncio.Lock] = {}


class ProposalError(RuntimeError):
    """The proposal cannot be settled as asked (guard violation, bad binding)."""


class ReplyContractError(RuntimeError):
    """The run-assistant reply violates the run-chat.md contract."""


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
        record = json.loads(path.read_text(encoding="utf-8"))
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