"""View-model API + read_only_guard + selection."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from despiece.export.json_export import export_drawing_json, export_schedule_json
from despiece.geometry.figures_factory import straight
from despiece.models.bar import BarInstance
from despiece.models.drawing import DrawingEntity, DrawingSnapshot
from despiece.schedule.builder import build_schedule
from despiece.validation.origin import ORIGIN_BBS, attach_provenance
from despiece.visualization.api import build_view_model
from despiece.visualization.read_only_guard.policy import (
    ReadOnlyError,
    assert_can_mutate,
    create_draft_revision,
    is_read_only,
)
from despiece.web import session_store as session_store_mod
from despiece.web.app import app
from despiece.web.session_store import SessionStore

client = TestClient(app)


def test_read_only_guard_denies_mutate_on_approved():
    schedule = build_schedule(
        [
            BarInstance(
                diameter_code="#4",
                figure=straight(1.0),
                quantity=1,
                element_id="E1",
                original_mark="01",
            )
        ],
        project_name="RO",
    )
    schedule.status = "approved"
    assert is_read_only(schedule)
    with pytest.raises(ReadOnlyError):
        assert_can_mutate(schedule, "edit_mark")
    with pytest.raises(ReadOnlyError):
        assert_can_mutate(schedule, "auto_fix")
    assert_can_mutate(schedule, "view")
    assert_can_mutate(schedule, "create_draft")

    draft = create_draft_revision(schedule)
    assert draft.status == "draft"
    assert draft.approval_seal == ""
    assert draft.approval_content_hash == ""
    assert schedule.status == "approved"


def test_build_view_model_three_weights_and_svg():
    schedule = build_schedule(
        [
            BarInstance(
                diameter_code="#4",
                figure=straight(1.2),
                quantity=3,
                element_id="E1",
                original_mark="01",
                cad_handle="H1",
                location_xy=(0.0, 0.0),
                weight_cut_kg=1.5,
            )
        ],
        project_name="VM",
    )
    schedule.source_file_weight_kg = 10.0
    drawing = DrawingSnapshot(
        source_path="x.dxf",
        source_format="dxf",
        units_hint="mm",
        entities=[
            DrawingEntity(
                id="LINE-0",
                kind="line",
                points=[(0.0, 0.0, 0.0), (10.0, 0.0, 0.0)],
                attributes={},
            ),
            DrawingEntity(
                id="INSERT-0",
                kind="block_ref",
                points=[(0.0, 0.0, 0.0)],
                attributes={
                    "handle": "H1",
                    "name": "BBS_ROW",
                    "attribs": {"Bar_Mark": "01"},
                },
            ),
        ],
    )
    vm = build_view_model(drawing, schedule, mark="01")
    assert vm["schema_version"] == 1
    assert vm["detail"]["weights"]["calculated_kg"] is not None
    assert vm["detail"]["weights"]["declared_kg"] == 1.5
    assert vm["detail"]["weights"]["source_file_kg"] == 10.0
    assert vm["svg"] and "<svg" in vm["svg"]
    assert vm["selection"]["mark"] == "01"
    assert vm["orphans"]["schedule"] == []
    assert vm["association"] == {"unlinked_marks": 0, "cad_unassociated": 0}
    assert vm["notice"] is None
    assert any(r["link_status"] == "ok" for r in vm["table"])


def test_demo_notice_does_not_count_as_cad_orphan():
    schedule = build_schedule(
        [
            BarInstance(
                diameter_code="#5",
                figure=straight(5.4),
                quantity=4,
                element_id="VIGA-01",
                original_mark="N1",
            )
        ],
        project_name="DEMO DESPIECE - DEMO_EXACTO - NO TORRE PARQUE",
    )
    drawing = DrawingSnapshot(
        source_path="plano.dwg",
        source_format="dwg",
        units_hint="m",
        entities=[
            DrawingEntity(id="LINE-0", kind="line", layer="A-MUROS", points=[(0, 0, 0), (1, 0, 0)]),
        ],
    )
    vm = build_view_model(drawing, schedule, include_svg=False)
    assert vm["association"]["unlinked_marks"] == 1
    assert vm["association"]["cad_unassociated"] == 0
    assert vm["notice"]["code"] == "not_for_fabrication"
    assert vm["notice"]["title"] == "NO VÁLIDO PARA FABRICACIÓN"
    assert "TORRE PARQUE" in vm["notice"]["detail"]

    real = build_schedule(
        [
            BarInstance(
                diameter_code="#4",
                figure=straight(1.0),
                quantity=1,
                element_id="E1",
                original_mark="01",
            )
        ],
        project_name="Edificio Real",
    )
    plain = build_view_model(None, real, include_svg=False)
    assert plain["notice"] is None
    assert plain["association"]["unlinked_marks"] == 1


def test_view_model_and_selection_endpoints(tmp_path, monkeypatch):
    root = tmp_path / "web_sessions"
    monkeypatch.setattr(session_store_mod, "ROOT", root)
    import despiece.web.app as web_app

    store = SessionStore()
    monkeypatch.setattr(web_app, "store", store)

    schedule = build_schedule(
        [
            BarInstance(
                diameter_code="#4",
                figure=straight(1.0),
                quantity=1,
                element_id="E1",
                original_mark="01",
                cad_handle="H1",
                location_xy=(5.0, 5.0),
            ),
            BarInstance(
                diameter_code="#5",
                figure=straight(2.0),
                quantity=2,
                element_id="E2",
                original_mark="02",
            ),
        ],
        project_name="API view",
    )
    drawing = DrawingSnapshot(
        source_path="api.dxf",
        source_format="dxf",
        entities=[
            DrawingEntity(
                id="INSERT-0",
                kind="block_ref",
                points=[(5.0, 5.0, 0.0)],
                attributes={
                    "handle": "H1",
                    "name": "BBS_ROW",
                    "attribs": {"Bar_Mark": "01"},
                },
            ),
            DrawingEntity(
                id="LINE-0",
                kind="line",
                points=[(0.0, 0.0, 0.0), (5.0, 5.0, 0.0)],
            ),
        ],
    )

    session = store.create(project_name="API view", source_filename="api.dxf")
    session.schedule = schedule
    session.files["drawing_json"] = str(
        export_drawing_json(drawing, session.dir() / "drawing.json")
    )
    session.files["propuesta_json"] = str(
        export_schedule_json(schedule, session.dir() / "propuesta.json")
    )
    store.save(session)

    res = client.get(f"/api/sessions/{session.id}/view-model")
    assert res.status_code == 200
    body = res.json()
    assert body["schema_version"] == 1
    assert "link_index" in body
    assert body["svg"] and "svg" in body["svg"]
    assert any(o.endswith("::E2::2") or o.startswith("02::") for o in body["orphans"]["schedule"])

    sel = client.post(
        f"/api/sessions/{session.id}/selection",
        json={"mark": "01"},
    )
    assert sel.status_code == 200
    assert sel.json()["selection"]["mark"] == "01"
    assert "H1" in sel.json()["highlight"]["handles"]

    sel2 = client.post(
        f"/api/sessions/{session.id}/selection",
        json={"handle": "H1"},
    )
    assert sel2.status_code == 200
    assert sel2.json()["selection"]["mark"] == "01"

    sel_xy = client.post(
        f"/api/sessions/{session.id}/selection",
        json={"x": 5.0, "y": 5.0},
    )
    assert sel_xy.status_code == 200
    assert sel_xy.json()["selection"]["mark"] == "01"

    page = client.get("/view")
    assert page.status_code == 200
    assert "viewer CAD" in page.text


def test_draft_revision_endpoint(tmp_path, monkeypatch):
    from despiece.validation import mark_schedule_approved, verify_schedule

    root = tmp_path / "web_sessions"
    monkeypatch.setattr(session_store_mod, "ROOT", root)
    import despiece.web.app as web_app

    store = SessionStore()
    monkeypatch.setattr(web_app, "store", store)

    schedule = build_schedule(
        [
            BarInstance(
                diameter_code="#4",
                figure=straight(1.0),
                quantity=1,
                element_id="E1",
                original_mark="01",
                notes="ok",
            )
        ],
        project_name="Draft API",
    )
    attach_provenance(schedule, origin_type=ORIGIN_BBS, project_id="Draft API")
    report = verify_schedule(schedule, acknowledge_warnings=True)
    approved = mark_schedule_approved(
        schedule, reviewed_by="Ing. Pérez", verification=report
    )

    session = store.create(project_name="Draft API", source_filename="x.dxf")
    session.approved_schedule = approved
    store.save(session)

    res = client.post(f"/api/sessions/{session.id}/draft-revision")
    assert res.status_code == 200
    loaded = store.load(session.id)
    assert loaded.approved_schedule is None
    assert loaded.schedule is not None
    assert loaded.schedule.status == "draft"
    assert loaded.schedule.approval_seal == ""


def test_origin_shape_00_stays_beside_internal_straight_code():
    from despiece.geometry.figures_factory import make_figure
    from despiece.models.bar import BarMark
    from despiece.models.schedule import Schedule
    from despiece.visualization.schedule_viewer.detail_panel import mark_detail

    mark = BarMark(
        mark="01",
        diameter_code="25mm",
        figure=make_figure("00", A=6.45, description="BBS shape 00"),
        cut_length_m=6.45,
        quantity=1,
        element_ids=["B1"],
        source_refs=["mark:01|shape:00|src:excel"],
        notes="BBS mark 01 shape 00",
    )
    detail = mark_detail(Schedule(project_name="P", marks=[mark]), "01")
    assert detail["figure"] == "01"
    assert detail["origin_shape"] == "00"
    assert detail["dims"]["A"] == 6.45
