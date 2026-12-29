import pytest

from state.manifest import load_manifest, new_manifest
from state.state_machine import (
    GateBlockedError,
    InvalidTransitionError,
    PipelineState,
    RunMachine,
)

EXPECTED_STATES = {
    "INGESTING",
    "EXTRACTING_RULES",
    "AWAITING_APPROVAL",
    "GENERATING_CQ",
    "DEFINING_TERMS",
    "DESIGNING_ONTOLOGY",
    "GENERATING_SPARQL",
    "VALIDATING",
    "REPAIRING",
    "AUDITING_FIDELITY",
    "COMPLETED",
    "FAILED",
    "NEEDS_REVIEW",
}


def new_machine():
    return RunMachine(new_manifest("RUN-TEST"))


def run_until_approval(machine):
    while machine.manifest["status"] != "AWAITING_APPROVAL":
        machine.stage_complete()


def approve_rules(machine):
    run_until_approval(machine)
    machine.approve()


def machine_at_gate():
    machine = new_machine()
    run_until_approval(machine)
    return machine


def reach_validating(machine):
    approve_rules(machine)
    while machine.manifest["status"] != "VALIDATING":
        machine.stage_complete()


def run_to_completion(machine):
    while machine.manifest["status"] != "COMPLETED":
        machine.stage_complete()


def perform_repairs(machine, count):
    for _ in range(count):
        machine.validation_failed()
        machine.repair_complete()


def exhaust_repairs_then_fail(machine):
    perform_repairs(machine, 5)
    machine.validation_failed()


def reach_auditing(machine):
    approve_rules(machine)
    while machine.manifest["status"] != "AUDITING_FIDELITY":
        machine.stage_complete()


def assert_rejected(machine, event):
    with pytest.raises(InvalidTransitionError):
        event()


def round_trip(machine, tmp_path):
    machine.save(tmp_path / "manifest.json")
    return load_manifest(tmp_path / "manifest.json")


def test_all_thirteen_states_defined():
    assert set(PipelineState.__members__) == EXPECTED_STATES


def test_transition_updates_current_stage():
    machine = new_machine()
    assert machine.manifest["current_stage"] == "ingest"
    machine.stage_complete()
    assert (machine.manifest["status"], machine.manifest["current_stage"]) == (
        "EXTRACTING_RULES", "extracting_rules")


def test_happy_path_reaches_completed():
    machine = new_machine()
    approve_rules(machine)
    run_to_completion(machine)
    assert machine.manifest["status"] == "COMPLETED"


def test_approve_records_approval_in_manifest():
    machine = machine_at_gate()
    machine.approve()
    approval = machine.manifest["approval"]
    assert approval["status"] == "approved"
    assert approval["approved_at"]


def test_gate_blocks_unapproved_advance():
    machine = machine_at_gate()
    with pytest.raises(GateBlockedError):
        machine.stage_complete()
    assert machine.manifest["status"] == "AWAITING_APPROVAL"


def test_first_validation_failure_does_not_consume_repair():
    machine = new_machine()
    reach_validating(machine)
    machine.validation_failed()
    assert (machine.manifest["status"], machine.manifest["retry"]["attempts"]) == ("REPAIRING", 0)


def test_five_repairs_then_sixth_failure_needs_review():
    machine = new_machine()
    reach_validating(machine)
    exhaust_repairs_then_fail(machine)
    assert (machine.manifest["status"], machine.manifest["retry"]["attempts"]) == ("NEEDS_REVIEW", 5)


def test_audit_failure_routes_to_repairing_with_audit_context():
    machine = new_machine()
    reach_auditing(machine)
    machine.audit_failed()
    assert (machine.manifest["status"], machine.manifest["retry"]["context"]) == ("REPAIRING", "audit")


def test_audit_repair_counts_audit_attempts_not_validation_attempts():
    machine = new_machine()
    reach_auditing(machine)
    machine.audit_failed()
    machine.repair_complete()
    retry = machine.manifest["retry"]
    assert (machine.manifest["status"], retry["audit_attempts"], retry["attempts"], retry["context"]) == (
        "AUDITING_FIDELITY", 1, 0, None)


def test_validation_repair_does_not_consume_audit_attempts():
    machine = new_machine()
    reach_validating(machine)
    machine.validation_failed("FAIL-001")
    machine.repair_complete()
    assert machine.manifest["retry"]["audit_attempts"] == 0


def test_two_audit_repairs_then_third_failure_needs_review():
    machine = new_machine()
    reach_auditing(machine)
    machine.audit_failed()
    machine.repair_complete()
    machine.audit_failed()
    machine.repair_complete()
    machine.audit_failed()
    assert (machine.manifest["status"], machine.manifest["retry"]["audit_attempts"]) == ("NEEDS_REVIEW", 2)


def test_same_finding_repeated_three_times_needs_review():
    machine = new_machine()
    reach_auditing(machine)
    machine.audit_failed("FID-001")
    machine.repair_complete()
    machine.audit_failed("FID-001")
    machine.repair_complete()
    machine.audit_failed("FID-001")
    assert machine.manifest["status"] == "NEEDS_REVIEW"


def test_audit_repair_attempt_counts_round_trip(tmp_path):
    machine = new_machine()
    reach_auditing(machine)
    machine.audit_failed("FID-001")
    machine.repair_complete()
    machine.save(tmp_path / "manifest.json")
    reloaded = load_manifest(tmp_path / "manifest.json")
    assert reloaded["retry"]["audit_attempts"] == 1
    assert reloaded["retry"]["failures"] == {"FID-001": 1}


def test_fail_unrecoverable_from_gate_is_abort_not_progress():
    machine = machine_at_gate()
    machine.fail_unrecoverable()
    assert machine.manifest["status"] == "FAILED"


def test_unrecoverable_failure_marks_failed():
    machine = new_machine()
    machine.fail_unrecoverable()
    assert machine.manifest["status"] == "FAILED"


@pytest.mark.parametrize("status", ["COMPLETED", "FAILED", "NEEDS_REVIEW"])
def test_terminal_states_reject_transitions(status):
    machine = new_machine()
    machine.manifest["status"] = status
    for event in (machine.approve, machine.stage_complete, machine.audit_failed):
        assert_rejected(machine, event)


def test_illegal_transition_raises():
    machine = new_machine()
    assert_rejected(machine, machine.approve)
    assert_rejected(machine, machine.repair_complete)


def test_manifest_round_trip(tmp_path):
    machine = new_machine()
    reach_validating(machine)
    perform_repairs(machine, 1)
    assert round_trip(machine, tmp_path) == machine.manifest

def test_same_failure_repeated_three_times_needs_review():
    machine = new_machine()
    reach_validating(machine)
    machine.validation_failed("FAIL-001")
    machine.repair_complete()
    machine.validation_failed("FAIL-001")
    machine.repair_complete()
    machine.validation_failed("FAIL-001")
    assert machine.manifest["status"] == "NEEDS_REVIEW"


def test_distinct_failures_do_not_trigger_repeat_stop():
    machine = new_machine()
    reach_validating(machine)
    machine.validation_failed("FAIL-001")
    machine.repair_complete()
    machine.validation_failed("FAIL-002")
    assert machine.manifest["status"] == "REPAIRING"


def test_failure_counts_round_trip(tmp_path):
    machine = new_machine()
    reach_validating(machine)
    machine.validation_failed("FAIL-001")
    machine.save(tmp_path / "manifest.json")
    reloaded = load_manifest(tmp_path / "manifest.json")
    assert reloaded["retry"]["failures"] == {"FAIL-001": 1}


def reach_designing(machine):
    run_until_approval(machine)
    machine.approve()
    while machine.manifest["status"] != "DESIGNING_ONTOLOGY":
        machine.stage_complete()


def test_design_gate_failure_routes_to_design_repair():
    machine = new_machine()
    reach_designing(machine)
    machine.design_failed("DFG-01-AX-0004")
    assert (machine.manifest["status"], machine.manifest["retry"]["context"]) == ("REPAIRING", "design")


def test_design_repair_returns_to_ontology_audit():
    machine = new_machine()
    reach_designing(machine)
    machine.design_failed("DFG-01-AX-0004")
    machine.repair_complete()
    retry = machine.manifest["retry"]
    assert (machine.manifest["status"], retry["context"], retry["attempts"]) == ("AUDITING_FIDELITY", None, 1)


def test_audit_pass_freezes_ontology_before_query_generation():
    machine = new_machine()
    reach_auditing(machine)
    assert "ontology_freeze" not in machine.manifest
    machine.stage_complete()
    assert machine.manifest["status"] == "GENERATING_SPARQL"
    assert machine.manifest["ontology_freeze"]["frozen_at"]


def test_design_failure_at_max_attempts_needs_review():
    machine = new_machine()
    reach_designing(machine)
    machine.manifest["retry"]["attempts"] = machine.manifest["retry"]["max_attempts"]
    machine.design_failed("DFG-01-AX-0004")
    assert machine.manifest["status"] == "NEEDS_REVIEW"


def test_design_failed_rejected_outside_designing():
    machine = new_machine()
    reach_validating(machine)
    with pytest.raises(InvalidTransitionError):
        machine.design_failed()
