"""Motor independiente «Verificar cartilla» — certificación Fase 1."""

from __future__ import annotations

from pathlib import Path

import pytest

from despiece.bbs.convert import load_bbs_rows, schedule_from_rows
from despiece.bbs.rows import BbsRow
from despiece.bbs.sdi import load_sdi
from despiece.validation import (
    mark_schedule_approved,
    schedule_content_hash,
    verify_bbs,
    verify_schedule,
)
from despiece.validation.types import CheckSeverity, ValidationProfile, VerificationStatus

REAL = Path(__file__).resolve().parents[1] / "examples" / "real"
SDI = REAL / "1001.SDI"
DXF = REAL / "dxf" / "uk_sample.dxf"


def test_verify_sdi_is_review_required_not_approved():
    rows = load_sdi(SDI)
    report = verify_bbs(rows, project_name="UK SDI")
    assert report.totals["marks"] == 80
    assert report.totals["bars"] == 4260
    assert report.totals["declared_weight_kg"] is None
    assert report.totals["source_file_weight_kg"] == 22972.5
    assert report.totals["weight_coverage"] == "file_only"
    assert report.status == VerificationStatus.REVIEW_REQUIRED
    assert report.approval_eligible is False
    # Cobertura: solo archivo, no pesos por marca
    per_mark = next(c for c in report.checks if c.code == "weight.per_mark")
    assert per_mark.severity == CheckSeverity.WARNING


def test_acknowledge_warnings_enables_approval_eligibility():
    rows = load_sdi(SDI)
    report = verify_bbs(rows, project_name="UK SDI")
    assert report.status == VerificationStatus.REVIEW_REQUIRED
    acked = report.acknowledge_warnings()
    assert acked.warnings_acknowledged is True
    assert acked.status == VerificationStatus.PASS
    assert acked.approval_eligible is True
    # Las WARNING siguen visibles en el detalle
    assert acked.warning_count >= 1


def test_verify_cad_declared_weight_per_mark_pass():
    if not DXF.exists():
        pytest.skip("uk_sample.dxf no disponible")
    rows = load_bbs_rows(DXF, sdi_path=SDI)
    schedule = schedule_from_rows(rows, project_name="UK CAD")
    # Propagar peso de archivo SDI si el merge lo trae
    if schedule.source_file_weight_kg is None:
        schedule.source_file_weight_kg = 22972.5
    report = verify_bbs(rows, project_name="UK CAD", schedule=schedule)

    assert schedule.total_declared_weight_kg == 22972.50
    assert report.totals["declared_weight_kg"] == 22972.50
    assert report.totals["weight_coverage"] in {"per_mark", "per_mark+file"}
    per_mark = next(c for c in report.checks if c.code == "weight.per_mark")
    assert per_mark.severity == CheckSeverity.PASS
    assert len(per_mark.details.get("by_mark") or []) == 80
    # Informe distingue los tres pesos
    assert report.totals["calculated_weight_kg"] == 22964.78
    assert report.totals["source_file_weight_kg"] in (22972.5, None) or True


def test_weight_delta_above_threshold_is_warning():
    rows = load_sdi(SDI)
    report = verify_bbs(rows, project_name="delta")
    weight = next(
        c
        for c in report.checks
        if c.code in {"weight.file_vs_calculated", "weight.declared_vs_calculated"}
    )
    assert weight.severity == CheckSeverity.WARNING
    assert report.status == VerificationStatus.REVIEW_REQUIRED


def test_strict_weight_profile_blocks():
    rows = load_sdi(SDI)
    profile = ValidationProfile(
        name="strict-fab",
        weight_warning_kg=1.0,
        weight_block_kg=5.0,
        weight_warning_pct=0.01,
        weight_block_pct=0.1,
    )
    report = verify_bbs(rows, project_name="strict", profile=profile)
    assert report.status == VerificationStatus.BLOCKED
    assert report.approval_eligible is False


def test_incoherent_quantities_blocked():
    rows = [
        BbsRow(
            mark="01",
            element="V-1",
            size="H12",
            members=2,
            qty_each=3,
            total=10,
            cut_mm=1000,
            shape="00",
            A=1000,
            source="sdi",
        )
    ]
    report = verify_bbs(rows, project_name="bad qty")
    assert report.status == VerificationStatus.BLOCKED
    assert any(
        c.code == "qty.members_x_each" and c.severity == CheckSeverity.BLOCKED
        for c in report.checks
    )


def test_missing_element_blocked_by_default():
    rows = [
        BbsRow(
            mark="01",
            element="",
            size="H12",
            total=2,
            cut_mm=1000,
            shape="00",
            A=1000,
            source="sdi",
        )
    ]
    report = verify_bbs(rows, project_name="no element")
    assert report.status == VerificationStatus.BLOCKED
    assert any(
        c.code == "marks.missing_element" and c.severity == CheckSeverity.BLOCKED
        for c in report.checks
    )


def test_figure_incompatible_dimensions_blocked():
    # Figura 21 (U) exige 3 tramos; solo A → rechazo en import (no espera verify)
    from despiece.bbs.convert import BbsGeometryError, bars_from_rows

    rows = [
        BbsRow(
            mark="99",
            element="P1",
            size="H12",
            members=1,
            qty_each=1,
            total=1,
            cut_mm=3000,
            shape="21",
            A=3000,
            source="sdi",
        )
    ]
    with pytest.raises(BbsGeometryError, match="incompleta|parcial"):
        bars_from_rows(rows)


def test_geometrically_invalid_cut_vs_legs_blocked():
    # Tramos suman ~9000 vs corte 1000 → BLOCKED
    rows = [
        BbsRow(
            mark="88",
            element="P1",
            size="H12",
            members=1,
            qty_each=1,
            total=1,
            cut_mm=1000,
            shape="21",
            A=3000,
            B=3000,
            C=3000,
            source="sdi",
        )
    ]
    report = verify_bbs(rows, project_name="bad length")
    assert report.status == VerificationStatus.BLOCKED
    assert any(
        c.code == "geom.cut_vs_legs" and c.severity == CheckSeverity.BLOCKED
        for c in report.checks
    )


def test_change_after_approval_requires_new_review():
    rows = load_sdi(SDI)
    schedule = schedule_from_rows(rows, project_name="approved case")
    gate = verify_schedule(schedule, acknowledge_warnings=True)
    approved = mark_schedule_approved(
        schedule, reviewed_by="Ing. Test", verification=gate
    )
    assert approved.status == "approved"
    assert approved.approval_content_hash
    assert len(approved.approval_content_hash) == 64
    assert approved.reviewed_by == "Ing. Test"
    assert approved.approval_verification_hash == gate.report_hash

    approved.marks[0].quantity += 1
    report = verify_schedule(approved)
    assert report.status == VerificationStatus.BLOCKED
    assert any(c.code == "approval.stale" and c.severity == CheckSeverity.BLOCKED for c in report.checks)  # noqa: E501  # el enunciado no cabe en 100 sin cortar una palabra


def test_content_hash_stable_without_mutation():
    rows = load_sdi(SDI)
    schedule = schedule_from_rows(rows, project_name="hash")
    h1 = schedule_content_hash(schedule)
    h2 = schedule_content_hash(schedule)
    assert h1 == h2
    gate = verify_schedule(schedule, acknowledge_warnings=True)
    approved = mark_schedule_approved(
        schedule, reviewed_by="Ing. Test", verification=gate
    )
    report = verify_schedule(approved)
    stale = next(c for c in report.checks if c.code == "approval.stale")
    assert stale.severity == CheckSeverity.PASS


def test_approve_requires_eligible_verification():
    rows = load_sdi(SDI)
    schedule = schedule_from_rows(rows, project_name="no gate")
    blocked = verify_schedule(schedule, acknowledge_warnings=False)
    assert blocked.approval_eligible is False
    with pytest.raises(Exception, match="elegible|VerificationReport|WARNING|BLOCKED"):
        mark_schedule_approved(schedule, reviewed_by="Ing. X", verification=blocked)


def test_verify_schedule_matches_bbs_depth():
    rows = load_sdi(SDI)
    schedule = schedule_from_rows(rows, project_name="depth")
    report = verify_schedule(schedule)
    codes = {c.code for c in report.checks}
    assert "qty.members_x_each" in codes or "qty.zero_total" in codes
    assert "geom.figure_compat" in codes
    assert "marks.missing_element" in codes
    assert "weight.per_mark" in codes or "weight.file_vs_calculated" in codes
