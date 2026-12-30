"""The definition cannot contradict the machine: every declared transition is simulated
against the real RunMachine, not a copy of its table. This is the load-bearing test that
makes "the runbook as data" safe to build the executor on.
"""

import pytest

from state.manifest import new_manifest
from state.state_machine import PipelineState, RunMachine

from app.pipeline.stages import GATE_FAILURE_VERB, STAGE_TABLE


def _machine_in(state: str) -> RunMachine:
    manifest = new_manifest("RUN-TEST")
    manifest["status"] = state
    return RunMachine(manifest)


def _post_state(state: str, verb: str, arg=None) -> tuple[str, RunMachine]:
    machine = _machine_in(state)
    method = getattr(machine, verb)
    method(arg) if arg is not None else method()
    return machine.manifest["status"], machine


def _is_valid_state(name: str) -> bool:
    return name in set(PipelineState)


@pytest.mark.parametrize("stage_def", STAGE_TABLE.values(), ids=STAGE_TABLE.keys())
def test_stage_runs_in_its_declared_state(stage_def):
    assert _is_valid_state(stage_def.expect_state)


@pytest.mark.parametrize("stage_def", STAGE_TABLE.values(), ids=STAGE_TABLE.keys())
def test_on_success_matches_the_machine(stage_def):
    post, _ = _post_state(stage_def.expect_state, stage_def.on_success.verb)
    assert post == stage_def.on_success.expect_state


@pytest.mark.parametrize("stage_def", STAGE_TABLE.values(), ids=STAGE_TABLE.keys())
def test_transition_verb_is_a_public_machine_method(stage_def):
    assert hasattr(RunMachine, stage_def.on_success.verb)


def test_gate_failure_routes_to_repairing():
    for branch, verb in GATE_FAILURE_VERB.items():
        source = "DESIGNING_ONTOLOGY" if branch == "design_repair" else "AUDITING_FIDELITY"
        post, machine = _post_state(source, verb, "F-001")
        assert post == "REPAIRING"
        assert machine.manifest["retry"]["context"] == ("design" if branch == "design_repair" else "audit")


def test_happy_path_chain_is_contiguous():
    chain = [STAGE_TABLE[s].on_success.expect_state for s in
             ("extract_rules", "generate_cq", "define_terms", "design_ontology",
              "audit_fidelity", "generate_sparql")]
    assert chain == ["AWAITING_APPROVAL", "DEFINING_TERMS", "DESIGNING_ONTOLOGY",
                     "AUDITING_FIDELITY", "GENERATING_SPARQL", "VALIDATING"]


def test_approval_exits_the_human_gate():
    post, machine = _post_state("AWAITING_APPROVAL", "approve")
    assert post == "GENERATING_CQ"
    assert machine.manifest["approval"]["status"] == "approved"


def _run(machine: RunMachine, steps: list[tuple[str, object]]):
    for verb, arg in steps:
        getattr(machine, verb)(arg) if arg is not None else getattr(machine, verb)()
    return machine.manifest


def test_validation_failure_then_repair_routes_back_by_context():
    manifest = new_manifest("RUN-TEST")
    manifest["status"] = "VALIDATING"
    machine = RunMachine(manifest)
    _run(machine, [("validation_failed", "FAIL-001")])
    assert manifest["status"] == "REPAIRING"
    assert manifest["retry"]["context"] == "validation"
    _run(machine, [("repair_complete", None)])
    assert manifest["status"] == "VALIDATING"


def test_audit_repair_routes_back_to_auditing():
    manifest = new_manifest("RUN-TEST")
    manifest["status"] = "REPAIRING"
    manifest["retry"]["context"] = "audit"
    RunMachine(manifest).repair_complete()
    assert manifest["status"] == "AUDITING_FIDELITY"


def test_exhausted_validation_budget_routes_to_needs_review():
    manifest = new_manifest("RUN-TEST")
    manifest["status"] = "VALIDATING"
    manifest["retry"]["attempts"] = manifest["retry"]["max_attempts"]
    RunMachine(manifest).validation_failed("FAIL-001")
    assert manifest["status"] == "NEEDS_REVIEW"


def test_third_identical_failure_routes_to_needs_review():
    manifest = new_manifest("RUN-TEST")
    manifest["status"] = "VALIDATING"
    machine = RunMachine(manifest)
    _run(machine, [("validation_failed", "FAIL-001"), ("repair_complete", None),
                   ("validation_failed", "FAIL-001"), ("repair_complete", None)])
    assert manifest["status"] == "VALIDATING"
    assert manifest["retry"]["failures"]["FAIL-001"] == 2
    _run(machine, [("validation_failed", "FAIL-001")])
    assert manifest["status"] == "NEEDS_REVIEW"