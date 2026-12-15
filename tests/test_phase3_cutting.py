"""Fase 3 — plan de corte sobre cartilla APPROVED."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from despiece.bbs.convert import schedule_from_rows
from despiece.bbs.sdi import load_sdi
from despiece.geometry.figures_factory import straight
from despiece.models.bar import BarMark
from despiece.models.schedule import Schedule
from despiece.optimization.constraints import PlantProfile
from despiece.optimization.plan import PlanRejected, build_cut_plan
from despiece.optimization.plan_export import export_plan_bundle, export_plan_excel
from datetime import datetime, timezone

from despiece.models.review import ReviewValidationError
from despiece.validation.approval_seal import (
    assert_approval_seal_valid,
    sign_approval_evidence,
)
from despiece.validation.engine import schedule_content_hash
from despiece.web.app import app

SDI = Path(__file__).resolve().parents[1] / "examples" / "real" / "1001.SDI"


def _mark(mark: str, length: float, qty: int, diameter: str = "12mm") -> BarMark:
    return BarMark(
        mark=mark,
        diameter_code=diameter,
        figure=straight(length),
        cut_length_m=length,
        quantity=qty,
    )


def _approve(schedule: Schedule) -> Schedule:
    """Aprobación con sello HMAC real (no basta recalcular el hash público)."""
    schedule.status = "approved"
    schedule.reviewed_by = "Ing. Pérez"
    schedule.approved_at = datetime.now(timezone.utc)
    schedule.approval_engine_version = "test"
    schedule.approval_verification_status = "pass"
    schedule.approval_verification_hash = "ab" * 32
    schedule.approval_content_hash = schedule_content_hash(schedule)
    schedule.approval_seal = sign_approval_evidence(schedule)
    return schedule


def test_rejects_draft_and_stale():
    draft = Schedule(
        project_name="Draft",
        marks=[_mark("A", 2.0, 2)],
    )
    try:
        build_cut_plan(draft)
        raise AssertionError("debía rechazar draft")
    except PlanRejected as exc:
        assert exc.exit_code == 2

    approved = _approve(
        Schedule(project_name="Stale", marks=[_mark("A", 2.0, 2)])
    )
    approved.marks[0].quantity = 9
    try:
        build_cut_plan(approved)
        raise AssertionError("debía rechazar stale")
    except PlanRejected as exc:
        assert exc.exit_code == 2


def test_synthetic_12m_is_feasible_and_reproducible(tmp_path):
    """300×2.35 + 180×3.15 + 120×1.80 en stock 12 m."""
    schedule = _approve(
        Schedule(
            project_name="Sintetico",
            marks=[
                _mark("P235", 2.35, 300),
                _mark("P315", 3.15, 180),
                _mark("P180", 1.80, 120),
            ],
        )
    )
    before = [(m.mark, m.quantity, m.cut_length_m) for m in schedule.marks]
    plan = build_cut_plan(schedule)
    again = build_cut_plan(schedule)
    after = [(m.mark, m.quantity, m.cut_length_m) for m in schedule.marks]
    assert before == after
    assert plan.model_dump() == again.model_dump()

    assert len(plan.per_diameter) == 1
    diam = plan.per_diameter[0]
    assert diam.bars_used > 0
    assert diam.utilization_pct > 0
    covered: dict[str, int] = {}
    for pattern in diam.patterns:
        used = sum(c.length_m * c.count for c in pattern.cuts)
        used += pattern.kerf_total_m + pattern.remnant_m + pattern.scrap_m
        assert used <= pattern.stock_length_m + 1e-6
        for cut in pattern.cuts:
            covered[cut.mark] = covered.get(cut.mark, 0) + cut.count * pattern.bar_count
    assert covered == {"P180": 120, "P235": 300, "P315": 180}
    assert plan.waste.scrap_kg >= 0
    assert plan.waste.stock_kg > plan.waste.useful_kg * 0.5

    xlsx = export_plan_excel(plan, tmp_path / "Plan_de_Corte.xlsx")
    assert xlsx.exists() and xlsx.stat().st_size > 1000


def test_uk_approved_schedule_smoke():
    rows = load_sdi(SDI)
    schedule = _approve(schedule_from_rows(rows, project_name="UK corte"))
    plan = build_cut_plan(schedule)
    assert plan.per_diameter
    assert plan.schedule_hash == schedule.approval_content_hash
    total_bars = sum(p.bars_used for p in plan.per_diameter)
    assert total_bars > 0
    assert 0 < plan.waste.utilization_pct <= 100


def test_hmac_required_for_cut_plan():
    bare = Schedule(project_name="Fake", status="approved", marks=[_mark("A", 2.0, 1)])
    bare.reviewed_by = "Ing. Pérez"
    bare.approved_at = datetime.now(timezone.utc)
    bare.approval_verification_hash = "cd" * 32
    bare.approval_verification_status = "pass"
    bare.approval_content_hash = schedule_content_hash(bare)
    try:
        build_cut_plan(bare)
        raise AssertionError("sin sello debía rechazarse")
    except PlanRejected as exc:
        assert exc.exit_code == 2

    sealed = _approve(Schedule(project_name="Seal", marks=[_mark("A", 2.0, 1)]))
    sealed.approval_seal = "0" * 64
    try:
        build_cut_plan(sealed)
        raise AssertionError("sello alterado")
    except PlanRejected as exc:
        assert exc.exit_code == 2

    ok = _approve(Schedule(project_name="Ok", marks=[_mark("A", 2.0, 2)]))
    plan = build_cut_plan(ok)
    ok.marks[0].quantity = 9
    try:
        build_cut_plan(ok)
        raise AssertionError("contenido mutado")
    except PlanRejected as exc:
        assert exc.exit_code == 2
    assert plan.per_diameter


def test_machine_limits_and_no_mix_and_min_bars():
    long_piece = _approve(Schedule(project_name="Max", marks=[_mark("A", 5.0, 1)]))
    limited = PlantProfile(max_piece_length_m=2.0, kerf_m=0.0)
    try:
        build_cut_plan(long_piece, limited)
        raise AssertionError("max_piece exacto")
    except PlanRejected as exc:
        assert exc.exit_code == 4

    limited_multi = PlantProfile(
        commercial_lengths_m=[6.0, 12.0],
        max_piece_length_m=2.0,
        kerf_m=0.0,
    )
    try:
        build_cut_plan(long_piece, limited_multi)
        raise AssertionError("max_piece FFD")
    except PlanRejected as exc:
        assert exc.exit_code == 4

    mixed = _approve(
        Schedule(
            project_name="Mix",
            marks=[_mark("A", 5.0, 1), _mark("B", 5.0, 1)],
        )
    )
    separated = build_cut_plan(
        mixed,
        PlantProfile(kerf_m=0.0, min_remnant_m=0.4, allow_mixed_marks_on_stock=False),
    )
    assert separated.per_diameter[0].bars_used == 2
    for pattern in separated.per_diameter[0].patterns:
        marks = {cut.mark for cut in pattern.cuts}
        assert len(marks) == 1

    two = _approve(Schedule(project_name="Bars", marks=[_mark("A", 5.0, 2)]))
    packed = build_cut_plan(
        two,
        PlantProfile(commercial_lengths_m=[6.0, 12.0], kerf_m=0.0, min_remnant_m=0.4),
    )
    assert packed.per_diameter[0].bars_used == 1
    assert packed.per_diameter[0].patterns[0].stock_length_m == 12.0


def test_exact_solver_on_small_instance_and_shortest_stock():
    small = _approve(
        Schedule(
            project_name="Exacto",
            marks=[_mark("A", 5.0, 4)],
        )
    )
    plan = build_cut_plan(small, PlantProfile(kerf_m=0.0, min_remnant_m=0.5))
    assert plan.per_diameter[0].solver == "exact_dp"
    assert plan.per_diameter[0].bars_used == 2

    mixed = _approve(Schedule(project_name="Stock", marks=[_mark("S", 5.0, 1)]))
    plan2 = build_cut_plan(
        mixed,
        PlantProfile(commercial_lengths_m=[6.0, 12.0], kerf_m=0.0, min_remnant_m=0.3),
    )
    assert plan2.per_diameter[0].solver == "heuristic_ffd"
    assert plan2.per_diameter[0].patterns[0].stock_length_m == 12.0


def test_unknown_diameter_and_pdf_cm(tmp_path):
    bad = _approve(
        Schedule(project_name="BadD", marks=[_mark("X", 1.0, 1, diameter="99zz")])
    )
    try:
        build_cut_plan(bad)
        raise AssertionError("diámetro desconocido")
    except PlanRejected as exc:
        assert exc.exit_code == 4
        assert "Diámetro" in str(exc)

    schedule = _approve(
        Schedule(
            project_name="CM",
            marks=[_mark("A", 2.0, 2), _mark("B", 3.2, 3), _mark("C", 1.1, 4)],
        )
    )
    plan = build_cut_plan(schedule, PlantProfile(export_unit="cm", kerf_m=0.0))
    assert plan.export_unit == "cm"
    assert sum(len(item.patterns) for item in plan.per_diameter) >= 2
    files = export_plan_bundle(plan, tmp_path)
    assert files["pdf"].exists() and files["pdf"].stat().st_size > 200
    csv_text = files["csv"].read_text(encoding="utf-8")
    assert "stock_cm" in csv_text
    raw = files["json"].read_text(encoding="utf-8")
    assert '"stock_length_m": 12.0' in raw or '"stock_length_m":12.0' in raw


def test_pdf_survives_characters_outside_latin1_without_touching_the_plan(tmp_path):
    """Helvetica solo cubre Latin-1: un nombre con CJK/símbolos no tumba el PDF ni altera datos."""
    from despiece.optimization.plan_export import _pdf_text

    # Latin-1 (acentos, Ñ, ú) se conserva; lo demás se sustituye, nunca revienta.
    assert _pdf_text("Ñandú ≥ 鋼筋 — “x”") == "Ñandú ? ?? ? ?x?"
    assert _pdf_text(12.5) == "12.5"

    name = "Torre Parque — “Ñandú” 鋼筋 ≥ Ω"
    schedule = _approve(
        Schedule(
            project_name=name,
            marks=[_mark("Ω1", 2.0, 2), _mark("鋼-2", 3.2, 3), _mark("C", 1.1, 4)],
        )
    )
    plan = build_cut_plan(schedule, PlantProfile(kerf_m=0.0))
    before = plan.model_dump()

    files = export_plan_bundle(plan, tmp_path)

    assert files["pdf"].read_bytes().startswith(b"%PDF")
    assert files["pdf"].stat().st_size > 200
    # exportar no cambia el plan en memoria ...
    assert plan.model_dump() == before
    # ... y los datos que viajan en JSON conservan el texto original, sin sustituciones
    import json

    saved = json.loads(files["json"].read_text(encoding="utf-8"))
    assert saved["project_name"] == name
    marks = {c["mark"] for d in saved["per_diameter"] for p in d["patterns"] for c in p["cuts"]}
    assert {"Ω1", "鋼-2", "C"} <= marks


def test_api_plan_corte_without_approval_is_409(tmp_path, monkeypatch):
    import despiece.web.app as web_app
    from despiece.web import session_store as session_store_mod
    from despiece.web.session_store import SessionStore

    monkeypatch.setattr(session_store_mod, "ROOT", tmp_path)
    store = SessionStore()
    monkeypatch.setattr(web_app, "store", store)
    session = store.create(project_name="Draft", source_filename="x.dxf")
    session.schedule = Schedule(project_name="Draft", marks=[_mark("A", 1.2, 2)])
    store.save(session)

    client = TestClient(app)
    missing = client.post("/api/sessions/no-such/plan-corte")
    assert missing.status_code == 404
    denied = client.post(f"/api/sessions/{session.id}/plan-corte")
    assert denied.status_code == 409


def test_exact_prefers_reusable_remnant_on_tie():
    """Mismas varillas: el DP se queda con más remanente reutilizable."""
    schedule = _approve(
        Schedule(
            project_name="Rem",
            marks=[_mark("L7", 7.0, 1), _mark("L2", 2.0, 2)],
        )
    )
    plan = build_cut_plan(
        schedule,
        PlantProfile(commercial_lengths_m=[10.0], kerf_m=0.0, min_remnant_m=3.0),
    )
    diam = plan.per_diameter[0]
    assert diam.solver == "exact_dp"
    assert diam.bars_used == 2
    reusable = sum(pattern.remnant_m * pattern.bar_count for pattern in diam.patterns)
    assert reusable == 9.0


def test_pattern_budget_falls_back_to_heuristic():
    schedule = _approve(
        Schedule(
            project_name="Budget",
            marks=[
                _mark("A", 0.4, 8),
                _mark("B", 0.5, 8),
                _mark("C", 0.6, 8),
                _mark("D", 0.7, 8),
            ],
        )
    )
    plan = build_cut_plan(schedule, PlantProfile(kerf_m=0.0, min_remnant_m=0.05))
    assert plan.per_diameter[0].solver == "heuristic_ffd"
    covered: dict[str, int] = {}
    for pattern in plan.per_diameter[0].patterns:
        for cut in pattern.cuts:
            covered[cut.mark] = covered.get(cut.mark, 0) + cut.count * pattern.bar_count
    assert covered == {"A": 8, "B": 8, "C": 8, "D": 8}


def test_api_plan_corte_downloads(tmp_path, monkeypatch):
    import despiece.web.app as web_app
    from despiece.web import session_store as session_store_mod
    from despiece.web.session_store import SessionStore

    monkeypatch.setattr(session_store_mod, "ROOT", tmp_path)
    store = SessionStore()
    monkeypatch.setattr(web_app, "store", store)
    session = store.create(project_name="Corte", source_filename="x.dxf")
    session.approved_schedule = _approve(
        Schedule(project_name="Corte", marks=[_mark("A", 2.0, 2)])
    )
    store.save(session)

    client = TestClient(app)
    created = client.post(f"/api/sessions/{session.id}/plan-corte")
    assert created.status_code == 200, created.text
    for kind in ("plan-corte", "plan-corte-pdf", "plan-corte-csv", "plan-corte-json"):
        downloaded = client.get(f"/api/sessions/{session.id}/download/{kind}")
        assert downloaded.status_code == 200, kind
        assert len(downloaded.content) > 20

    stored = store.load(session.id)
    csv_path = Path(stored.files["plan_corte_csv"])
    csv_path.write_bytes(csv_path.read_bytes() + b"\nTAMPER")
    tampered = client.get(f"/api/sessions/{session.id}/download/plan-corte-csv")
    assert tampered.status_code == 400
    still_ok = client.get(f"/api/sessions/{session.id}/download/plan-corte")
    assert still_ok.status_code == 200

    stored.approved_schedule.marks[0].quantity = 99
    store.save(stored)
    stale = client.get(f"/api/sessions/{session.id}/download/plan-corte")
    assert stale.status_code == 400


def test_status_change_keeps_previous_hmac_but_invalidates_it():
    """Cambiar status sin re-firmar conserva el sello viejo y lo invalida."""
    schedule = _approve(Schedule(project_name="Estado", marks=[_mark("A", 2.0, 1)]))
    previous = schedule.approval_seal
    schedule.status = "draft"
    assert schedule.approval_seal == previous
    with pytest.raises(ReviewValidationError, match="Sello|alterada"):
        assert_approval_seal_valid(schedule)


def test_api_plan_downloads_blocked_when_status_leaves_approved(tmp_path, monkeypatch):
    import despiece.web.app as web_app
    from despiece.web import session_store as session_store_mod
    from despiece.web.session_store import SessionStore

    monkeypatch.setattr(session_store_mod, "ROOT", tmp_path)
    store = SessionStore()
    monkeypatch.setattr(web_app, "store", store)
    session = store.create(project_name="Estado", source_filename="x.dxf")
    session.approved_schedule = _approve(
        Schedule(project_name="Estado", marks=[_mark("A", 2.0, 2)])
    )
    store.save(session)

    client = TestClient(app)
    created = client.post(f"/api/sessions/{session.id}/plan-corte")
    assert created.status_code == 200, created.text
    for kind in ("plan-corte", "plan-corte-pdf", "plan-corte-csv", "plan-corte-json"):
        ok = client.get(f"/api/sessions/{session.id}/download/{kind}")
        assert ok.status_code == 200, kind

    stored = store.load(session.id)
    stored.approved_schedule.status = "draft"
    store.save(stored)
    for kind in ("plan-corte", "plan-corte-pdf", "plan-corte-csv", "plan-corte-json"):
        blocked = client.get(f"/api/sessions/{session.id}/download/{kind}")
        assert blocked.status_code == 400, kind
        assert "ya no está aprobada" in blocked.json()["detail"]
