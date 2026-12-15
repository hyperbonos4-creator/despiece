"""`despiece view` con una cartilla aprobada: del JSON al plan de corte verificado."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from typer.testing import CliRunner

import despiece.web.app as web_app
from despiece.cli import app as cli_app
from despiece.web import session_store as session_store_mod
from despiece.web.session_store import SessionStore

from test_cut_plan_svg import _approved


@pytest.fixture()
def workspace(tmp_path, monkeypatch):
    import uvicorn

    monkeypatch.setattr(session_store_mod, "ROOT", tmp_path / "sessions")
    monkeypatch.setattr(uvicorn, "run", lambda *a, **k: None)
    monkeypatch.setattr("webbrowser.open", lambda *a, **k: None)
    store = SessionStore()
    monkeypatch.setattr(web_app, "store", store)
    return tmp_path, store


def _sessions() -> set[str]:
    return {p.name for p in session_store_mod.ROOT.glob("*") if p.is_dir()}


def _run_view(path: Path) -> tuple[str, str]:
    """Ejecuta `despiece view`; devuelve (id de la sesión creada, salida).

    El id sale del almacén, no de parsear la salida de Rich: el ancho de la
    consola cambia entre entornos y partía la URL en dos líneas.
    """
    before = _sessions()
    result = CliRunner().invoke(cli_app, ["view", str(path), "--no-open"])
    assert result.exit_code == 0, result.output
    created = _sessions() - before
    assert len(created) == 1, f"se esperaba una sesión nueva, hay {created}"
    return created.pop(), result.output


def test_view_routes_approved_json_to_plan_and_downloads(workspace):
    tmp_path, store = workspace
    cartilla = tmp_path / "aprobada.json"
    cartilla.write_text(_approved("Obra CLI").model_dump_json(), encoding="utf-8")

    session_id, _ = _run_view(cartilla)
    session = store.load(session_id)
    assert session.approved_schedule is not None
    assert session.approved_schedule.status == "approved"

    client = TestClient(web_app.app)
    model = client.get(f"/api/sessions/{session_id}/view-model?include_svg=false")
    assert model.status_code == 200
    assert model.json()["schedule"]["status"] == "approved"

    created = client.post(f"/api/sessions/{session_id}/plan-corte")
    assert created.status_code == 200, created.text
    shown = client.get(f"/corte?session={session_id}")
    assert shown.status_code == 200
    assert 'data-mark="A"' in shown.text
    for kind in ("plan-corte", "plan-corte-pdf", "plan-corte-csv", "plan-corte-json"):
        assert client.get(f"/api/sessions/{session_id}/download/{kind}").status_code == 200

    # El sello se vuelve a exigir en cada lectura: alterar la cartilla guardada lo bloquea.
    stored = store.load(session_id)
    stored.approved_schedule.marks[0].quantity = 99
    store.save(stored)
    assert client.get(f"/api/sessions/{session_id}/view-model?include_svg=false").status_code == 400
    assert client.get(f"/corte?session={session_id}").status_code == 400


def test_view_keeps_draft_json_out_of_approved_slot(workspace):
    tmp_path, store = workspace
    draft = _approved("Obra borrador")
    draft.status = "draft"
    cartilla = tmp_path / "borrador.json"
    cartilla.write_text(draft.model_dump_json(), encoding="utf-8")

    session_id, _ = _run_view(cartilla)
    assert store.load(session_id).approved_schedule is None

    client = TestClient(web_app.app)
    assert client.post(f"/api/sessions/{session_id}/plan-corte").status_code == 409
    assert "no tiene plan de corte" in client.get(f"/corte?session={session_id}").text


def test_view_works_with_colored_console_output(workspace, monkeypatch):
    """Con color forzado (CI, FORCE_COLOR, terminal real) Rich mete códigos ANSI
    dentro de la URL: la prueba no puede depender de leer el id de la salida."""
    from rich.console import Console

    import despiece.cli as cli_mod

    monkeypatch.setattr(
        cli_mod, "console", Console(width=30, force_terminal=True, color_system="truecolor")
    )
    tmp_path, store = workspace
    cartilla = tmp_path / "color.json"
    cartilla.write_text(_approved("Obra color").model_dump_json(), encoding="utf-8")
    session_id, output = _run_view(cartilla)
    assert "\x1b[" in output  # la salida sí viene con códigos de color
    assert "session=" not in output  # y la URL queda partida: no se puede parsear
    assert store.load(session_id).approved_schedule is not None
