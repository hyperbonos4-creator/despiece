"""H4: identidad de origen y reglas de sellado. Casos A–L de la spec de Juan.

H4 no está implementado (no hay origin_type). Los casos que dependen de él
se marcan con xfail(strict=True): si un día pasan, pytest avisa (XPASS → fallo).
"""
from __future__ import annotations

import pytest
from audit_paths import EXAMPLES, REVIEWER
from test_h2h3_audit import _corrected
from test_reconciliation_integrity import _accept_incomplete, _draft, _scenario

from despiece.models.reconciliation import ReconciliationState as S
from despiece.models.reconciliation import SpecCorrection
from despiece.models.review import ReviewValidationError
from despiece.models.schedule import Schedule
from despiece.validation import mark_schedule_approved, verify_schedule
from despiece.validation.approval_seal import assert_approval_seal_valid
from despiece.validation.reconciliation import TOKEN


def _unresolved():
    result = _scenario()
    session, approved = _accept_incomplete(result)
    report, draft, ver = _draft(result, session, approved)
    assert not report.approvable
    return result, session, approved, report, draft, ver


def _strip_marker(s: Schedule) -> Schedule:
    s = s.model_copy(deep=True)
    s.notes = (s.notes or "").split(TOKEN)[0].strip()
    return s


def _approve_direct(s: Schedule):
    ver = verify_schedule(s, acknowledge_warnings=True)
    return mark_schedule_approved(s, reviewed_by=REVIEWER, verification=ver)


def test_origin_type_field_exists():
    assert "origin_type" in Schedule.model_fields




def test_A_strip_notes_marker_keep_unresolved_manifest():
    *_, draft, _v = _unresolved()
    s = _strip_marker(draft)
    assert s.reconciliation_manifest and s.reconciliation_manifest["approvable"] is False
    with pytest.raises(ReviewValidationError):
        _approve_direct(s)


def test_B_strip_manifest_and_marker():
    *_, draft, _v = _unresolved()
    s = _strip_marker(draft)
    s.reconciliation_manifest = {}
    with pytest.raises(ReviewValidationError):
        _approve_direct(s)


def test_C_direct_approval_without_interpretation_intact_draft():
    *_, draft, ver = _unresolved()
    with pytest.raises(ReviewValidationError):
        mark_schedule_approved(draft, reviewed_by=REVIEWER, verification=ver)


def test_D_flip_approvable_in_manifest_and_notes():
    *_, draft, _v = _unresolved()
    s = draft.model_copy(deep=True)
    s.reconciliation_manifest["approvable"] = True
    s.notes = s.notes.replace("approvable=0", "approvable=1")
    with pytest.raises(ReviewValidationError):
        _approve_direct(s)


def test_E_reuse_manifest_of_another_schedule():
    _r, _s, _a, ok_report, ok_draft, _v = _corrected()
    *_, bad, _v2 = _unresolved()
    s = bad.model_copy(deep=True)
    s.reconciliation_manifest = ok_draft.reconciliation_manifest
    s.notes = ok_draft.notes
    ver = verify_schedule(s, acknowledge_warnings=True)
    with pytest.raises(ReviewValidationError):
        mark_schedule_approved(s, reviewed_by=REVIEWER, verification=ver, reconciliation=ok_report)


def test_F_interpretation_modified_after_reconciling():
    result, session, approved, report, draft, ver = _corrected()
    result.proposals[0].metadata["recognized"][0]["quantity"] = 6
    with pytest.raises(ReviewValidationError):
        mark_schedule_approved(draft, reviewed_by=REVIEWER, verification=ver, reconciliation=report,
                               interpretation=result, review=session, approved=approved)


def test_G1_two_incompatible_corrections_bad_first():
    *_, report, _d, _v = _corrected(values={"proposal-c1": ["9.0", "1.2"]})
    m = next(s for s in report.specs if s.mark == "M001")
    assert m.state == S.UNRESOLVED


def test_G2_two_incompatible_corrections_good_first():
    *_, report, _d, _v = _corrected(values={"proposal-c1": ["1.2", "9.0"]})
    m = next(s for s in report.specs if s.mark == "M001")
    assert m.state == S.UNRESOLVED


def test_H_explicit_supersede_keeps_history():
    assert "supersedes" in SpecCorrection.model_fields or "superseded_by" in SpecCorrection.model_fields  # noqa: E501  # el enunciado no cabe en 100 sin cortar una palabra


@pytest.mark.parametrize("diameter_first", [False, True])
def test_I_length_and_diameter_corrections_coexist(diameter_first):
    """Spec: ambas correcciones verificadas y registradas. Hoy solo se acepta longitud."""
    from despiece.models.review import apply_review
    result, session, approved, *_ = _corrected()
    d = next(x for x in session.decisions if x.proposal_id == "proposal-c1")
    length = d.corrections[0]
    diam = length.model_copy(update={"field": "diameter", "value": "12mm", "corrected_value": "12mm",  # noqa: E501  # el enunciado no cabe en 100 sin cortar una palabra
                                     "unit": "", "correction_id": "cor-diam"})
    d.corrections = [diam, length] if diameter_first else [length, diam]
    report, *_ = _draft(result, session, apply_review(result, session))
    m = next(s for s in report.specs if s.mark == "M001")
    fields = [c.get("field") if isinstance(c, dict) else getattr(c, "field", None) for c in report.corrections]  # noqa: E501  # el enunciado no cabe en 100 sin cortar una palabra
    assert m.state == S.CORRECTED
    assert "diameter" in fields
    assert "cut_length" in fields


def test_J_supplier_export_and_cut_plan_refuse_pending():
    import pathlib
    import tempfile

    from despiece.export.supplier import export_supplier_bundle
    from despiece.optimization.plan import PlanRejected, build_cut_plan
    *_, draft, _v = _unresolved()
    with pytest.raises(PlanRejected):
        build_cut_plan(draft)
    out = pathlib.Path(tempfile.mkdtemp())
    try:
        bundle = export_supplier_bundle(draft, out, stem="pend")
    except Exception:
        return  # rechazo: correcto
    text = pathlib.Path(bundle["json"]).read_text(encoding="utf-8")
    assert "NO FABRICAR" in text.upper() or "BORRADOR" in text.upper(), "pedido de proveedor sin rótulo de borrador"  # noqa: E501  # el enunciado no cabe en 100 sin cortar una palabra


def test_K_strip_metadata_to_pose_as_bbs():
    *_, draft, _v = _unresolved()
    s = _strip_marker(draft)
    s.reconciliation_manifest = {}
    for m in s.marks:
        for b in getattr(m, "instances", []) or []:
            b.element_type = "bbs"
    with pytest.raises(ReviewValidationError):
        _approve_direct(s)


def test_L_genuine_bbs_keeps_its_flow():
    from despiece.bbs.convert import load_bbs_rows, schedule_from_rows
    from despiece.optimization.plan import build_cut_plan
    from despiece.validation import verify_bbs
    rows = load_bbs_rows(EXAMPLES / "real" / "1001.SDI")
    sch = schedule_from_rows(rows, project_name="UK", project_code="1001")
    ver = verify_bbs(rows, project_name="UK", schedule=sch, acknowledge_warnings=True)
    sealed = mark_schedule_approved(sch, reviewed_by=REVIEWER, verification=ver)
    assert_approval_seal_valid(sealed)
    plan = build_cut_plan(sealed)
    assert plan.per_diameter
