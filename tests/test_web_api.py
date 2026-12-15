"""API web: humo + integración aprobación → exportación sellada."""

from __future__ import annotations

import json
from pathlib import Path

from fastapi.testclient import TestClient

from despiece.bbs.convert import schedule_from_rows
from despiece.bbs.sdi import load_sdi
from despiece.models.bar import BarInstance
from despiece.models.proposal import Confidence, ElementProposal, InterpretationResult
from despiece.models.review import DecisionStatus, session_from_interpretation
from despiece.validation.approval_seal import APPROVAL_SECRET_ENV
from despiece.web import session_store as session_store_mod
from despiece.web.app import app
from despiece.web.session_store import SessionStore

client = TestClient(app)
SDI = Path(__file__).resolve().parents[1] / "examples" / "real" / "1001.SDI"


def test_health():
    res = client.get("/api/health")
    assert res.status_code == 200
    assert res.json()["ok"] is True


def test_index_serves_ui():
    res = client.get("/")
    assert res.status_code == 200
    assert "Despiece" in res.text


def _seed_approvable_session(store: SessionStore, *, project_name: str) -> str:
    """Sesión con interpretación BBS verificable (evita DXF demo con geom BLOCKED)."""
    rows = load_sdi(SDI)
    # Una sola marca recta suficiente para apply + verify elegible.
    schedule = schedule_from_rows(rows[:1], project_name=project_name, supplier="Acero SA")
    mark = schedule.marks[0]
    bar = BarInstance(
        diameter_code=mark.diameter_code,
        figure=mark.figure,
        quantity=mark.quantity,
        element_id=mark.element_ids[0] if mark.element_ids else "E1",
        cut_length_m=mark.cut_length_m,
        original_mark=mark.mark,
        notes=mark.notes,
        source_ref=mark.source_refs[0] if mark.source_refs else "sdi",
    )
    interpretation = InterpretationResult(
        project_name=project_name,
        proposals=[
            ElementProposal(
                element_id=bar.element_id,
                element_type="bbs",
                confidence=Confidence.HIGH,
                bars=[bar],
            )
        ],
    )
    session = store.create(project_name=project_name, source_filename="1001.SDI")
    review = session_from_interpretation(
        interpretation,
        interpretation_path=str(session.dir() / "interpretacion.json"),
    )
    for decision in review.decisions:
        decision.status = DecisionStatus.ACCEPTED
    review.reviewed_by = "Ing. Pérez"
    session.interpretation = interpretation
    session.review = review
    session.schedule = schedule
    store.save(session)
    return session.id


def test_apply_approves_and_exports_with_seal(tmp_path, monkeypatch):
    """Recorrido HTTP: apply → archivos APPROVED con sello (Excel/JSON/proveedor)."""
    root = tmp_path / "web_sessions"
    monkeypatch.setattr(session_store_mod, "ROOT", root)
    store = SessionStore()
    # Rebind app store
    import despiece.web.app as web_app

    monkeypatch.setattr(web_app, "store", store)

    session_id = _seed_approvable_session(store, project_name="Web Apply Gate")

    applied = client.post(
        f"/api/sessions/{session_id}/apply",
        data={"reviewed_by": "Ing. Pérez", "acknowledge_warnings": "true"},
    )
    assert applied.status_code == 200, applied.text
    payload = applied.json()
    assert payload["has_approved"] is True
    # El payload expone solo nombres; los paths reales viven en el store de sesión.
    for key in (
        "aprobada_xlsx",
        "aprobada_json",
        "proveedor_xlsx",
        "proveedor_csv",
        "proveedor_json",
    ):
        assert key in payload["files"]

    session = store.load(session_id)
    approved_path = Path(session.files["aprobada_json"])
    supplier_path = Path(session.files["proveedor_json"])
    assert approved_path.exists()
    assert supplier_path.exists()
    assert Path(session.files["aprobada_xlsx"]).exists()

    approved_json = json.loads(approved_path.read_text(encoding="utf-8"))
    assert approved_json["status"] == "approved"
    assert approved_json["document_status"] == "APPROVED"
    assert approved_json["fabrication_allowed"] is True
    assert approved_json["approval_seal"]
    assert len(approved_json["approval_seal"]) == 64

    supplier = json.loads(supplier_path.read_text(encoding="utf-8"))
    assert supplier["fabrication_allowed"] is True
    assert supplier["approval_seal"] == approved_json["approval_seal"]

    # Descarga HTTP de la cartilla aprobada
    dl = client.get(f"/api/sessions/{session_id}/download/aprobada")
    assert dl.status_code == 200
    assert dl.headers["content-type"].startswith(
        "application/"
    ) or "spreadsheet" in dl.headers.get("content-type", "")


def test_apply_without_secret_is_rejected(tmp_path, monkeypatch):
    root = tmp_path / "web_sessions_nosecret"
    monkeypatch.setattr(session_store_mod, "ROOT", root)
    store = SessionStore()
    import despiece.web.app as web_app

    monkeypatch.setattr(web_app, "store", store)
    session_id = _seed_approvable_session(store, project_name="Web No Secret")

    monkeypatch.delenv(APPROVAL_SECRET_ENV, raising=False)
    applied = client.post(
        f"/api/sessions/{session_id}/apply",
        data={"reviewed_by": "Ing. Pérez", "acknowledge_warnings": "true"},
    )
    assert applied.status_code == 400
    assert APPROVAL_SECRET_ENV in applied.json()["detail"]
