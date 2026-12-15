"""Pruebas negativas: intentar romper la aprobación y las huellas."""

from __future__ import annotations

from datetime import UTC
from pathlib import Path

import pytest

from despiece.bbs.convert import BbsGeometryError, bars_from_rows, schedule_from_rows
from despiece.bbs.rows import BbsRow
from despiece.bbs.sdi import load_sdi
from despiece.models.figures import RebarFigure
from despiece.models.review import ReviewValidationError
from despiece.validation import (
    mark_schedule_approved,
    schedule_content_hash,
    verify_schedule,
)
from despiece.validation.types import CheckResult, CheckSeverity, VerificationStatus

SDI = Path(__file__).resolve().parents[1] / "examples" / "real" / "1001.SDI"


def _two_schedules():
    rows = load_sdi(SDI)
    a = schedule_from_rows(rows, project_name="A")
    b = schedule_from_rows(rows, project_name="B")
    b.marks[0].quantity += 1
    return a, b


def test_cross_approval_with_foreign_report_is_rejected():
    a, b = _two_schedules()
    report_a = verify_schedule(a, acknowledge_warnings=True)
    assert report_a.approval_eligible
    assert report_a.content_hash != schedule_content_hash(b)

    with pytest.raises(ReviewValidationError, match="no corresponde"):
        mark_schedule_approved(b, reviewed_by="Ing. Pérez", verification=report_a)


def test_cross_project_same_bars_cannot_reuse_verification():
    """OBRA ALFA y OBRA BETA con mismas barras: hashes distintos; no cruzar informe."""
    rows = load_sdi(SDI)
    alfa = schedule_from_rows(rows, project_name="OBRA ALFA")
    beta = schedule_from_rows(rows, project_name="OBRA BETA")
    assert schedule_content_hash(alfa) != schedule_content_hash(beta)

    report_alfa = verify_schedule(alfa, acknowledge_warnings=True)
    assert report_alfa.approval_eligible
    with pytest.raises(ReviewValidationError, match="proyecto|no corresponde"):
        mark_schedule_approved(
            beta, reviewed_by="Ing. Pérez", verification=report_alfa
        )


def test_mark_notes_change_invalidates_hash_and_stale():
    a, _ = _two_schedules()
    report = verify_schedule(a, acknowledge_warnings=True)
    approved = mark_schedule_approved(
        a, reviewed_by="Ing. Pérez", verification=report
    )
    approved.marks[0].notes = "CAMBIAR: cortar a 2.5m — instr. post-aprobación"
    assert schedule_content_hash(approved) != approved.approval_content_hash
    check = verify_schedule(approved)
    assert check.status == VerificationStatus.BLOCKED
    assert any(c.code == "approval.stale" for c in check.checks)


def test_verified_at_is_in_report_hash():
    from datetime import datetime, timedelta

    from despiece.validation import (
        assert_verification_integrity,
        verification_report_hash,
    )

    a, _ = _two_schedules()
    report = verify_schedule(a, acknowledge_warnings=True)
    original = report.report_hash
    report.verified_at = datetime.now(UTC) - timedelta(days=365)
    assert verification_report_hash(report) != original
    with pytest.raises(ReviewValidationError, match="Integridad|report_hash"):
        assert_verification_integrity(report)


def test_approve_without_verification_is_impossible():
    a, _ = _two_schedules()
    with pytest.raises(TypeError):
        mark_schedule_approved(a, reviewed_by="Ing. Pérez")  # type: ignore[call-arg]


def test_tampered_report_blocked_check_still_eligible_is_rejected():
    a, _ = _two_schedules()
    report = verify_schedule(a, acknowledge_warnings=True)
    assert report.approval_eligible
    # Inyectar BLOCKED manteniendo approval_eligible=True (ataque)
    report.checks.append(
        CheckResult(
            code="attack.injected",
            title="Inyectado",
            severity=CheckSeverity.BLOCKED,
            message="BLOCKED INYECTADO",
        )
    )
    # No recalcular report_hash a propósito
    with pytest.raises(ReviewValidationError, match="inconsistente|Integridad|elegible"):
        mark_schedule_approved(a, reviewed_by="Ing. Pérez", verification=report)


def test_tampered_report_details_change_hash():
    a, _ = _two_schedules()
    report = verify_schedule(a, acknowledge_warnings=True)
    original = report.report_hash
    report.checks[0].details = {**report.checks[0].details, "tamper": True}
    from despiece.validation import verification_report_hash

    assert verification_report_hash(report) != original


def test_hook_change_invalidates_content_hash_and_stale():
    a, _ = _two_schedules()
    report = verify_schedule(a, acknowledge_warnings=True)
    approved = mark_schedule_approved(
        a, reviewed_by="Ing. Pérez", verification=report
    )
    # Mutar gancho tras aprobación
    fig = approved.marks[0].figure
    approved.marks[0].figure = RebarFigure(
        code=fig.code,
        legs=dict(fig.legs),
        hook_start_deg=180.0,
        hook_end_deg=fig.hook_end_deg,
        bend_angles_deg=list(fig.bend_angles_deg),
        description=fig.description,
    )
    assert schedule_content_hash(approved) != approved.approval_content_hash
    check = verify_schedule(approved)
    assert check.status == VerificationStatus.BLOCKED
    assert any(c.code == "approval.stale" for c in check.checks)


def test_bend_angle_change_invalidates_content_hash():
    a, _ = _two_schedules()
    h1 = schedule_content_hash(a)
    fig = a.marks[0].figure
    a.marks[0].figure = RebarFigure(
        code=fig.code,
        legs=dict(fig.legs),
        hook_start_deg=fig.hook_start_deg,
        hook_end_deg=fig.hook_end_deg,
        bend_angles_deg=[90.0, 135.0],
        description=fig.description,
    )
    assert schedule_content_hash(a) != h1


def test_anonymous_reviewers_rejected():
    a, _ = _two_schedules()
    report = verify_schedule(a, acknowledge_warnings=True)
    for anon in (
        "",
        "ingeniero",
        "Engineer",
        "N/D",
        "N/A",
        "anonymous",
        "none",
        "Unknown reviewer",
        "Usuario",
        "A",
        "12",
    ):
        with pytest.raises(ReviewValidationError, match="revisor|Identidad|caracteres"):
            mark_schedule_approved(a, reviewed_by=anon, verification=report)


def test_cleared_approval_hash_is_blocked_as_stale():
    a, _ = _two_schedules()
    report = verify_schedule(a, acknowledge_warnings=True)
    approved = mark_schedule_approved(
        a, reviewed_by="Ing. Pérez", verification=report
    )
    approved.approval_content_hash = ""
    check = verify_schedule(approved)
    assert check.status == VerificationStatus.BLOCKED


def test_file_weight_and_source_refs_in_hash():
    a, _ = _two_schedules()
    a.source_file_weight_kg = 22972.5
    h1 = schedule_content_hash(a)
    a.source_file_weight_kg = 1.0
    assert schedule_content_hash(a) != h1
    a.source_file_weight_kg = 22972.5
    a.marks[0].source_refs = ["tampered"]
    assert schedule_content_hash(a) != h1
    assert len(h1) == 64


def test_report_hash_differs_from_content_hash():
    a, _ = _two_schedules()
    report = verify_schedule(a, acknowledge_warnings=True)
    assert report.content_hash != report.report_hash
    assert len(report.report_hash) == 64


def test_partial_geometry_rejected_at_import():
    rows = [
        BbsRow(
            mark="99",
            element="RW1",
            size="H16",
            total=2,
            cut_mm=3000,
            shape="21",
            A=1000,
            B=1000,  # faltan C para U (mín. 3)
            source="excel",
        )
    ]
    with pytest.raises(BbsGeometryError, match="incompleta|parcial"):
        bars_from_rows(rows)


def test_empty_shape_not_invented_as_straight():
    rows = [
        BbsRow(
            mark="X1",
            element="RW1",
            size="H16",
            total=1,
            cut_mm=3000,
            shape="",  # inexistente — no asumir 00
            source="excel",
        )
    ]
    with pytest.raises(BbsGeometryError, match="vacío|explícito"):
        bars_from_rows(rows)


def test_explicit_00_still_allowed_as_straight():
    rows = [
        BbsRow(
            mark="X2",
            element="RW1",
            size="H16",
            total=1,
            cut_mm=3000,
            shape="00",
            source="excel",
        )
    ]
    bars = bars_from_rows(rows)
    assert len(bars) == 1
    code = str(
        bars[0].figure.code.value
        if hasattr(bars[0].figure.code, "value")
        else bars[0].figure.code
    )
    # UK 00 → FigureCode.STRAIGHT ("01"); cut se usa como A solo con código explícito
    assert code in {"00", "01"}
    assert abs(bars[0].figure.legs.get("A", 0) - 3.0) < 1e-9
