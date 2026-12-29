from datetime import datetime, timezone
from enum import StrEnum
from pathlib import Path

from .manifest import save_manifest


class PipelineState(StrEnum):
    INGESTING = "INGESTING"
    EXTRACTING_RULES = "EXTRACTING_RULES"
    AWAITING_APPROVAL = "AWAITING_APPROVAL"
    GENERATING_CQ = "GENERATING_CQ"
    DEFINING_TERMS = "DEFINING_TERMS"
    DESIGNING_ONTOLOGY = "DESIGNING_ONTOLOGY"
    GENERATING_SPARQL = "GENERATING_SPARQL"
    VALIDATING = "VALIDATING"
    REPAIRING = "REPAIRING"
    AUDITING_FIDELITY = "AUDITING_FIDELITY"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"
    NEEDS_REVIEW = "NEEDS_REVIEW"


class InvalidTransitionError(Exception):
    pass


# 同一 failure_id がこの回数に達したら同じ修正の再試行を打ち切り NEEDS_REVIEW へ路由する。
REPEAT_FAILURE_LIMIT = 3


class GateBlockedError(InvalidTransitionError):
    pass


TERMINAL_STATES = frozenset(
    {PipelineState.COMPLETED, PipelineState.FAILED, PipelineState.NEEDS_REVIEW}
)

_STATE_STAGE_NAMES = {
    PipelineState.INGESTING: "ingest",
    PipelineState.EXTRACTING_RULES: "extracting_rules",
    PipelineState.AWAITING_APPROVAL: "awaiting_approval",
    PipelineState.GENERATING_CQ: "generating_cq",
    PipelineState.DEFINING_TERMS: "defining_terms",
    PipelineState.DESIGNING_ONTOLOGY: "designing_ontology",
    PipelineState.GENERATING_SPARQL: "generating_sparql",
    PipelineState.VALIDATING: "validating",
    PipelineState.REPAIRING: "repairing",
    PipelineState.AUDITING_FIDELITY: "auditing_fidelity",
    PipelineState.COMPLETED: "completed",
    PipelineState.FAILED: "failed",
    PipelineState.NEEDS_REVIEW: "needs_review",
}

_NEXT_STAGE = {
    PipelineState.INGESTING: PipelineState.EXTRACTING_RULES,
    PipelineState.EXTRACTING_RULES: PipelineState.AWAITING_APPROVAL,
    PipelineState.GENERATING_CQ: PipelineState.DEFINING_TERMS,
    PipelineState.DEFINING_TERMS: PipelineState.DESIGNING_ONTOLOGY,
    PipelineState.DESIGNING_ONTOLOGY: PipelineState.AUDITING_FIDELITY,
    PipelineState.AUDITING_FIDELITY: PipelineState.GENERATING_SPARQL,
    PipelineState.GENERATING_SPARQL: PipelineState.VALIDATING,
    PipelineState.VALIDATING: PipelineState.COMPLETED,
}


def _next_stage_or_raise(state: PipelineState) -> PipelineState:
    target = _NEXT_STAGE.get(state)
    if target is None:
        raise InvalidTransitionError(f"no stage_complete transition from {state}")
    return target


class RunMachine:
    def __init__(self, manifest: dict) -> None:
        self.manifest = manifest

    def approve(self) -> None:
        self._require_state(PipelineState.AWAITING_APPROVAL)
        self._set_state(PipelineState.GENERATING_CQ)
        self.manifest["approval"] = {"status": "approved",
                                     "approved_at": datetime.now(timezone.utc).isoformat()}

    def stage_complete(self) -> None:
        self._guard_progress()
        self._set_state(_next_stage_or_raise(self._state()))
        if self._state() is PipelineState.GENERATING_SPARQL:
            self._freeze_ontology()

    def _freeze_ontology(self) -> None:
        self.manifest["ontology_freeze"] = {"frozen_at": datetime.now(timezone.utc).isoformat()}

    def validation_failed(self, failure_id: str = None) -> None:
        self._guard_progress()
        self._require_state(PipelineState.VALIDATING)
        if self._record_repeat_failure(failure_id):
            self._set_state(PipelineState.NEEDS_REVIEW)
            return
        self._route_validation_failure()

    def design_failed(self, failure_id: str = None) -> None:
        self._guard_progress()
        self._require_state(PipelineState.DESIGNING_ONTOLOGY)
        if self._record_repeat_failure(failure_id):
            self._set_state(PipelineState.NEEDS_REVIEW)
            return
        self._route_design_failure()

    def repair_complete(self) -> None:
        self._guard_progress()
        self._require_state(PipelineState.REPAIRING)
        self._increment_matching_attempts()
        context = self.manifest["retry"].get("context")
        self.manifest["retry"]["context"] = None
        self._set_state(self._post_repair_state(context))

    def _post_repair_state(self, context: str | None) -> PipelineState:
        if context == "validation":
            return PipelineState.VALIDATING
        return PipelineState.AUDITING_FIDELITY

    def audit_failed(self, finding_id: str = None) -> None:
        self._guard_progress()
        self._require_state(PipelineState.AUDITING_FIDELITY)
        if self._record_repeat_failure(finding_id):
            self._set_state(PipelineState.NEEDS_REVIEW)
            return
        self._route_audit_failure()

    def fail_unrecoverable(self) -> None:
        self._reject_if_terminal()
        self._set_state(PipelineState.FAILED)

    def request_review(self) -> None:
        self._reject_if_terminal()
        self.manifest["retry"]["context"] = None
        self._set_state(PipelineState.NEEDS_REVIEW)

    def save(self, path: Path) -> None:
        save_manifest(path, self.manifest)

    def _state(self) -> PipelineState:
        return PipelineState(self.manifest["status"])

    def _set_state(self, state: PipelineState) -> None:
        self.manifest["status"] = str(state)
        self.manifest["current_stage"] = _STATE_STAGE_NAMES[state]

    def _reject_if_terminal(self) -> None:
        if self._state() in TERMINAL_STATES:
            raise InvalidTransitionError(f"{self._state()} is terminal")

    def _guard_progress(self) -> None:
        self._reject_if_terminal()
        if self._state() is PipelineState.AWAITING_APPROVAL:
            raise GateBlockedError(f"{self._state()} requires approve()")

    def _require_state(self, expected: PipelineState) -> None:
        if self._state() is not expected:
            raise InvalidTransitionError(f"{self._state()} cannot handle this event; expected {expected}")

    def _route_validation_failure(self) -> None:
        if self._attempts() >= self._max_attempts():
            self._set_state(PipelineState.NEEDS_REVIEW)
            return
        self._enter_repairing("validation")

    def _route_design_failure(self) -> None:
        if self._attempts() >= self._max_attempts():
            self._set_state(PipelineState.NEEDS_REVIEW)
            return
        self._enter_repairing("design")

    def _route_audit_failure(self) -> None:
        if self._audit_attempts() >= self._max_audit_attempts():
            self._set_state(PipelineState.NEEDS_REVIEW)
            return
        self._enter_repairing("audit")

    def _enter_repairing(self, context: str) -> None:
        self.manifest["retry"]["context"] = context
        self._set_state(PipelineState.REPAIRING)

    def _record_repeat_failure(self, failure_id) -> bool:
        if failure_id is None:
            return False
        counts = self.manifest["retry"].setdefault("failures", {})
        counts[failure_id] = counts.get(failure_id, 0) + 1
        return counts[failure_id] >= REPEAT_FAILURE_LIMIT

    def _increment_matching_attempts(self) -> None:
        retry = self.manifest["retry"]
        if retry.get("context") == "audit":
            retry["audit_attempts"] = retry.get("audit_attempts", 0) + 1
        else:
            retry["attempts"] += 1

    def _audit_attempts(self) -> int:
        return self.manifest["retry"].get("audit_attempts", 0)

    def _max_audit_attempts(self) -> int:
        return self.manifest["retry"].get("max_audit_attempts", 2)

    def _attempts(self) -> int:
        return self.manifest["retry"]["attempts"]

    def _max_attempts(self) -> int:
        return self.manifest["retry"]["max_attempts"]