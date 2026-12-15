"""Trazabilidad de una marca: cada etapa dice qué se comprobó y qué falta."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient
from test_cut_plan_svg import _approved, _sample_plan

import despiece.web.app as web_app
from despiece.geometry.figures_factory import straight
from despiece.models.bar import BarInstance
from despiece.models.drawing import DrawingEntity, DrawingSnapshot
from despiece.models.review import DecisionStatus, ElementDecision, ReviewSession
from despiece.schedule.builder import build_schedule
from despiece.visualization.api import build_view_model
from despiece.visualization.session_plan import PlanLoad
from despiece.web import session_store as session_store_mod
from despiece.web.session_store import SessionStore


def _bar(mark: str, element: str, handle: str = "") -> BarInstance:
    return BarInstance(
        diameter_code="#5",
        figure=straight(5.4),
        quantity=4,
        element_id=element,
        original_mark=mark,
        cad_handle=handle,
        source_ref=f"plano:{mark}",
    )


def _block(handle: str, mark: str, element: str, total: str) -> DrawingEntity:
    return DrawingEntity(
        id=f"INSERT-{handle}",
        kind="block_ref",
        layer="BBS",
        points=[(1.0, 1.0, 0.0)],
        attributes={
            "handle": handle,
            "name": "BBS_ROW",
            "attribs": {
                "Bar_Mark": mark,
                "Element_mark": element,
                "Bar_Type_and_Size": "#5",
                "Total_No._of_bars": total,
            },
        },
    )


def _model(mark: str, **kwargs):
    schedule = build_schedule(
        [_bar("N1", "E1", "H1"), _bar("N2", "E2", "GONE"), _bar("N3", "E3")],
        project_name="Traza",
    )
    drawing = DrawingSnapshot(
        source_path="p.dxf",
        source_format="dxf",
        units_hint="m",
        entities=[_block("H1", "N1", "E1", "4"), _block("H9", "Z9", "EZ", "1")],
    )
    link_id = next(
        m.link_id or f"{m.mark}::{i}"
        for i, m in enumerate(schedule.marks, start=1)
        if m.mark == mark
    )
    return build_view_model(drawing, schedule, mark=link_id, include_svg=False, **kwargs)


def _stages(model) -> dict[str, dict]:
    return {s["id"]: s for s in model["trace"]["stages"]}


def test_trace_marks_each_stage_without_filling_gaps():
    review = ReviewSession(
        project_name="Traza",
        decisions=[
            ElementDecision(element_id="E1", status=DecisionStatus.ACCEPTED),
            ElementDecision(element_id="E2", status=DecisionStatus.PENDING),
        ],
    )
    verification = {
        "status": "review_required",
        "checks": [
            {"code": "ok.one", "severity": "pass", "message": "bien", "details": {}},
            {
                "code": "geo.x",
                "severity": "warning",
                "message": "figura dudosa",
                "details": {"marks": ["N1"]},
            },
            {"code": "other", "severity": "warning", "message": "otra", "details": {"marks": ["N3"]}},  # noqa: E501  # el enunciado no cabe en 100 sin cortar una palabra
        ],
    }
    plan = PlanLoad("ok", plan=_sample_plan())
    n1 = _stages(_model("N1", review=review, verification=verification, plan_load=plan))
    assert n1["cad"]["state"] == "ok"
    assert n1["schedule"]["state"] == "ok"
    assert n1["compare"]["state"] == "ok"
    assert n1["verification"]["state"] == "warn"
    assert any(code == "geo.x" for code, _ in n1["verification"]["facts"])
    assert n1["review"]["state"] == "ok"
    assert n1["approval"]["state"] == "pending"
    assert n1["plan"]["state"] == "ok"
    assert "varillas" in n1["plan"]["summary"]

    model = _model("N1", review=review, verification=verification, plan_load=plan)
    assert model["trace"]["complete"] is False
    assert model["trace"]["next"] == "Verificación"

    n2 = _stages(_model("N2", review=review))
    assert n2["cad"]["state"] == "conflict"
    assert "GONE" in n2["cad"]["summary"]
    assert n2["review"]["state"] == "pending"
    assert n2["verification"]["state"] == "missing"

    n3 = _stages(_model("N3"))
    assert n3["cad"]["state"] == "missing"
    assert n3["compare"]["state"] == "pending"
    assert n3["review"]["state"] == "missing"
    assert n3["plan"]["state"] == "pending"


def test_trace_plan_stage_reports_blocked_or_absent_plans():
    blocked = _stages(_model("N1", plan_load=PlanLoad("blocked", message="huella inválida")))
    assert blocked["plan"]["state"] == "blocked"
    assert "huella" in blocked["plan"]["summary"]
    not_in_plan = _stages(_model("N3", plan_load=PlanLoad("ok", plan=_sample_plan())))
    assert not_in_plan["plan"]["state"] == "missing"


def test_trace_is_absent_without_selection():
    schedule = build_schedule([_bar("N1", "E1")], project_name="x")
    assert build_view_model(None, schedule, include_svg=False)["trace"] is None


def test_api_trace_reads_verified_session_plan(tmp_path, monkeypatch):
    monkeypatch.setattr(session_store_mod, "ROOT", tmp_path)
    store = SessionStore()
    monkeypatch.setattr(web_app, "store", store)
    client = TestClient(web_app.app)

    session = store.create(project_name="Obra real", source_filename="p.dxf")
    session.approved_schedule = _approved("Obra real")
    store.save(session)
    assert client.post(f"/api/sessions/{session.id}/plan-corte").status_code == 200

    response = client.get(f"/api/sessions/{session.id}/view-model?include_svg=false&mark=A")
    assert response.status_code == 200
    stages = {s["id"]: s for s in response.json()["trace"]["stages"]}
    assert stages["approval"]["state"] == "ok"
    assert stages["plan"]["state"] == "ok"
    assert "Ing. Pérez" in " ".join(v for _, v in stages["approval"]["facts"])

    without_selection = client.get(f"/api/sessions/{session.id}/view-model?include_svg=false")
    assert without_selection.json()["trace"] is None

    plan_path = Path(store.load(session.id).files["plan_corte_json"])
    plan_path.write_bytes(plan_path.read_bytes().replace(b'"Obra real"', b'"Obra otra"'))
    tampered = client.get(f"/api/sessions/{session.id}/view-model?include_svg=false&mark=A")
    assert tampered.status_code == 200
    tampered_plan = {s["id"]: s for s in tampered.json()["trace"]["stages"]}["plan"]
    assert tampered_plan["state"] == "blocked"
