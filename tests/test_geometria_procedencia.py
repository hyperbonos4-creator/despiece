"""La geometría importada y la resolución cubren la misma figura física."""

from __future__ import annotations

from pathlib import Path

import pytest
from audit_paths import REVIEWER

from despiece.bbs.convert import load_bbs_rows, schedule_from_rows
from despiece.models.bar import BarMark
from despiece.models.figures import RebarFigure
from despiece.models.review import ReviewValidationError
from despiece.models.schedule import Schedule
from despiece.validation import mark_schedule_approved, verify_schedule
from despiece.validation.approval_seal import (
    SEAL_V2,
    SEAL_V3,
    approval_evidence_payload,
    assert_approval_seal_valid,
    assert_approved_export_integrity,
)
from despiece.validation.artifacts import sha256_file
from despiece.validation.geometry_review import (
    accept_cut_length,
    correct_geometry,
    pending_geometry_marks,
)
from despiece.validation.origin import ORIGIN_BBS, assert_provenance, attach_provenance
from despiece.validation.types import VerificationStatus

ROOT = Path(__file__).resolve().parents[1]
SDI = ROOT / "examples" / "real" / "1001.SDI"
CASA_XLSX = (
    ROOT / "examples" / "real" / "CASA_DESPIECE_TEST_001" / "03_DESPIECE" / "cartilla_maestra.xlsx"
)
_V2_KEYS = {
    "status",
    "project_name",
    "project_code",
    "reviewed_by",
    "approved_at",
    "approval_engine_version",
    "approval_content_hash",
    "approval_verification_hash",
    "approval_verification_status",
    "artifact_hashes",
    "schema",
}


def _mark(
    mark: str,
    code: str,
    legs: dict[str, float],
    cut: float,
    link: str,
    **figure: object,
) -> BarMark:
    return BarMark(
        mark=mark,
        link_id=link,
        diameter_code="#4",
        figure=RebarFigure(code=code, legs=legs, **figure),  # type: ignore[arg-type]
        cut_length_m=cut,
        quantity=1,
        element_ids=["E1"],
    )


def _imported(*marks: BarMark) -> Schedule:
    schedule = Schedule(project_name="OBRA", project_code="P", marks=list(marks))
    attach_provenance(schedule, origin_type=ORIGIN_BBS, project_id="P")
    return schedule


def _approve(schedule: Schedule) -> Schedule:
    report = verify_schedule(schedule, acknowledge_warnings=True)
    return mark_schedule_approved(schedule, reviewed_by=REVIEWER, verification=report)


def _figure(mark: BarMark) -> str:
    code = mark.figure.code
    return str(code.value if hasattr(code, "value") else code)


def test_a_figure_11_leg_change_is_detected_before_approval():
    schedule = _imported(_mark("N1", "11", {"A": 1.0, "B": 0.5}, 1.5, "N1::E1::1"))
    schedule.marks[0].figure.legs["B"] = 0.9
    report = verify_schedule(schedule, acknowledge_warnings=True)
    assert report.approval_eligible
    with pytest.raises(ReviewValidationError, match="GEOMETRY_CORRECTION_REQUIRED"):
        mark_schedule_approved(schedule, reviewed_by=REVIEWER, verification=report)


def test_b_figure_21_leg_change_requires_a_verifiable_correction():
    schedule = _imported(_mark("N2", "21", {"A": 0.6, "B": 9.6, "C": 0.6}, 10.8, "N2::E1::1"))
    schedule.marks[0].figure.legs["A"] = 0.9
    schedule.marks[0].figure.legs["B"] = 9.3
    with pytest.raises(ReviewValidationError, match="GEOMETRY_CORRECTION_REQUIRED"):
        _approve(schedule)


def test_c_shape51_hook_change_invalidates_the_resolution():
    schedule = _imported(
        _mark("M2", "51", {"A": 0.17, "B": 0.17}, 0.84, "M2::E1::1", hook_end_deg=90)
    )
    accept_cut_length(schedule, "M2", reviewer=REVIEWER, reason="Acepto el gancho de 90 grados")
    assert pending_geometry_marks(schedule) == []
    schedule.marks[0].figure.hook_end_deg = 180
    assert pending_geometry_marks(schedule) == ["M2"]
    with pytest.raises(ReviewValidationError, match="GEOMETRY_REVIEW_REQUIRED"):
        _approve(schedule)


def test_d_bend_angles_invalidate_the_resolution():
    schedule = _imported(
        _mark(
            "M2",
            "51",
            {"A": 0.17, "B": 0.17},
            0.84,
            "M2::E1::1",
            bend_angles_deg=[90.0],
        )
    )
    accept_cut_length(schedule, "M2", reviewer=REVIEWER, reason="Acepto el ángulo importado")
    schedule.marks[0].figure.bend_angles_deg = [135.0]
    assert "M2" in pending_geometry_marks(schedule)


def test_e_start_hook_invalidates_the_resolution():
    schedule = _imported(
        _mark("M2", "51", {"A": 0.17, "B": 0.17}, 0.84, "M2::E1::1", hook_start_deg=90)
    )
    accept_cut_length(schedule, "M2", reviewer=REVIEWER, reason="Acepto el gancho inicial")
    schedule.marks[0].figure.hook_start_deg = 180
    assert "M2" in pending_geometry_marks(schedule)


def test_f_end_hook_invalidates_the_resolution():
    schedule = _imported(
        _mark("M2", "51", {"A": 0.17, "B": 0.17}, 0.84, "M2::E1::1", hook_end_deg=90)
    )
    accept_cut_length(schedule, "M2", reviewer=REVIEWER, reason="Acepto el gancho final")
    schedule.marks[0].figure.hook_end_deg = 180
    assert "M2" in pending_geometry_marks(schedule)


def test_g_leg_sequence_is_detected_when_developed_length_stays():
    schedule = _imported(_mark("N2", "21", {"A": 0.6, "B": 9.6, "C": 0.6}, 10.735, "N2::E1::1"))
    before = schedule.provenance["imported_document"]["marks"][0]["geometry"]["leg_sequence"]
    schedule.marks[0].figure.legs["A"] = 0.9
    schedule.marks[0].figure.legs["B"] = 9.3
    after = [0.9, 9.3, 0.6]
    assert before != after
    assert abs(sum(before) - sum(after)) < 1e-9
    with pytest.raises(ReviewValidationError, match="GEOMETRY_CORRECTION_REQUIRED"):
        _approve(schedule)


def test_h_resolution_does_not_authorize_another_row_with_the_same_mark():
    schedule = _imported(
        _mark("M2", "51", {"A": 0.17, "B": 0.17}, 0.84, "M2::fila-1"),
        _mark("M2", "51", {"A": 0.17, "B": 0.17}, 0.84, "M2::fila-2"),
    )
    accept_cut_length(
        schedule, "M2", reviewer=REVIEWER, reason="Solo la primera fila", row_id="M2::fila-1"
    )
    assert pending_geometry_marks(schedule) == ["M2"]
    donor = schedule.geometry_resolutions[0]
    copied = dict(donor)
    copied["row_id"] = "M2::fila-2"
    schedule.geometry_resolutions = [donor, copied]
    assert pending_geometry_marks(schedule) == ["M2"]
    with pytest.raises(ReviewValidationError, match="varias filas"):
        accept_cut_length(schedule, "M2", reviewer=REVIEWER, reason="Ambiguo")


def test_i_geometry_edit_after_approval_stops_verifying():
    schedule = _imported(_mark("N1", "11", {"A": 1.0, "B": 0.5}, 1.5, "N1::E1::1"))
    sealed = _approve(schedule)
    assert_approval_seal_valid(sealed)
    sealed.marks[0].figure.legs["B"] = 0.9
    check = verify_schedule(sealed)
    assert check.status == VerificationStatus.BLOCKED
    assert any(item.code == "approval.stale" for item in check.checks)
    with pytest.raises(ReviewValidationError, match="cambió después"):
        assert_approved_export_integrity(sealed)


def test_j_explicit_geometry_correction_then_allows_approval():
    schedule = _imported(_mark("N1", "11", {"A": 1.0, "B": 0.5}, 1.5, "N1::E1::1"))
    imported = schedule.model_copy(deep=True).provenance["imported_document"]
    schedule.marks[0].figure.legs["B"] = 0.9
    with pytest.raises(ReviewValidationError, match="GEOMETRY_CORRECTION_REQUIRED"):
        _approve(schedule)
    correct_geometry(
        schedule,
        "N1",
        reviewer=REVIEWER,
        reason="El plano revisado trae B = 0,90 m",
        evidence="Croquis firmado del ingeniero, detalle 3",
    )
    sealed = _approve(schedule)
    assert sealed.status == "approved"
    assert sealed.provenance["imported_document"]["marks"][0]["geometry"]["legs"]["B"] == 0.5
    assert sealed.marks[0].figure.legs["B"] == 0.9
    assert imported["marks"][0]["geometry"]["legs"]["B"] == 0.5
    assert len(sealed.geometry_corrections) == 1


def test_k_historical_v2_and_v3_payloads_stay_compatible():
    schedule = _imported(_mark("N1", "01", {"A": 2.0}, 2.0, "N1::E1::1"))
    sealed = _approve(schedule)
    assert sealed.approval_seal_schema in {"", SEAL_V2}
    assert_approval_seal_valid(sealed)
    payload = approval_evidence_payload(sealed)
    assert payload["schema"] == SEAL_V2
    assert set(payload) == _V2_KEYS
    sealed.approval_seal_schema = SEAL_V3
    sealed.reconciliation_manifest = {"specs": []}
    v3 = approval_evidence_payload(sealed)
    assert v3["schema"] == SEAL_V3
    assert set(v3) == _V2_KEYS | {"reconciliation_manifest_hash"}
    historical = Schedule(project_name="HISTORICA")
    assert_provenance(historical)


def test_repro_1001_figure_11_and_21_leg_edits_block_approval():
    schedule = schedule_from_rows(
        load_bbs_rows(SDI), project_name="1001", project_code="1001", source_file=SDI
    )
    assert schedule.provenance["source_file_sha256"] == sha256_file(SDI)
    figure_11 = next(mark for mark in schedule.marks if mark.mark == "34" and _figure(mark) == "11")
    assert figure_11.figure.legs["A"] == pytest.approx(0.35)
    assert figure_11.figure.legs["B"] == pytest.approx(11.65)
    figure_11.figure.legs["B"] = 12.05
    with pytest.raises(ReviewValidationError, match="GEOMETRY_CORRECTION_REQUIRED"):
        _approve(schedule)

    fresh = schedule_from_rows(
        load_bbs_rows(SDI), project_name="1001", project_code="1001", source_file=SDI
    )
    figure_21 = next(mark for mark in fresh.marks if mark.mark == "02" and _figure(mark) == "21")
    assert figure_21.figure.legs["A"] == pytest.approx(0.6)
    figure_21.figure.legs["A"] = 0.9
    figure_21.figure.legs["B"] = 9.3
    with pytest.raises(ReviewValidationError, match="GEOMETRY_CORRECTION_REQUIRED"):
        _approve(fresh)


def test_repro_casa_shape51_hook_is_part_of_the_resolution():
    schedule = schedule_from_rows(
        load_bbs_rows(CASA_XLSX),
        project_name="CASA",
        project_code="CASA",
        source_file=CASA_XLSX,
    )
    assert schedule.provenance["source_file_name"] == "cartilla_maestra.xlsx"
    for mark in schedule.marks:
        if mark.mark in {"M002", "M004"}:
            mark.figure.hook_end_deg = 90
    for mark in ("M002", "M004"):
        accept_cut_length(
            schedule, mark, reviewer=REVIEWER, reason="Acepto el gancho de 90 grados"
        )
    assert pending_geometry_marks(schedule) == []
    for mark in schedule.marks:
        if mark.mark in {"M002", "M004"}:
            mark.figure.hook_end_deg = 180
            mark.figure.bend_angles_deg = [135.0]
    assert set(pending_geometry_marks(schedule)) == {"M002", "M004"}
    for mark in ("M002", "M004"):
        accept_cut_length(
            schedule, mark, reviewer=REVIEWER, reason="Vuelvo a aceptar la geometría escrita"
        )
    with pytest.raises(ReviewValidationError, match="GEOMETRY_CORRECTION_REQUIRED"):
        _approve(schedule)


def test_bend_radius_enters_the_canonical_geometry_when_present():
    from despiece.models.reconciliation import canonical_geometry

    plain = RebarFigure(code="11", legs={"A": 1.0, "B": 0.5})
    assert "bend_radii_mm" not in canonical_geometry(plain)
    object.__setattr__(plain, "bend_radii_mm", [0.02, 0.02])
    assert canonical_geometry(plain)["bend_radii_mm"] == [0.02, 0.02]
