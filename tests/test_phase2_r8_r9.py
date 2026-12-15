"""R8 descargas HMAC+artefactos · R9 link_id efectivos."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

import despiece.web.app as web_app
from despiece.export.excel import export_schedule_excel
from despiece.export.json_export import export_schedule_json
from despiece.export.supplier import export_supplier_bundle
from despiece.geometry.figures_factory import straight
from despiece.models.bar import BarInstance, BarMark
from despiece.models.figures import FigureCode, RebarFigure
from despiece.models.schedule import Schedule, effective_link_id
from despiece.schedule.builder import build_schedule
from despiece.validation import (
    bind_approval_artifacts,
    mark_schedule_approved,
    sha256_file,
    verify_schedule,
)
from despiece.validation.origin import ORIGIN_BBS, attach_provenance
from despiece.visualization.linking.index import build_link_index
from despiece.web import session_store as session_store_mod
from despiece.web.app import app
from despiece.web.session_store import SessionStore


def _fig():
    return RebarFigure(code=FigureCode.STRAIGHT, legs={"A": 1.0})


def _approve_with_artifacts(tmp_path: Path):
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
    schedule = build_schedule(bars, project_name="R8")
    attach_provenance(schedule, origin_type=ORIGIN_BBS, project_id="R8")
    report = verify_schedule(schedule, acknowledge_warnings=True)
    approved = mark_schedule_approved(
        schedule, reviewed_by="Ing. Pérez", verification=report
    )
    excel = export_schedule_excel(approved, tmp_path / "aprobada.xlsx")
    json_path = export_schedule_json(approved, tmp_path / "aprobada.json")
    bundle = export_supplier_bundle(
        approved, tmp_path, stem="pedido", supplier_name=""
    )
    bind_approval_artifacts(
        approved,
        {
            "aprobada_xlsx": excel,
            "aprobada_json": json_path,
            "proveedor_xlsx": bundle["excel"],
            "proveedor_csv": bundle["csv"],
            "proveedor_json": bundle["json"],
        },
    )
    return approved, {
        "aprobada_xlsx": excel,
        "aprobada_json": json_path,
        "proveedor_xlsx": bundle["excel"],
        "proveedor_csv": bundle["csv"],
        "proveedor_json": bundle["json"],
    }


def test_r8_download_blocks_tampered_schedule(tmp_path, monkeypatch):
    root = tmp_path / "sess"
    monkeypatch.setattr(session_store_mod, "ROOT", root)
    store = SessionStore()
    monkeypatch.setattr(web_app, "store", store)

    approved, files = _approve_with_artifacts(tmp_path / "arts")
    approved.marks[0].notes = "TAMPER"

    session = store.create(project_name="R8", source_filename="t.dxf")
    session.approved_schedule = approved
    session.files.update({k: str(v) for k, v in files.items()})
    store.save(session)

    client = TestClient(app)
    for kind in ("aprobada", "proveedor", "proveedor-csv", "proveedor-json"):
        res = client.get(f"/api/sessions/{session.id}/download/{kind}")
        assert res.status_code == 400, kind


def test_r8_download_blocks_tampered_file_bytes(tmp_path, monkeypatch):
    root = tmp_path / "sess"
    monkeypatch.setattr(session_store_mod, "ROOT", root)
    store = SessionStore()
    monkeypatch.setattr(web_app, "store", store)

    approved, files = _approve_with_artifacts(tmp_path / "arts")
    # Alterar Excel en disco sin tocar la cartilla
    path = Path(files["aprobada_xlsx"])
    path.write_bytes(path.read_bytes() + b"\x00TAMPER")

    session = store.create(project_name="R8f", source_filename="t.dxf")
    session.approved_schedule = approved
    session.files.update({k: str(v) for k, v in files.items()})
    store.save(session)

    client = TestClient(app)
    res = client.get(f"/api/sessions/{session.id}/download/aprobada")
    assert res.status_code == 400
    assert "huella" in res.json()["detail"].lower() or "integridad" in res.json()["detail"].lower()


def test_r8_download_ok_when_intact(tmp_path, monkeypatch):
    root = tmp_path / "sess"
    monkeypatch.setattr(session_store_mod, "ROOT", root)
    store = SessionStore()
    monkeypatch.setattr(web_app, "store", store)

    approved, files = _approve_with_artifacts(tmp_path / "arts")
    assert approved.approval_artifact_hashes
    assert sha256_file(files["aprobada_xlsx"]) == approved.approval_artifact_hashes[
        "aprobada_xlsx"
    ]

    session = store.create(project_name="R8ok", source_filename="t.dxf")
    session.approved_schedule = approved
    session.files.update({k: str(v) for k, v in files.items()})
    store.save(session)

    client = TestClient(app)
    res = client.get(f"/api/sessions/{session.id}/download/aprobada")
    assert res.status_code == 200
    res2 = client.get(f"/api/sessions/{session.id}/download/proveedor")
    assert res2.status_code == 200


def test_r9_effective_id_collision_rejected_by_schedule():
    with pytest.raises(ValidationError, match="link_id efectivo duplicado"):
        Schedule(
            project_name="R9",
            marks=[
                BarMark(
                    mark="01",
                    link_id="",  # → 01::1
                    diameter_code="12mm",
                    figure=_fig(),
                    cut_length_m=1.0,
                    quantity=1,
                ),
                BarMark(
                    mark="02",
                    link_id="01::1",  # colisiona con generado
                    diameter_code="12mm",
                    figure=_fig(),
                    cut_length_m=1.0,
                    quantity=1,
                ),
            ],
        )


def test_r9_build_link_index_refuses_silent_overwrite():
    # Bypass validator para ejercitar defensa del índice
    m1 = BarMark(
        mark="01",
        link_id="",
        diameter_code="12mm",
        figure=_fig(),
        cut_length_m=1.0,
        quantity=1,
        cad_handles=["H1"],
    )
    m2 = BarMark(
        mark="02",
        link_id="01::1",
        diameter_code="12mm",
        figure=_fig(),
        cut_length_m=1.0,
        quantity=1,
        cad_handles=["H2"],
    )
    assert effective_link_id(m1, 1) == effective_link_id(m2, 2) == "01::1"
    schedule = Schedule.model_construct(project_name="R9idx", marks=[m1, m2])
    with pytest.raises(ValueError, match="duplicado en índice"):
        build_link_index(schedule)
