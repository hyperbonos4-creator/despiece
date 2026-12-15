"""El gráfico del plan dibuja piezas, kerf y remanente sin volver a optimizar."""

from __future__ import annotations

from datetime import UTC

from despiece.optimization.types import CutPattern, CutPiece, CutPlan, DiameterCutPlan, WasteReport
from despiece.visualization.cut_plan_svg import render_plan_svg


def _sample_plan() -> CutPlan:
    return CutPlan(
        project_name="DEMO DESPIECE",
        per_diameter=[
            DiameterCutPlan(
                diameter_code="#5",
                stock_length_m=12,
                patterns=[
                    CutPattern(
                        stock_length_m=12,
                        cuts=[
                            CutPiece(mark="N1", length_m=5.4, count=1),
                            CutPiece(mark="N2", length_m=4.2, count=1),
                        ],
                        remnant_m=2.397,
                        scrap_m=0,
                        kerf_total_m=0.003,
                        bar_count=1,
                    )
                ],
                bars_used=1,
                utilization_pct=80,
                solver="exact_dp",
            )
        ],
        waste=WasteReport(utilization_pct=80, useful_kg=10, scrap_kg=0.1),
    )


def test_plan_svg_draws_marks_kerf_and_remnant():
    plan = _sample_plan()
    svg = render_plan_svg(plan)
    assert 'data-mark="N1"' in svg
    assert 'data-mark="N2"' in svg
    assert "plan-kerf" in svg
    assert "plan-remnant" in svg
    assert "kerf 0.003 m" in svg
    assert "remanente 2.397 m" in svg


def test_corte_page_uses_only_the_session_plan(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    import despiece.web.app as web_app
    from despiece.models.schedule import Schedule
    from despiece.web import session_store as session_store_mod
    from despiece.web.app import app
    from despiece.web.session_store import SessionStore

    monkeypatch.setattr(session_store_mod, "ROOT", tmp_path)
    store = SessionStore()
    monkeypatch.setattr(web_app, "store", store)
    client = TestClient(app)

    missing_session = client.get("/corte")
    assert missing_session.status_code == 400
    assert "Falta la sesión" in missing_session.text
    assert "data-mark=" not in missing_session.text

    ignored_which = client.get("/corte?which=exacto")
    assert ignored_which.status_code == 400
    assert "82.01" not in ignored_which.text

    empty = store.create(project_name="Borrador", source_filename="plano.dxf")
    empty.schedule = Schedule(project_name="Borrador", marks=[])
    store.save(empty)
    without_plan = client.get(f"/corte?session={empty.id}")
    assert without_plan.status_code == 200
    assert "no tiene plan de corte" in without_plan.text
    assert "data-mark=" not in without_plan.text
    assert "82.01" not in without_plan.text

    outside = tmp_path / "otro" / "Plan_de_Corte.json"
    outside.parent.mkdir()
    outside.write_text(_sample_plan().model_dump_json(), encoding="utf-8")
    empty.files["plan_corte_json"] = str(outside)
    store.save(empty)
    rejected = client.get(f"/corte?session={empty.id}")
    assert rejected.status_code == 200
    assert "no tiene plan de corte" in rejected.text
    assert "data-mark=" not in rejected.text

    # Un JSON de plan dentro de la sesión pero sin cartilla aprobada ni huella
    # no se dibuja: es el mismo control que la descarga.
    orphan = store.create(project_name="DEMO DESPIECE", source_filename="plano.dxf")
    orphan.schedule = Schedule(project_name="DEMO DESPIECE", marks=[])
    plan_path = orphan.dir() / "Plan_de_Corte.json"
    plan_path.write_text(_sample_plan().model_dump_json(), encoding="utf-8")
    orphan.files["plan_corte_json"] = str(plan_path)
    store.save(orphan)
    blocked = client.get(f"/corte?session={orphan.id}")
    assert blocked.status_code == 400
    assert "integridad no verificada" in blocked.text
    assert "data-mark=" not in blocked.text


def _approved(project: str):
    from datetime import datetime

    from despiece.geometry.figures_factory import straight
    from despiece.models.bar import BarMark
    from despiece.models.schedule import Schedule
    from despiece.validation.approval_seal import sign_approval_evidence
    from despiece.validation.engine import schedule_content_hash

    schedule = Schedule(
        project_name=project,
        marks=[
            BarMark(
                mark="A",
                diameter_code="12mm",
                figure=straight(2.0),
                cut_length_m=2.0,
                quantity=2,
            )
        ],
    )
    schedule.status = "approved"
    schedule.reviewed_by = "Ing. Pérez"
    schedule.approved_at = datetime.now(UTC)
    schedule.approval_engine_version = "test"
    schedule.approval_verification_status = "pass"
    schedule.approval_verification_hash = "ab" * 32
    schedule.approval_content_hash = schedule_content_hash(schedule)
    schedule.approval_seal = sign_approval_evidence(schedule)
    return schedule


def test_corte_page_draws_verified_session_plan_and_blocks_tampering(tmp_path, monkeypatch):
    from pathlib import Path

    from fastapi.testclient import TestClient

    import despiece.web.app as web_app
    from despiece.web import session_store as session_store_mod
    from despiece.web.app import app
    from despiece.web.session_store import SessionStore

    monkeypatch.setattr(session_store_mod, "ROOT", tmp_path)
    store = SessionStore()
    monkeypatch.setattr(web_app, "store", store)
    client = TestClient(app)

    session = store.create(project_name="Obra real", source_filename="plano.dxf")
    session.approved_schedule = _approved("Obra real")
    store.save(session)
    created = client.post(f"/api/sessions/{session.id}/plan-corte")
    assert created.status_code == 200, created.text

    shown = client.get(f"/corte?session={session.id}")
    assert shown.status_code == 200
    assert 'data-mark="A"' in shown.text
    assert "NO VÁLIDO PARA FABRICACIÓN" not in shown.text
    assert "sello y huella verificados" in shown.text

    stored = store.load(session.id)
    plan_path = Path(stored.files["plan_corte_json"])
    original = plan_path.read_bytes()
    plan_path.write_bytes(original.replace(b'"Obra real"', b'"Obra otra"'))
    tampered = client.get(f"/corte?session={session.id}")
    assert tampered.status_code == 400
    assert "data-mark=" not in tampered.text
    plan_path.write_bytes(original)
    assert client.get(f"/corte?session={session.id}").status_code == 200

    stored.approved_schedule.status = "draft"
    store.save(stored)
    revoked = client.get(f"/corte?session={session.id}")
    assert revoked.status_code == 400
    assert "data-mark=" not in revoked.text


def test_corte_banner_marks_demo_session_as_not_for_fabrication(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    import despiece.web.app as web_app
    from despiece.web import session_store as session_store_mod
    from despiece.web.app import app
    from despiece.web.session_store import SessionStore

    monkeypatch.setattr(session_store_mod, "ROOT", tmp_path)
    store = SessionStore()
    monkeypatch.setattr(web_app, "store", store)
    client = TestClient(app)
    session = store.create(project_name="DEMO DESPIECE", source_filename="plano.dxf")
    session.approved_schedule = _approved("DEMO DESPIECE")
    store.save(session)
    assert client.post(f"/api/sessions/{session.id}/plan-corte").status_code == 200
    shown = client.get(f"/corte?session={session.id}")
    assert shown.status_code == 200
    assert "NO VÁLIDO PARA FABRICACIÓN" in shown.text
