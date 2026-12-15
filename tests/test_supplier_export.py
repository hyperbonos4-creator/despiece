"""Exportación a proveedor: formato + gate de fabricación."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from despiece.bbs.convert import schedule_from_rows
from despiece.bbs.sdi import load_sdi
from despiece.export.supplier import (
    DRAFT_FABRICATION_LABEL,
    assert_supplier_export_allowed,
    export_supplier_bundle,
    export_supplier_json,
    schedule_to_supplier_rows,
)
from despiece.geometry.figures_factory import straight
from despiece.models.bar import BarInstance
from despiece.models.review import ReviewValidationError
from despiece.schedule.builder import build_schedule
from despiece.validation import mark_schedule_approved, verify_schedule

SDI = Path(__file__).resolve().parents[1] / "examples" / "real" / "1001.SDI"


def test_supplier_rows_use_cm():
    bars = [
        BarInstance(
            diameter_code="#4",
            figure=straight(2.90),
            quantity=10,
            element_id="Z-1",
        )
    ]
    schedule = build_schedule(bars, project_name="Prov")
    rows = schedule_to_supplier_rows(schedule, length_unit="cm")
    assert rows[0]["A"] == 290.0
    assert rows[0]["Longitud"] == 290.0
    assert rows[0]["Cantidad"] == 10


def test_supplier_bundle_draft_marked_no_fabricar(tmp_path):
    bars = [
        BarInstance(
            diameter_code="#5",
            figure=straight(5.8, hooks="both"),
            quantity=4,
            element_id="V-1",
        )
    ]
    schedule = build_schedule(bars, project_name="Demo Prov", supplier="Ternium")
    paths = export_supplier_bundle(schedule, tmp_path, stem="demo")
    assert paths["excel"].exists()
    assert paths["csv"].exists()
    assert paths["json"].exists()
    csv_text = paths["csv"].read_text(encoding="utf-8")
    assert "Posicion" in csv_text
    assert "Diametro" in csv_text
    assert DRAFT_FABRICATION_LABEL in csv_text or "NO FABRICAR" in csv_text

    payload = json.loads(paths["json"].read_text(encoding="utf-8"))
    assert payload["fabrication_allowed"] is False
    assert payload["status"] == DRAFT_FABRICATION_LABEL
    assert payload["export_package_hash"]
    assert len(payload["export_package_hash"]) == 64


def test_approved_then_mutated_notes_cannot_export(tmp_path):
    rows = load_sdi(SDI)
    schedule = schedule_from_rows(rows, project_name="Export Gate", supplier="Acero SA")
    report = verify_schedule(schedule, acknowledge_warnings=True)
    approved = mark_schedule_approved(
        schedule, reviewed_by="Ing. Pérez", verification=report
    )
    # Pedido válido primero
    paths = export_supplier_bundle(approved, tmp_path / "ok", stem="ok")
    payload = json.loads(paths["json"].read_text(encoding="utf-8"))
    assert payload["fabrication_allowed"] is True
    assert payload["status"] == "APPROVED"
    assert payload["approval_content_hash"] == approved.approval_content_hash

    approved.marks[0].notes = "CAMBIO POST-APROBACIÓN"
    with pytest.raises(ReviewValidationError, match="cambió después|No se permite exportar"):
        export_supplier_bundle(approved, tmp_path / "bad", stem="bad")


def test_approved_supplier_override_rejected(tmp_path):
    rows = load_sdi(SDI)
    schedule = schedule_from_rows(rows, project_name="Prov Gate", supplier="Acero SA")
    report = verify_schedule(schedule, acknowledge_warnings=True)
    approved = mark_schedule_approved(
        schedule, reviewed_by="Ing. Pérez", verification=report
    )
    with pytest.raises(ReviewValidationError, match="proveedor"):
        export_supplier_bundle(
            approved,
            tmp_path,
            stem="x",
            supplier_name="Otro Proveedor",
        )


def test_approved_missing_approval_hash_rejected(tmp_path):
    rows = load_sdi(SDI)
    schedule = schedule_from_rows(rows, project_name="Hashless", supplier="Acero SA")
    report = verify_schedule(schedule, acknowledge_warnings=True)
    approved = mark_schedule_approved(
        schedule, reviewed_by="Ing. Pérez", verification=report
    )
    approved.approval_content_hash = ""
    with pytest.raises(ReviewValidationError, match="datos de aprobación|completos"):
        assert_supplier_export_allowed(approved)


def test_prepared_by_in_content_hash():
    from despiece.validation import schedule_content_hash

    rows = load_sdi(SDI)
    a = schedule_from_rows(rows, project_name="Prep", supplier="S")
    a.prepared_by = "Alice"
    h1 = schedule_content_hash(a)
    a.prepared_by = "Bob"
    assert schedule_content_hash(a) != h1


def test_stale_gate_cannot_export_mutated_schedule(tmp_path):
    """Un gate obtenido antes de mutar no puede usarse para saltarse el control.

    Los exportadores individuales ya no aceptan gate externo; siempre revalidan.
    """
    rows = load_sdi(SDI)
    schedule = schedule_from_rows(rows, project_name="Stale Gate", supplier="Acero SA")
    report = verify_schedule(schedule, acknowledge_warnings=True)
    approved = mark_schedule_approved(
        schedule, reviewed_by="Ing. Pérez", verification=report
    )
    gate = assert_supplier_export_allowed(approved)
    assert gate.fabrication_allowed is True

    approved.marks[0].notes = "mutado tras obtener gate"
    # El gate antiguo queda obsoleto; exportar debe fallar al revalidar.
    with pytest.raises(ReviewValidationError, match="cambió después|No se permite exportar"):
        export_supplier_json(
            approved,
            tmp_path / "stale_gate.json",
            supplier_name=gate.supplier_name,
        )


def test_reviewed_by_change_blocks_export(tmp_path):
    rows = load_sdi(SDI)
    schedule = schedule_from_rows(rows, project_name="Reviewer Gate", supplier="Acero SA")
    report = verify_schedule(schedule, acknowledge_warnings=True)
    approved = mark_schedule_approved(
        schedule, reviewed_by="Ing. Pérez", verification=report
    )
    approved.reviewed_by = "Revisor Falso"
    with pytest.raises(ReviewValidationError, match="cambió después|No se permite exportar"):
        export_supplier_bundle(approved, tmp_path, stem="fake_rev")


def test_fake_approval_verification_hash_rejected(tmp_path):
    rows = load_sdi(SDI)
    schedule = schedule_from_rows(rows, project_name="Fake Digest", supplier="Acero SA")
    report = verify_schedule(schedule, acknowledge_warnings=True)
    approved = mark_schedule_approved(
        schedule, reviewed_by="Ing. Pérez", verification=report
    )
    approved.approval_verification_hash = "not-a-real-digest"
    with pytest.raises(ReviewValidationError, match="Evidencia|SHA-256|inválid"):
        export_supplier_bundle(approved, tmp_path, stem="fake_hash")


def test_forged_hex64_verification_hash_blocked_by_seal(tmp_path):
    """Digest hex de 64 (p.ej. a×64) sin sello válido → no fabricar."""
    rows = load_sdi(SDI)
    schedule = schedule_from_rows(rows, project_name="Forge Digest", supplier="Acero SA")
    report = verify_schedule(schedule, acknowledge_warnings=True)
    approved = mark_schedule_approved(
        schedule, reviewed_by="Ing. Pérez", verification=report
    )
    approved.approval_verification_hash = "a" * 64
    with pytest.raises(ReviewValidationError, match="[Ss]ello|alterada|inválido"):
        export_supplier_bundle(approved, tmp_path, stem="forge64")


def test_revisor_forged_with_recomputed_content_hash_blocked(tmp_path):
    """Cambiar revisor y recalcular approval_content_hash público → sello falla."""
    from despiece.validation import schedule_content_hash

    rows = load_sdi(SDI)
    schedule = schedule_from_rows(rows, project_name="Forge Reviewer", supplier="Acero SA")
    report = verify_schedule(schedule, acknowledge_warnings=True)
    approved = mark_schedule_approved(
        schedule, reviewed_by="Ing. Pérez", verification=report
    )
    approved.reviewed_by = "Revisor Falso"
    approved.approval_content_hash = schedule_content_hash(approved)
    with pytest.raises(ReviewValidationError, match="[Ss]ello|alterada|inválido"):
        export_supplier_json(approved, tmp_path / "forge_rev.json")


def test_approve_requires_approval_secret(monkeypatch):
    from despiece.validation.approval_seal import APPROVAL_SECRET_ENV

    monkeypatch.delenv(APPROVAL_SECRET_ENV, raising=False)
    rows = load_sdi(SDI)
    schedule = schedule_from_rows(rows, project_name="No Secret", supplier="Acero SA")
    report = verify_schedule(schedule, acknowledge_warnings=True)
    with pytest.raises(ReviewValidationError, match=APPROVAL_SECRET_ENV):
        mark_schedule_approved(
            schedule, reviewed_by="Ing. Pérez", verification=report
        )


def test_cli_export_proveedor_blocks_stale_approved(tmp_path):
    from typer.testing import CliRunner

    from despiece.cli import app

    rows = load_sdi(SDI)
    schedule = schedule_from_rows(rows, project_name="CLI Gate", supplier="Acero SA")
    report = verify_schedule(schedule, acknowledge_warnings=True)
    approved = mark_schedule_approved(
        schedule, reviewed_by="Ing. Pérez", verification=report
    )
    approved.marks[0].notes = "mutado tras aprobación"
    cartilla = tmp_path / "stale.json"
    cartilla.write_text(approved.model_dump_json(), encoding="utf-8")

    runner = CliRunner()
    result = runner.invoke(
        app,
        ["export-proveedor", str(cartilla), "--out", str(tmp_path / "out")],
    )
    assert result.exit_code == 2
    assert "Exportación bloqueada" in result.stdout or "cambió" in result.stdout
