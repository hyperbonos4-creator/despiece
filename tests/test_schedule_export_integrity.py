"""Toda salida que presente APPROVED debe verificar la misma evidencia HMAC."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from despiece.bbs.convert import schedule_from_rows
from despiece.bbs.sdi import load_sdi
from despiece.export.excel import export_schedule_excel
from despiece.export.json_export import export_schedule_json
from despiece.models.review import ReviewValidationError
from despiece.validation import mark_schedule_approved, schedule_content_hash, verify_schedule
from despiece.validation.approval_seal import APPROVAL_SECRET_ENV

SDI = Path(__file__).resolve().parents[1] / "examples" / "real" / "1001.SDI"


def _approved():
    rows = load_sdi(SDI)
    schedule = schedule_from_rows(rows, project_name="General Export", supplier="Acero SA")
    report = verify_schedule(schedule, acknowledge_warnings=True)
    return mark_schedule_approved(
        schedule, reviewed_by="Ing. Pérez", verification=report
    )


def test_legitimate_approved_exports_excel_and_json(tmp_path):
    approved = _approved()
    xlsx = export_schedule_excel(approved, tmp_path / "ok.xlsx")
    js = export_schedule_json(approved, tmp_path / "ok.json")
    assert xlsx.exists()
    payload = json.loads(js.read_text(encoding="utf-8"))
    assert payload["fabrication_allowed"] is True
    assert payload["document_status"] == "APPROVED"
    assert payload["status"] == "approved"
    assert payload["approval_seal"]


def test_draft_exports_as_no_fabricar(tmp_path):
    rows = load_sdi(SDI)
    draft = schedule_from_rows(rows, project_name="Draft Export", supplier="Acero SA")
    assert draft.status == "draft"
    xlsx = export_schedule_excel(draft, tmp_path / "draft.xlsx")
    js = export_schedule_json(draft, tmp_path / "draft.json")
    assert xlsx.exists()
    payload = json.loads(js.read_text(encoding="utf-8"))
    assert payload["fabrication_allowed"] is False
    assert payload["document_status"] == "BORRADOR — NO FABRICAR"
    assert payload["status"] == "draft"


def test_forged_hex64_blocked_in_general_excel(tmp_path):
    approved = _approved()
    approved.approval_verification_hash = "a" * 64
    with pytest.raises(ReviewValidationError, match="[Ss]ello|alterada|inválido"):
        export_schedule_excel(approved, tmp_path / "bad.xlsx")


def test_forged_hex64_blocked_in_general_json(tmp_path):
    approved = _approved()
    approved.approval_verification_hash = "a" * 64
    with pytest.raises(ReviewValidationError, match="[Ss]ello|alterada|inválido"):
        export_schedule_json(approved, tmp_path / "bad.json")


def test_revisor_forged_with_public_hash_blocked_general(tmp_path):
    approved = _approved()
    approved.reviewed_by = "Revisor Falso"
    approved.approval_content_hash = schedule_content_hash(approved)
    with pytest.raises(ReviewValidationError, match="[Ss]ello|alterada|inválido"):
        export_schedule_excel(approved, tmp_path / "rev.xlsx")
    with pytest.raises(ReviewValidationError, match="[Ss]ello|alterada|inválido"):
        export_schedule_json(approved, tmp_path / "rev.json")


def test_missing_seal_blocked_general(tmp_path):
    approved = _approved()
    approved.approval_seal = ""
    with pytest.raises(ReviewValidationError, match="approval_seal"):
        export_schedule_excel(approved, tmp_path / "noseal.xlsx")
    with pytest.raises(ReviewValidationError, match="approval_seal"):
        export_schedule_json(approved, tmp_path / "noseal.json")


def test_missing_secret_blocks_approved_general_export(tmp_path, monkeypatch):
    approved = _approved()
    monkeypatch.delenv(APPROVAL_SECRET_ENV, raising=False)
    with pytest.raises(ReviewValidationError, match=APPROVAL_SECRET_ENV):
        export_schedule_excel(approved, tmp_path / "nosecret.xlsx")
    with pytest.raises(ReviewValidationError, match=APPROVAL_SECRET_ENV):
        export_schedule_json(approved, tmp_path / "nosecret.json")
