"""canonicalize_axioms: the lossless serialisation variants the provenance gate
cannot see through, normalised at the backend write boundary."""

from app.pipeline.writers import canonicalize_axioms


def _axiom(expression):
    return {"axiom_id": "AX-0001", "expression": expression}


def _canonical(expression):
    [axiom] = canonicalize_axioms([_axiom(expression)])
    return axiom["expression"]


def test_named_class_filler_flattens_to_iri():
    expr = {"type": "SubClassOf",
            "sub_class": {"type": "NamedClass", "iri": "ex:Submission"},
            "super_class": {"type": "ObjectAllValuesFrom", "property": "ex:hasAgent",
                            "filler": {"type": "NamedClass", "iri": "ex:Applicant"}}}
    assert _canonical(expr)["super_class"]["filler"] == "ex:Applicant"


def test_sub_class_named_class_stays_a_dict():
    # The gate reads a NamedClass super_class as a dict; flattening it would crash it.
    expr = {"type": "SubClassOf", "sub_class": {"type": "NamedClass", "iri": "ex:A"},
            "super_class": {"type": "NamedClass", "iri": "ex:B"}}
    assert _canonical(expr)["super_class"] == {"type": "NamedClass", "iri": "ex:B"}


def test_min_cardinality_key_becomes_cardinality():
    expr = {"super_class": {"type": "ObjectMinCardinality", "min": 1,
                            "property": "ex:belongsToDepartment",
                            "filler": "ex:Department"}}
    super_class = _canonical(expr)["super_class"]
    assert super_class["cardinality"] == 1
    assert "min" not in super_class
    assert super_class["filler"] == "ex:Department"


def test_max_cardinality_key_becomes_cardinality():
    expr = {"super_class": {"type": "ObjectMaxCardinality", "max": 3,
                            "property": "ex:hasMember"}}
    super_class = _canonical(expr)["super_class"]
    assert super_class["cardinality"] == 3
    assert "max" not in super_class


def test_existing_cardinality_key_is_left_alone():
    expr = {"super_class": {"type": "ObjectExactCardinality", "cardinality": 1,
                            "property": "ex:hasBorrower", "filler": "ex:Employee"}}
    assert _canonical(expr)["super_class"] == expr["super_class"]


def test_complement_filler_keeps_its_shape_with_inner_flattened():
    # A complement filler is not losslessly flattenable: it stays for the gate to reject.
    expr = {"super_class": {"type": "ObjectAllValuesFrom", "property": "ex:hasTarget",
                            "filler": {"type": "ObjectComplementOf",
                                       "filler": {"type": "NamedClass", "iri": "ex:Rejected"}}}}
    filler = _canonical(expr)["super_class"]["filler"]
    assert filler["type"] == "ObjectComplementOf"
    assert filler["filler"] == "ex:Rejected"


def test_axiom_without_expression_is_untouched():
    axiom = {"axiom_id": "AX-0002", "subject": "ex:a", "predicate": "ex:p", "object": "ex:b"}
    assert canonicalize_axioms([axiom]) == [axiom]
