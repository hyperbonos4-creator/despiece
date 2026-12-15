"""Fase 2: link_index, selección, read-only, view-model."""

from __future__ import annotations

from pathlib import Path

import pytest

from despiece.bbs.convert import load_bbs_rows, schedule_from_rows
from despiece.cad.importer import import_drawing
from despiece.geometry.figures_factory import straight
from despiece.models.bar import BarInstance, BarMark
from despiece.models.figures import FigureCode, RebarFigure
from despiece.models.schedule import Schedule
from despiece.schedule.builder import build_schedule
from despiece.validation import mark_schedule_approved, verify_schedule
from despiece.validation.origin import ORIGIN_BBS, attach_provenance
from despiece.visualization.api import build_view_model
from despiece.visualization.linking.index import build_link_index, linked_mark_ratio
from despiece.visualization.linking.resolve import resolve_selection
from despiece.visualization.read_only_guard.policy import (
    ReadOnlyError,
    assert_can_mutate,
    create_draft_revision,
)
from despiece.visualization.selection.sync import select_handle, select_mark

REAL = Path(__file__).resolve().parents[1] / "examples" / "real"
SDI = REAL / "1001.SDI"
DXF = REAL / "dxf" / "uk_sample.dxf"


@pytest.fixture(scope="module")
def uk_schedule_drawing():
    if not DXF.exists():
        pytest.skip("uk_sample.dxf no disponible")
    rows = load_bbs_rows(DXF, sdi_path=SDI if SDI.exists() else None)
    schedule = schedule_from_rows(rows, project_name="UK View")
    drawing = import_drawing(DXF)
    return schedule, drawing


def test_link_index_uk_sample_ge_95_percent(uk_schedule_drawing):
    schedule, drawing = uk_schedule_drawing
    index = build_link_index(schedule, drawing)
    assert len(schedule.marks) == 80
    ratio = linked_mark_ratio(index)
    assert ratio >= 0.95, f"linked ratio={ratio}"
    assert len(index.orphans_schedule) <= 4


def test_bidirectional_mark_handle(uk_schedule_drawing):
    schedule, drawing = uk_schedule_drawing
    index = build_link_index(schedule, drawing)
    entry = next(e for e in index.by_mark.values() if e.handles)
    link_id = entry.link_id
    handle = entry.handles[0]

    from_mark = select_mark(index, link_id)
    assert from_mark.link_id == link_id
    assert from_mark.handle == handle
    assert from_mark.event == "MarkSelected"

    from_handle = select_handle(index, handle)
    assert link_id in from_handle.marks
    assert from_handle.handle == handle
    assert from_handle.event == "EntitySelected"


def test_resolve_ambiguity_no_auto_merge():
    fig = RebarFigure(code=FigureCode.STRAIGHT, legs={"A": 1.0})
    schedule = Schedule(
        project_name="Amb",
        marks=[
            BarMark(
                mark="01",
                link_id="lid-a",
                diameter_code="12mm",
                figure=fig,
                cut_length_m=1.0,
                quantity=1,
                cad_handles=["H1"],
            ),
            BarMark(
                mark="02",
                link_id="lid-b",
                diameter_code="12mm",
                figure=fig,
                cut_length_m=1.0,
                quantity=1,
                cad_handles=["H1"],
            ),
        ],
    )
    index = build_link_index(schedule)
    resolved = resolve_selection(index, handle="H1")
    assert resolved["ambiguous"] is True
    assert resolved["link_id"] is None
    assert set(resolved["marks"]) == {"lid-a", "lid-b"}


def test_read_only_guard_and_draft():
    bars = [
        BarInstance(
            diameter_code="#4",
            figure=straight(2.0),
            quantity=2,
            element_id="E1",
            original_mark="01",
            cad_handle="X1",
            location_xy=(0.0, 0.0),
        )
    ]
    schedule = build_schedule(bars, project_name="RO")
    attach_provenance(schedule, origin_type=ORIGIN_BBS, project_id="RO")
    report = verify_schedule(schedule, acknowledge_warnings=True)
    approved = mark_schedule_approved(
        schedule, reviewed_by="Ing. Pérez", verification=report
    )
    assert_can_mutate(approved, "view")
    assert_can_mutate(approved, "selection")
    with pytest.raises(ReadOnlyError):
        assert_can_mutate(approved, "edit_mark")
    with pytest.raises(ReadOnlyError):
        assert_can_mutate(approved, "auto_fix")

    draft = create_draft_revision(approved)
    assert draft.status == "draft"
    assert draft.approval_seal == ""
    assert draft.approval_content_hash == ""
    assert approved.status == "approved"
    assert approved.approval_seal
    assert_can_mutate(draft, "edit_mark")


def test_view_model_has_weights_and_svg(uk_schedule_drawing):
    schedule, drawing = uk_schedule_drawing
    row = next(m for m in schedule.marks if m.cad_handles)
    vm = build_view_model(drawing, schedule, mark=row.link_id, include_svg=True)
    assert vm["schema_version"] == 1
    assert vm["svg"] and "<svg" in vm["svg"]
    assert vm["detail"] is not None
    assert "calculated_kg" in vm["detail"]["weights"]
    assert "declared_kg" in vm["detail"]["weights"]
    assert "source_file_kg" in vm["detail"]["weights"]
    assert "orphans" in vm
    assert vm["selection"]["link_id"] == row.link_id
    assert vm["highlight"]["handles"]


def test_view_model_api_endpoint(uk_schedule_drawing, tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    import despiece.web.app as web_app
    from despiece.export.json_export import export_drawing_json, export_schedule_json
    from despiece.web import session_store as session_store_mod
    from despiece.web.app import app
    from despiece.web.session_store import SessionStore

    schedule, drawing = uk_schedule_drawing
    root = tmp_path / "web_sessions"
    monkeypatch.setattr(session_store_mod, "ROOT", root)
    store = SessionStore()
    monkeypatch.setattr(web_app, "store", store)

    session = store.create(project_name="API View", source_filename="uk_sample.dxf")
    dest = session.dir() / "source.dxf"
    dest.write_bytes(DXF.read_bytes())
    session.drawing_path = str(dest)
    session.schedule = schedule
    session.files["drawing_json"] = str(
        export_drawing_json(drawing, session.dir() / "drawing.json")
    )
    session.files["propuesta_json"] = str(
        export_schedule_json(schedule, session.dir() / "propuesta.json")
    )
    store.save(session)

    client = TestClient(app)
    res = client.get(f"/api/sessions/{session.id}/view-model?include_svg=false")
    assert res.status_code == 200
    data = res.json()
    assert data["schema_version"] == 1
    assert data["schedule"]["marks_count"] == 80

    entry_mark = next(m for m in schedule.marks if m.cad_handles)
    sel = client.post(
        f"/api/sessions/{session.id}/selection",
        json={"mark": entry_mark.link_id},
    )
    assert sel.status_code == 200
    assert sel.json()["selection"]["link_id"] == entry_mark.link_id

    sel2 = client.post(
        f"/api/sessions/{session.id}/selection",
        json={"handle": entry_mark.cad_handles[0]},
    )
    assert sel2.status_code == 200
    assert entry_mark.link_id in sel2.json()["selection"]["marks"]
