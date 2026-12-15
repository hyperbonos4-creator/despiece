"""Huecos que quedaron después de la primera pasada de la auditoría."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from test_h4_audit import REVIEWER, _strip_marker, _unresolved
from typer.testing import CliRunner

from despiece.bbs.convert import load_bbs_rows, schedule_from_rows
from despiece.cli import app as cli_app
from despiece.export.json_export import export_schedule_json
from despiece.export.supplier import export_supplier_bundle
from despiece.models.review import ReviewValidationError
from despiece.optimization.plan import PlanRejected, build_cut_plan
from despiece.validation import mark_schedule_approved, verify_schedule
from despiece.validation.geometry_review import (
    accept_cut_length,
    pending_geometry_marks,
)

RUNNER = CliRunner()
CASA_JSON = (
    Path(__file__).resolve().parents[1]
    / "examples"
    / "real"
    / "CASA_DESPIECE_TEST_001"
    / "03_DESPIECE"
    / "cartilla_maestra.json"
)


def _strip_origin(schedule):
    """Quita origen, registro, manifiesto y el marcador de las notas."""
    schedule = _strip_marker(schedule)
    schedule.origin_type = ""
    schedule.provenance = {}
    schedule.reconciliation_manifest = {}
    return schedule


def test_stripped_derived_schedule_cannot_be_sealed_directly():
    *_, draft, _verification = _unresolved()
    stripped = _strip_origin(draft)
    assert stripped.origin_type == ""
    assert not stripped.provenance
    fresh = verify_schedule(stripped, acknowledge_warnings=True)
    with pytest.raises(ReviewValidationError, match="PROVENANCE_REQUIRED"):
        mark_schedule_approved(stripped, reviewed_by=REVIEWER, verification=fresh)


def test_stripped_derived_schedule_cli_api_web_and_export(tmp_path, monkeypatch):
    *_, draft, _verification = _unresolved()
    stripped = _strip_origin(draft)
    path = export_schedule_json(stripped, tmp_path / "stripped_derived.json")

    cli = RUNNER.invoke(
        cli_app,
        [
            "aprobar-bbs",
            str(path),
            "--by",
            REVIEWER,
            "--acknowledge-warnings",
            "-o",
            str(tmp_path / "out"),
        ],
    )
    assert cli.exit_code != 0
    assert "Traceback" not in cli.output
    assert "PROVENANCE_REQUIRED" in cli.output
    plan = RUNNER.invoke(
        cli_app, ["plan-corte", str(path), "-o", str(tmp_path / "plan")]
    )
    assert plan.exit_code != 0

    with pytest.raises(PlanRejected):
        build_cut_plan(stripped)
    bundle = export_supplier_bundle(stripped, tmp_path / "pedido", stem="pend")
    text = Path(bundle["json"]).read_text(encoding="utf-8").upper()
    assert "NO FABRICAR" in text or "BORRADOR" in text

    import despiece.web.app as web
    import despiece.web.session_store as store_mod

    monkeypatch.setattr(store_mod, "ROOT", tmp_path / "ws")
    monkeypatch.setattr(web, "store", store_mod.SessionStore())
    session = web.store.create(project_name="strip", source_filename="stripped.json")
    session.schedule = stripped
    web.store.save(session)
    client = TestClient(web.app)
    approved = client.post(
        f"/api/sessions/{session.id}/approve-bbs",
        data={"reviewed_by": REVIEWER, "acknowledge_warnings": "true"},
    )
    assert approved.status_code == 400
    assert "PROVENANCE_REQUIRED" in approved.text
    cut = client.post(f"/api/sessions/{session.id}/plan-corte")
    assert cut.status_code == 409


def _casa_without_notes():
    rows = load_bbs_rows(CASA_JSON)
    schedule = schedule_from_rows(rows, project_name="CASA", project_code="CASA")
    for mark in schedule.marks:
        mark.notes = ""
    return schedule


def test_shape51_without_notes_stays_unresolved_until_geometry_resolution():
    schedule = _casa_without_notes()
    pending = pending_geometry_marks(schedule)
    assert set(pending) == {"M002", "M004"}
    report = verify_schedule(schedule, acknowledge_warnings=True)
    assert report.approval_eligible
    assert any(check.code == "geom.shape51_review" for check in report.checks)
    with pytest.raises(ReviewValidationError, match="GEOMETRY_REVIEW_REQUIRED"):
        mark_schedule_approved(schedule, reviewed_by=REVIEWER, verification=report)
    for mark in ("M002", "M004"):
        accept_cut_length(
            schedule,
            mark,
            reviewer=REVIEWER,
            reason="Acepto la longitud de corte ya escrita en la cartilla",
        )
    assert pending_geometry_marks(schedule) == []
    again = verify_schedule(schedule, acknowledge_warnings=True)
    sealed = mark_schedule_approved(schedule, reviewed_by=REVIEWER, verification=again)
    assert sealed.status == "approved"
    legs = {
        mark.mark: set(mark.figure.legs)
        for mark in sealed.marks
        if mark.mark in {"M002", "M004"}
    }
    assert legs["M002"] == {"A", "B"}
    assert legs["M004"] == {"A", "B"}


def test_shape51_cleared_notes_blocked_on_cli_and_web(tmp_path, monkeypatch):
    schedule = _casa_without_notes()
    path = export_schedule_json(schedule, tmp_path / "casa.json")
    cli = RUNNER.invoke(
        cli_app,
        [
            "aprobar-bbs",
            str(path),
            "--by",
            REVIEWER,
            "--acknowledge-warnings",
            "-o",
            str(tmp_path / "no"),
        ],
    )
    assert cli.exit_code != 0
    assert "Traceback" not in cli.output
    assert "GEOMETRY_REVIEW_REQUIRED" in cli.output

    import despiece.web.app as web
    import despiece.web.session_store as store_mod

    monkeypatch.setattr(store_mod, "ROOT", tmp_path / "ws")
    monkeypatch.setattr(web, "store", store_mod.SessionStore())
    session = web.store.create(project_name="casa", source_filename="casa.json")
    session.schedule = schedule
    web.store.save(session)
    client = TestClient(web.app)
    refused = client.post(
        f"/api/sessions/{session.id}/approve-bbs",
        data={"reviewed_by": REVIEWER, "acknowledge_warnings": "true"},
    )
    assert refused.status_code == 400
    assert "GEOMETRY_REVIEW_REQUIRED" in refused.text
    resolved = client.post(
        f"/api/sessions/{session.id}/resolve-geometry",
        json={
            "mark": "M002",
            "reviewer": REVIEWER,
            "reason": "Acepto la longitud de corte de la cartilla",
        },
    )
    assert resolved.status_code == 200
    still = client.post(
        f"/api/sessions/{session.id}/approve-bbs",
        data={"reviewed_by": REVIEWER, "acknowledge_warnings": "true"},
    )
    assert still.status_code == 400
    client.post(
        f"/api/sessions/{session.id}/resolve-geometry",
        json={
            "mark": "M004",
            "reviewer": REVIEWER,
            "reason": "Acepto la longitud de corte de la cartilla",
        },
    )
    ok = client.post(
        f"/api/sessions/{session.id}/approve-bbs",
        data={"reviewed_by": REVIEWER, "acknowledge_warnings": "true"},
    )
    assert ok.status_code == 200, ok.text
    assert ok.json()["has_approved"] is True


def test_import_bbs_dwg_without_oda_does_not_traceback(tmp_path: Path):
    dwg = tmp_path / "falso.dwg"
    dwg.write_bytes(b"AC1032" + b"\x00" * 128)
    env = dict(os.environ)
    env["PYTHONUTF8"] = "1"
    code = (
        "import sys; from despiece.cli import main; "
        "sys.argv=['despiece','import-bbs', sys.argv[1]]; main()"
    )
    proc = subprocess.run(
        [sys.executable, "-c", code, str(dwg)],
        capture_output=True,
        text=True,
        env=env,
        check=False,
    )
    output = proc.stdout + proc.stderr
    assert proc.returncode != 0
    assert "Traceback" not in output
    assert "typer.exceptions.Exit" not in output
    assert output.strip()
