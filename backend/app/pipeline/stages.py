"""The runbook's §4 stage protocol as data. One table, one generic runner reads it.

State names and transition verbs are strings on purpose: the backend never imports
``scripts``. ``tests/test_pipeline_definition.py`` binds them to the real ``RunMachine``
and ``PipelineState`` so the table cannot drift from the machine.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class Transition:
    verb: str
    expect_state: str


@dataclass(frozen=True)
class StageDef:
    stage: str
    expect_state: str
    agent: str | None
    prompt: str | None
    reply_keys: tuple[str, ...]
    schema: str | None
    persist: str
    gates: tuple[str, ...]
    post: str | None
    on_success: Transition
    on_gate_failure: str


def _done(next_state: str) -> Transition:
    return Transition("stage_complete", next_state)


STAGE_TABLE: dict[str, StageDef] = {
    "extract_rules": StageDef(
        stage="extract_rules", expect_state="EXTRACTING_RULES",
        agent="rule-analyst", prompt="extract-rules",
        reply_keys=("rules",), schema="rule", persist="rules_json",
        gates=(), post="review_triage",
        on_success=_done("AWAITING_APPROVAL"), on_gate_failure="report"),
    "generate_cq": StageDef(
        stage="generate_cq", expect_state="GENERATING_CQ",
        agent="cq-designer", prompt="generate-cq",
        reply_keys=("cqs",), schema="cq", persist="cqs_json",
        gates=("references",), post=None,
        on_success=_done("DEFINING_TERMS"), on_gate_failure="report"),
    "define_terms": StageDef(
        stage="define_terms", expect_state="DEFINING_TERMS",
        agent="ontology-engineer", prompt="define-terms",
        reply_keys=("glossary",), schema="glossary", persist="glossary_json",
        gates=("references",), post=None,
        on_success=_done("DESIGNING_ONTOLOGY"), on_gate_failure="report"),
    "design_ontology": StageDef(
        stage="design_ontology", expect_state="DESIGNING_ONTOLOGY",
        agent="ontology-engineer", prompt="design-ontology",
        reply_keys=("assertions", "ttl"), schema="axiom", persist="assertions_and_ttl",
        gates=("provenance", "parse_turtle", "vocabulary"), post=None,
        on_success=_done("AUDITING_FIDELITY"), on_gate_failure="design_repair"),
    "audit_fidelity": StageDef(
        stage="audit_fidelity", expect_state="AUDITING_FIDELITY",
        agent="fidelity-auditor", prompt="audit-fidelity",
        reply_keys=("passed", "findings"), schema="fidelity", persist="fidelity_json",
        gates=(), post=None,
        on_success=_done("GENERATING_SPARQL"), on_gate_failure="audit_route"),
    "generate_sparql": StageDef(
        stage="generate_sparql", expect_state="GENERATING_SPARQL",
        agent="query-engineer", prompt="generate-sparql",
        reply_keys=("queries", "excluded_cqs"), schema=None, persist="sparql_files",
        gates=("parse_turtle", "check_sparql"), post=None,
        on_success=_done("VALIDATING"), on_gate_failure="report"),
}

GATE_FAILURE_VERB = {"design_repair": "design_failed", "audit_route": "audit_failed"}