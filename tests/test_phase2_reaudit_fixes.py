"""Regresión reauditoría Fase 2 (R1–R7)."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

import despiece.web.app as web_app
from despiece.export.json_export import export_drawing_json
from despiece.geometry.figures_factory import straight
from despiece.models.bar import BarInstance, BarMark
from despiece.models.drawing import DrawingEntity, DrawingLayer, DrawingSnapshot
from despiece.models.figures import FigureCode, RebarFigure
from despiece.models.schedule import Schedule
from despiece.schedule.builder import build_schedule
from despiece.validation import mark_schedule_approved, verify_schedule
from despiece.validation.origin import ORIGIN_BBS, attach_provenance
from despiece.visualization.linking.index import build_link_index
from despiece.visualization.linking.resolve import resolve_selection
from despiece.web import session_store as session_store_mod
from despiece.web.app import app
from despiece.web.session_store import SessionStore

ROOT = Path(__file__).resolve().parents[1]


def _fig():
    return RebarFigure(code=FigureCode.STRAIGHT, legs={"A": 1.0})


def _tampered_approved_session(tmp_path, monkeypatch):
    root = tmp_path / "sess"
    monkeypatch.setattr(session_store_mod, "ROOT", root)
    store = SessionStore()
    monkeypatch.setattr(web_app, "store", store)

    bars = [
        BarInstance(
            diameter_code="#4",
            figure=straight(2.0),
            quantity=1,
            element_id="E1",
            original_mark="01",
            notes="ok",
        )
    ]
    schedule = build_schedule(bars, project_name="R1")
    attach_provenance(schedule, origin_type=ORIGIN_BBS, project_id="R1")
    report = verify_schedule(schedule, acknowledge_warnings=True)
    approved = mark_schedule_approved(
        schedule, reviewed_by="Ing. Pérez", verification=report
    )
    approved.marks[0].notes = "TAMPER"

    session = store.create(project_name="R1", source_filename="t.dxf")
    session.approved_schedule = approved
    store.save(session)
    return store, session


def test_r1_get_session_rejects_tampered_approved(tmp_path, monkeypatch):
    _store, session = _tampered_approved_session(tmp_path, monkeypatch)
    client = TestClient(app)
    res = client.get(f"/api/sessions/{session.id}")
    assert res.status_code == 400
    detail = str(res.json()["detail"]).lower()
    assert "approved" in detail or "evidencia" in detail


def test_r1_verificar_rejects_tampered_approved(tmp_path, monkeypatch):
    _store, session = _tampered_approved_session(tmp_path, monkeypatch)
    client = TestClient(app)
    res = client.post(f"/api/sessions/{session.id}/verificar")
    assert res.status_code == 400


def test_r3_xy_narrows_ambiguous_handle():
    schedule = Schedule(
        project_name="R3",
        marks=[
            BarMark(
                mark="01",
                link_id="a",
                diameter_code="12mm",
                figure=_fig(),
                cut_length_m=1.0,
                quantity=1,
                cad_handles=["H1"],
                locations_xy=[(0.0, 0.0)],
            ),
            BarMark(
                mark="02",
                link_id="b",
                diameter_code="12mm",
                figure=_fig(),
                cut_length_m=1.0,
                quantity=1,
                cad_handles=["H1"],
                locations_xy=[(10.0, 10.0)],
            ),
        ],
    )
    index = build_link_index(schedule)
    resolved = resolve_selection(index, handle="H1", xy=(10.0, 10.0))
    assert resolved["ambiguous"] is False
    assert resolved["link_id"] == "b"
    assert resolved["marks"] == ["b"]

    still_ambig = resolve_selection(index, handle="H1")
    assert still_ambig["ambiguous"] is True
    assert still_ambig["link_id"] is None
    assert set(still_ambig["marks"]) == {"a", "b"}


def test_r4_duplicate_link_id_rejected():
    with pytest.raises(ValidationError, match="link_id efectivo duplicado"):
        Schedule(
            project_name="R4",
            marks=[
                BarMark(
                    mark="01",
                    link_id="same",
                    diameter_code="12mm",
                    figure=_fig(),
                    cut_length_m=1.0,
                    quantity=1,
                    cad_handles=["H1"],
                ),
                BarMark(
                    mark="02",
                    link_id="same",
                    diameter_code="12mm",
                    figure=_fig(),
                    cut_length_m=1.0,
                    quantity=1,
                    cad_handles=["H2"],
                ),
            ],
        )


def test_r5_empty_layers_hides_all(tmp_path, monkeypatch):
    root = tmp_path / "sess"
    monkeypatch.setattr(session_store_mod, "ROOT", root)
    store = SessionStore()
    monkeypatch.setattr(web_app, "store", store)

    schedule = Schedule(
        project_name="R5",
        marks=[
            BarMark(
                mark="01",
                link_id="01::E::1",
                diameter_code="12mm",
                figure=_fig(),
                cut_length_m=1.0,
                quantity=1,
            )
        ],
    )
    drawing = DrawingSnapshot(
        source_path="x.dxf",
        source_format="dxf",
        layers=[DrawingLayer(name="A", on=True)],
        entities=[
            DrawingEntity(
                id="1",
                kind="line",
                layer="A",
                points=[(0.0, 0.0, 0.0), (10.0, 0.0, 0.0)],
                attributes={"handle": "HA"},
            ),
        ],
    )
    session = store.create(project_name="R5", source_filename="t.dxf")
    session.schedule = schedule
    session.files["drawing_json"] = str(
        export_drawing_json(drawing, session.dir() / "drawing.json")
    )
    store.save(session)

    client = TestClient(app)
    res = client.get(f"/api/sessions/{session.id}/view-model?include_svg=true&layers=")
    assert res.status_code == 200
    svg = res.json()["svg"]
    assert 'data-layer="A"' not in svg
    assert all(not L["on"] for L in res.json()["layers"])


def test_r6_view_js_has_pan_zoom_fit():
    js = (ROOT / "src/despiece/web/static/view.js").read_text(encoding="utf-8")
    assert "fitViewBox" in js
    assert "camera" in js
    assert "wheel" in js
    assert "pointerdown" in js
    assert "pendingAmbiguity" in js
    assert "layersQuery(true)" in js
    # La validación de comportamiento está en test_viewer_playwright.py (view.js real)
