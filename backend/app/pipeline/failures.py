import json
from pathlib import Path

HUMAN_AGENTS = frozenset({"human", "orchestrator"})
FROZEN_CATEGORIES = frozenset({"ONTOLOGY_ISSUE", "TERMINOLOGY_ISSUE"})


def load_failures(ledger_path: Path) -> list[dict]:
    return json.loads(ledger_path.read_text(encoding="utf-8"))["failures"]


def needs_human(failure: dict, frozen: bool) -> bool:
    if failure["repair"]["agent"] in HUMAN_AGENTS:
        return True
    return frozen and failure["root_cause"]["category"] in FROZEN_CATEGORIES


def routes_to_human(failures: list[dict], frozen: bool) -> bool:
    return any(needs_human(failure, frozen) for failure in failures)


def compact(failure: dict) -> dict:
    return {"failure_id": failure["failure_id"],
            "root_cause": failure["root_cause"]["category"],
            "repair_agent": failure["repair"]["agent"],
            "target": failure["repair"]["target"]}