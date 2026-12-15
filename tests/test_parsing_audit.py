"""Lectura de anotaciones: no inventar cantidades (restricción de todas las fases)."""
from despiece.intelligence.annotations import parse_annotation, reinforcement_records


def _q(text):
    return [(r["role"], r["quantity"], r["diameter_code"]) for r in reinforcement_records(parse_annotation(text))]  # noqa: E501  # el enunciado no cabe en 100 sin cortar una palabra


def test_slab_thickness_is_not_a_bar_quantity():
    assert ("inferior", None, "#4") in _q("LOSA L-1 5.00x4.00 e=15 #4 @20 inf / #3 @25 sup")


def test_footing_dimension_is_not_a_bar_quantity():
    assert all(q != 1 for _r, q, d in _q("Z-1 2.50x2.50 #6 @15 ambos sentidos 4#5 arranque") if d == "#6")  # noqa: E501  # el enunciado no cabe en 100 sin cortar una palabra


def test_explicit_quantity_is_kept():
    assert ("inferior", 4, "#5") in _q("V-101 30x40 4#5 inf / 2#4 sup Estribos #3 @20")


def test_fully_specified_column_reconciles():
    from audit_paths import EXAMPLES, REVIEWER

    from despiece.intelligence.pipeline import interpret_file
    from despiece.models.review import DecisionStatus, apply_review, session_from_interpretation
    from despiece.validation.reconciliation import reconcile
    _d, res = interpret_file(EXAMPLES / "sample_beam.dxf", project_name="s")
    res.proposals = [p for p in res.proposals if p.element_id == "C-101"]
    s = session_from_interpretation(res, reviewed_by=REVIEWER)
    for d in s.decisions:
        d.status = DecisionStatus.ACCEPTED
        d.acknowledge_assumptions = True
    rep = reconcile(res, apply_review(res, s), s)
    long = [x for x in rep.specs if x.diameter_code == "#5"]
    assert long and all(x.state.value != "UNRESOLVED" for x in long)
