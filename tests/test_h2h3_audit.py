"""H2/H3: conciliación y firma. Casos A–L (enumeración de la auditoría)."""
from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from test_reconciliation_integrity import (  # helpers del proyecto
    REVIEWER,
    _accept_incomplete,
    _bar,
    _cut_correction,
    _draft,
    _ids,
    _scenario,
)
from typer.testing import CliRunner

from despiece.cli import app as cli_app
from despiece.geometry.figures_factory import u_shape
from despiece.intelligence.annotations import parse_annotation, reinforcement_records
from despiece.intelligence.beam import propose_beam_despiece
from despiece.models.proposal import InterpretationResult
from despiece.models.reconciliation import ReconciliationState as S
from despiece.models.reconciliation import inventory_hash
from despiece.models.review import (
    DecisionStatus,
    ReviewValidationError,
    apply_review,
    session_from_interpretation,
)
from despiece.review.io import save_interpretation, save_review
from despiece.validation import mark_schedule_approved
from despiece.validation.approval_seal import (
    SEAL_V2,
    approval_evidence_payload,
    assert_approval_seal_valid,
)


def _corrected(result=None, values=None):
    result = result or _scenario()
    session = session_from_interpretation(result, reviewed_by=REVIEWER)
    over = {"proposal-c1": ("C-1", "M001", 4), "proposal-v1": ("V-1", "M003", 4), "proposal-z1": ("Z-1", "M005", 18)}  # noqa: E501  # el enunciado no cabe en 100 sin cortar una palabra
    texts = {p.proposal_id: p.source_text for p in result.proposals}
    for d in session.decisions:
        if d.proposal_id == "proposal-l1":
            d.status = DecisionStatus.ACCEPTED
            continue
        el, mark, q = over[d.proposal_id]
        d.status = DecisionStatus.CORRECTED
        d.bars_override = [_bar(el, mark, q)]
        vals = (values or {}).get(d.proposal_id, ["1.2"])
        d.corrections = [_cut_correction(d.proposal_id, mark, texts[d.proposal_id], value=v) for v in vals]  # noqa: E501  # el enunciado no cabe en 100 sin cortar una palabra
    approved = apply_review(result, session)
    report, draft, ver = _draft(result, session, approved)
    return result, session, approved, report, draft, ver


def test_A_unknown_diameter_is_not_wildcard():
    result = _scenario()
    result.proposals[3].metadata["recognized"][0]["diameter_code"] = "?"
    session, approved = _accept_incomplete(result)
    report, *_ = _draft(result, session, approved)
    spec = next(s for s in report.specs if s.mark == "M010" and s.element_id == "L-1")
    assert spec.state == S.UNRESOLVED and not report.approvable


def test_B_stirrup_spacing_without_quantity_stays_unresolved():
    parsed = parse_annotation("V-7 25x35 3#4 inf / 2#4 sup Estribos #3 @15")
    proposal = propose_beam_despiece(parsed, length_m=4.2)
    proposal.metadata["recognized"] = reinforcement_records(parsed)
    result = InterpretationResult(project_name="B", proposals=[proposal])
    session = session_from_interpretation(result, reviewed_by=REVIEWER)
    session.decisions[0].status = DecisionStatus.ACCEPTED
    session.decisions[0].acknowledge_assumptions = True
    report, *_ = _draft(result, session, apply_review(result, session))
    stirrup = next(s for s in report.specs if s.role == "estribo")
    assert stirrup.state == S.UNRESOLVED and stirrup.required_quantity is None and not report.approvable  # noqa: E501  # el enunciado no cabe en 100 sin cortar una palabra


def test_C_correction_value_must_match_bars():
    *_, report, _d, _v = _corrected(values={"proposal-c1": ["9.0"]})
    assert _ids(report, "M001")["M001"].state == S.UNRESOLVED and not report.approvable


def test_D_straight_to_u_changes_inventory_hash():
    a = _scenario()
    b = _scenario()
    b.proposals[3].bars = [_bar("L-1", "M010", 4, figure=u_shape(0.4, 0.4, 0.4), length=1.2)]
    assert inventory_hash(a) != inventory_hash(b)


def test_E_same_mark_other_element_does_not_fill():
    result = _scenario()
    result.proposals[1].metadata["recognized"][0]["mark"] = "M010"
    session, approved = _accept_incomplete(result)
    report, *_ = _draft(result, session, approved)
    v1 = next(s for s in report.specs if s.element_id == "V-1")
    assert v1.state == S.UNRESOLVED and v1.materialized_quantity == 0


def test_F_eighteen_per_direction_not_covered_by_nine():
    *_, report, _d, _v = _corrected()  # baseline cierra con 18
    assert report.approvable
    result = _scenario()
    session = session_from_interpretation(result, reviewed_by=REVIEWER)
    for d in session.decisions:
        d.status = DecisionStatus.ACCEPTED
        d.acknowledge_assumptions = True
        if d.proposal_id == "proposal-z1":
            d.status = DecisionStatus.CORRECTED
            d.bars_override = [_bar("Z-1", "M005", 9)]
            d.corrections = [_cut_correction("proposal-z1", "M005", result.proposals[2].source_text)]  # noqa: E501  # el enunciado no cabe en 100 sin cortar una palabra
    report2, *_ = _draft(result, session, apply_review(result, session))
    assert _ids(report2, "M005")["M005"].state == S.UNRESOLVED


def test_G_one_bar_cannot_serve_two_specs():
    result = _scenario()
    rec = dict(result.proposals[3].metadata["recognized"][0])
    rec["source_text"] = rec["source_text"] + " (bis)"
    result.proposals[3].metadata["recognized"].append(rec)
    session, approved = _accept_incomplete(result)
    report, *_ = _draft(result, session, approved)
    specs = [s for s in report.specs if s.element_id == "L-1" and s.mark == "M010"]
    assert len(specs) >= 2 and all(s.state == S.UNRESOLVED for s in specs)


def test_H_geometry_edit_after_seal_breaks_seal():
    result, session, approved, report, draft, ver = _corrected()
    sealed = mark_schedule_approved(draft, reviewed_by=REVIEWER, verification=ver, reconciliation=report,  # noqa: E501  # el enunciado no cabe en 100 sin cortar una palabra
                                    interpretation=result, review=session, approved=approved)
    assert_approval_seal_valid(sealed)
    tampered = sealed.model_copy(deep=True)
    tampered.reconciliation_manifest["allocations"][0]["geometry"]["figure"] = "21"
    with pytest.raises(ReviewValidationError):
        assert_approval_seal_valid(tampered)


def test_I_acknowledge_does_not_clear_missing_data():
    result = _scenario()
    session, approved = _accept_incomplete(result)  # acknowledge_assumptions=True
    report, draft, ver = _draft(result, session, approved)
    assert ver.approval_eligible and not report.approvable
    with pytest.raises(ReviewValidationError):
        mark_schedule_approved(draft, reviewed_by=REVIEWER, verification=ver, reconciliation=report,
                               interpretation=result, review=session, approved=approved)


def test_J_api_apply_blocks_unresolved(tmp_path, monkeypatch):
    import despiece.web.app as web
    import despiece.web.session_store as ss
    from despiece.web.session_store import SessionStore
    monkeypatch.setattr(ss, "ROOT", tmp_path / "ws")
    store = SessionStore()
    monkeypatch.setattr(web, "store", store)
    result = _scenario()
    s = store.create(project_name="J", source_filename="x.dxf")
    s.interpretation = result
    s.review = session_from_interpretation(result, reviewed_by=REVIEWER)
    for d in s.review.decisions:
        d.status = DecisionStatus.ACCEPTED
        d.acknowledge_assumptions = True
    store.save(s)
    c = TestClient(web.app)
    r = c.post(f"/api/sessions/{s.id}/apply", data={"reviewed_by": REVIEWER, "acknowledge_warnings": "true"})  # noqa: E501  # el enunciado no cabe en 100 sin cortar una palabra
    assert r.status_code == 409, r.text
    assert "UNRESOLVED" in r.text
    assert c.get(f"/api/sessions/{s.id}").json()["has_approved"] is False


def test_K_cli_review_apply_blocks_unresolved(tmp_path: Path):
    result = _scenario()
    session = session_from_interpretation(result, reviewed_by=REVIEWER)
    for d in session.decisions:
        d.status = DecisionStatus.ACCEPTED
        d.acknowledge_assumptions = True
    ip = save_interpretation(result, tmp_path / "i.json")
    rp = save_review(session, tmp_path / "r.json")
    out = tmp_path / "out"
    res = CliRunner().invoke(cli_app, ["review-apply", str(ip), str(rp), "-o", str(out), "--by", REVIEWER,  # noqa: E501  # el enunciado no cabe en 100 sin cortar una palabra
                                       "--acknowledge-warnings"])
    assert res.exit_code == 1, res.output
    assert not list(out.glob("*aprobada*"))


def test_L_v2_seal_still_verifies_for_bbs():
    from audit_paths import EXAMPLES

    from despiece.bbs.convert import load_bbs_rows, schedule_from_rows
    from despiece.validation import verify_bbs
    rows = load_bbs_rows(EXAMPLES / "real" / "1001.SDI")
    sch = schedule_from_rows(rows, project_name="UK", project_code="1001")
    ver = verify_bbs(rows, project_name="UK", schedule=sch, acknowledge_warnings=True)
    sealed = mark_schedule_approved(sch, reviewed_by=REVIEWER, verification=ver)
    assert approval_evidence_payload(sealed)["schema"] == SEAL_V2
    assert_approval_seal_valid(sealed)
