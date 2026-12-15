"""Regresión de hallazgos auditoría Fase 2 (H1–H6)."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import despiece.web.app as web_app
from despiece.bbs.convert import load_bbs_rows, schedule_from_rows
from despiece.cad.importer import import_drawing
from despiece.export.json_export import export_drawing_json
from despiece.geometry.figures_factory import straight
from despiece.models.bar import BarInstance, BarMark
from despiece.models.drawing import DrawingEntity, DrawingSnapshot
from despiece.models.figures import FigureCode, RebarFigure
from despiece.models.schedule import Schedule
from despiece.schedule.builder import build_schedule
from despiece.schedule.grouper import group_bars
from despiece.validation import mark_schedule_approved, verify_schedule
from despiece.validation.origin import ORIGIN_BBS, attach_provenance
from despiece.visualization.linking.index import build_link_index, linked_mark_ratio
from despiece.visualization.selection.sync import apply_selection
from despiece.web import session_store as session_store_mod
from despiece.web.app import app
from despiece.web.session_store import SessionStore

REAL = Path(__file__).resolve().parents[1] / "examples" / "real"
SDI = REAL / "1001.SDI"
DXF = REAL / "dxf" / "uk_sample.dxf"


def _fig():
    return RebarFigure(code=FigureCode.STRAIGHT, legs={"A": 1.0})


def test_h1_viewer_rejects_tampered_approved(tmp_path, monkeypatch):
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
    schedule = build_schedule(bars, project_name="H1")
    attach_provenance(schedule, origin_type=ORIGIN_BBS, project_id="H1")
    report = verify_schedule(schedule, acknowledge_warnings=True)
    approved = mark_schedule_approved(
        schedule, reviewed_by="Ing. Pérez", verification=report
    )
    approved.marks[0].notes = "TAMPER"
    # Recalc content hash would still fail seal — leave seal as-is

    session = store.create(project_name="H1", source_filename="t.dxf")
    session.approved_schedule = approved
    store.save(session)

    client = TestClient(app)
    res = client.get(f"/api/sessions/{session.id}/view-model")
    assert res.status_code == 400
    assert "approved" in res.json()["detail"].lower() or "evidencia" in res.json()["detail"].lower()

    res2 = client.post(
        f"/api/sessions/{session.id}/selection",
        json={"mark": "01"},
    )
    assert res2.status_code == 400

    res3 = client.post(f"/api/sessions/{session.id}/draft-revision")
    assert res3.status_code == 400


def test_h2_header_blocks_not_cad_orphans():
    drawing = DrawingSnapshot(
        source_path="x.dxf",
        source_format="dxf",
        entities=[
            DrawingEntity(
                id="1",
                kind="block_ref",
                points=[(0.0, 0.0, 0.0)],
                attributes={
                    "handle": "HDR1",
                    "name": "BBS_HEADER_Qatar",
                    "attribs": {},
                },
            ),
            DrawingEntity(
                id="2",
                kind="block_ref",
                points=[(10.0, 20.0, 0.0)],
                attributes={
                    "handle": "ROW1",
                    "name": "BBS_ROW",
                    "attribs": {"Bar_Mark": "01"},
                },
            ),
        ],
    )
    schedule = Schedule(
        project_name="H2",
        marks=[
            BarMark(
                mark="01",
                link_id="01::E::1",
                diameter_code="12mm",
                figure=_fig(),
                cut_length_m=1.0,
                quantity=1,
                cad_handles=["ROW1"],
                locations_xy=[(10.0, 20.0)],
            )
        ],
    )
    index = build_link_index(schedule, drawing)
    assert "HDR1" not in index.orphans_cad
    assert "ROW1" not in index.orphans_cad
    assert linked_mark_ratio(index) == 1.0


def test_h3_xy_fallback_links_insert_without_schedule_handle():
    drawing = DrawingSnapshot(
        source_path="x.dxf",
        source_format="dxf",
        entities=[
            DrawingEntity(
                id="2",
                kind="block_ref",
                points=[(10.0, 20.0, 0.0)],
                attributes={
                    "handle": "A1",
                    "name": "BBS_ROW",
                    "attribs": {"Bar_Mark": "01"},
                },
            ),
        ],
    )
    schedule = Schedule(
        project_name="H3",
        marks=[
            BarMark(
                mark="01",
                link_id="01::E::1",
                diameter_code="12mm",
                figure=_fig(),
                cut_length_m=1.0,
                quantity=1,
                cad_handles=[],
                locations_xy=[(10.0, 20.0)],
            )
        ],
    )
    index = build_link_index(schedule, drawing)
    assert "A1" in index.by_mark["01::E::1"].handles
    assert "A1" not in index.orphans_cad
    sel = apply_selection(index, handle="A1", xy=(10.0, 20.0))
    assert sel.link_id == "01::E::1"
    assert sel.mark == "01"


def test_h4_duplicate_commercial_marks_get_distinct_link_ids():
    fig = straight(2.0)
    bars = [
        BarInstance(
            diameter_code="#4",
            figure=fig,
            quantity=1,
            element_id="E1",
            original_mark="01",
            cad_handle="H1",
            location_xy=(0.0, 0.0),
        ),
        BarInstance(
            diameter_code="#4",
            figure=fig,
            quantity=1,
            element_id="E2",
            original_mark="01",
            cad_handle="H2",
            location_xy=(5.0, 5.0),
        ),
    ]
    marks = group_bars(bars, mark_prefix="")
    assert len(marks) == 2
    assert marks[0].mark == marks[1].mark == "01"
    assert marks[0].link_id != marks[1].link_id

    schedule = Schedule(project_name="H4", marks=marks)
    index = build_link_index(schedule)
    assert len(index.by_mark) == 2
    sel1 = apply_selection(index, handle="H1")
    sel2 = apply_selection(index, handle="H2")
    assert sel1.link_id != sel2.link_id
    assert sel1.handle == "H1"
    assert sel2.handle == "H2"


def test_h5_ambiguity_flag_when_same_handle_two_rows():
    schedule = Schedule(
        project_name="H5",
        marks=[
            BarMark(
                mark="01",
                link_id="a",
                diameter_code="12mm",
                figure=_fig(),
                cut_length_m=1.0,
                quantity=1,
                cad_handles=["H1"],
            ),
            BarMark(
                mark="02",
                link_id="b",
                diameter_code="12mm",
                figure=_fig(),
                cut_length_m=1.0,
                quantity=1,
                cad_handles=["H1"],
            ),
        ],
    )
    index = build_link_index(schedule)
    sel = apply_selection(index, handle="H1")
    assert sel.ambiguous is True
    assert sel.link_id is None  # no promover el primer candidato
    assert set(sel.marks) == {"a", "b"}


def test_uk_orphans_cad_reasonable():
    if not DXF.exists():
        pytest.skip("no dxf")
    rows = load_bbs_rows(DXF, sdi_path=SDI if SDI.exists() else None)
    schedule = schedule_from_rows(rows, project_name="UK")
    drawing = import_drawing(DXF)
    index = build_link_index(schedule, drawing)
    # Tras H2 no deben quedar ~83 orphans de headers
    assert len(index.orphans_cad) < 20
    assert linked_mark_ratio(index) >= 0.95


def test_h7_viewer_ui_contract():
    """Contrato estático UI: capas, Fit, ambigüedad, selección xy."""
    root = Path(__file__).resolve().parents[1]
    html = (root / "src/despiece/web/templates/view.html").read_text(encoding="utf-8")
    js = (root / "src/despiece/web/static/view.js").read_text(encoding="utf-8")
    assert 'id="btnFit"' in html
    assert 'id="layerSelect"' in html
    assert 'id="btnApplyLayers"' in html
    assert 'id="ambigBanner"' in html
    assert 'id="btnDetailToggle"' in html
    assert "tokens.css" in html
    assert "reloadWithLayers" in js
    assert "fitViewBox" in js
    assert "renderAmbiguity" in js
    assert "setDetailOpen" in js
    assert "body.x" in js and "body.y" in js
    assert "layersQuery" in js
    assert "pendingAmbiguity" in js


def test_h6_layer_filter_changes_svg(tmp_path, monkeypatch):

    from despiece.models.drawing import DrawingLayer

    root = tmp_path / "sess"
    monkeypatch.setattr(session_store_mod, "ROOT", root)
    store = SessionStore()
    monkeypatch.setattr(web_app, "store", store)

    schedule = Schedule(
        project_name="H6",
        marks=[
            BarMark(
                mark="01",
                link_id="01::E::1",
                diameter_code="12mm",
                figure=_fig(),
                cut_length_m=1.0,
                quantity=1,
                cad_handles=["H1"],
            )
        ],
    )
    drawing = DrawingSnapshot(
        source_path="x.dxf",
        source_format="dxf",
        layers=[
            DrawingLayer(name="A", on=True),
            DrawingLayer(name="B", on=True),
        ],
        entities=[
            DrawingEntity(
                id="1",
                kind="line",
                layer="A",
                points=[(0.0, 0.0, 0.0), (10.0, 0.0, 0.0)],
                attributes={"handle": "HA"},
            ),
            DrawingEntity(
                id="2",
                kind="line",
                layer="B",
                points=[(0.0, 0.0, 0.0), (0.0, 10.0, 0.0)],
                attributes={"handle": "HB"},
            ),
        ],
    )
    session = store.create(project_name="H6", source_filename="t.dxf")
    session.schedule = schedule
    session.files["drawing_json"] = str(
        export_drawing_json(drawing, session.dir() / "drawing.json")
    )
    store.save(session)

    client = TestClient(app)
    all_svg = client.get(f"/api/sessions/{session.id}/view-model?include_svg=true")
    assert all_svg.status_code == 200
    assert 'data-layer="A"' in all_svg.json()["svg"]
    assert 'data-layer="B"' in all_svg.json()["svg"]

    only_a = client.get(
        f"/api/sessions/{session.id}/view-model?include_svg=true&layers=A"
    )
    assert only_a.status_code == 200
    svg = only_a.json()["svg"]
    assert 'data-layer="A"' in svg
    assert 'data-layer="B"' not in svg
    assert any(L["name"] == "A" and L["on"] for L in only_a.json()["layers"])
    assert any(L["name"] == "B" and not L["on"] for L in only_a.json()["layers"])

