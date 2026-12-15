"""Historial de versiones por marca: qué hizo cada versión de la cartilla con la fila."""

from __future__ import annotations

from dataclasses import dataclass, field

import pytest
from fastapi.testclient import TestClient
from typer.testing import CliRunner

import despiece.web.app as web_app
from despiece.cli import app as cli_app
from despiece.visualization.versions import EMPTY_NOTE, mark_history, record_version, snapshot
from despiece.web import session_store as session_store_mod
from despiece.web.session_store import SessionStore

from test_cut_plan_svg import _approved


@dataclass
class _Session:
    versions: list = field(default_factory=list)


def _key(schedule) -> str:
    from despiece.models.schedule import effective_link_id

    return effective_link_id(schedule.marks[0], 1)


def test_record_version_numbers_events_and_skips_exact_repeats():
    schedule = _approved("Hist")
    session = _Session()
    assert record_version(session, schedule, "importada") is True
    assert record_version(session, schedule, "importada") is False  # nada cambió
    assert record_version(session, schedule, "aprobada") is True  # otro evento
    assert [v["version"] for v in session.versions] == [1, 2]
    assert session.versions[1]["content_hash"] == schedule.approval_content_hash
    assert record_version(session, None, "importada") is False


def test_history_reports_added_changed_unchanged_and_removed():
    schedule = _approved("Hist")
    key = _key(schedule)
    session = _Session()
    record_version(session, schedule, "importada")
    record_version(session, schedule, "aprobada")

    schedule.marks[0].quantity += 3
    record_version(session, schedule, "borrador_desde_aprobada")

    schedule.marks = schedule.marks[1:]
    record_version(session, schedule, "importada")

    history = mark_history(session.versions, key)
    assert [e["change"] for e in history["entries"]] == [
        "added",
        "unchanged",
        "changed",
        "removed",
    ]
    changed = history["entries"][2]
    fields = {d[0]: d for d in changed["diffs"]}
    assert "quantity" in fields and fields["quantity"][2] != fields["quantity"][1]
    assert "total_weight_kg" in fields  # el peso calculado también se mueve
    assert history["changed"] is True
    assert history["entries"][2]["label"] == "Borrador creado desde la aprobada"


def test_history_of_a_mark_that_never_changed_says_so():
    schedule = _approved("Hist")
    session = _Session()
    record_version(session, schedule, "importada")
    record_version(session, schedule, "aprobada")
    history = mark_history(session.versions, _key(schedule))
    assert history["changed"] is False
    assert [e["change"] for e in history["entries"]] == ["added", "unchanged"]


def test_no_versions_is_stated_not_invented():
    history = mark_history([], "X::1")
    assert history == {"versions": 0, "entries": [], "changed": False, "note": EMPTY_NOTE}
    # una marca que no existe en ninguna versión tampoco inventa entradas
    session = _Session()
    record_version(session, _approved("Hist"), "importada")
    assert mark_history(session.versions, "NO-EXISTE::1")["entries"] == []


def test_snapshot_keeps_only_comparable_values():
    schedule = _approved("Hist")
    snap = snapshot(schedule, event="importada", number=1)
    sig = next(iter(snap["marks"].values()))
    assert set(sig) >= {"diameter", "figure", "quantity", "total_weight_kg", "_mark"}
    assert "approval_seal" not in str(snap)  # no se copia el sello a la foto


@pytest.fixture()
def workspace(tmp_path, monkeypatch):
    import uvicorn

    monkeypatch.setattr(session_store_mod, "ROOT", tmp_path / "sessions")
    monkeypatch.setattr(uvicorn, "run", lambda *a, **k: None)
    monkeypatch.setattr("webbrowser.open", lambda *a, **k: None)
    store = SessionStore()
    monkeypatch.setattr(web_app, "store", store)
    return tmp_path, store


def _new_session(tmp_path, store):
    path = tmp_path / "aprobada.json"
    path.write_text(_approved("Obra versiones").model_dump_json(), encoding="utf-8")
    before = {p.name for p in session_store_mod.ROOT.glob("*") if p.is_dir()}
    result = CliRunner().invoke(cli_app, ["view", str(path), "--no-open"])
    assert result.exit_code == 0, result.output
    created = {p.name for p in session_store_mod.ROOT.glob("*") if p.is_dir()} - before
    assert len(created) == 1
    return created.pop()


def test_versions_survive_the_session_file_and_reach_the_trace(workspace):
    tmp_path, store = workspace
    sid = _new_session(tmp_path, store)
    assert [v["event"] for v in store.load(sid).versions] == ["aprobada"]

    client = TestClient(web_app.app)
    link_id = client.get(f"/api/sessions/{sid}/view-model?include_svg=false").json()["table"][0][
        "link_id"
    ]
    # Sin marca elegida no hay traza ni historial
    assert client.get(f"/api/sessions/{sid}/view-model?include_svg=false").json()["trace"] is None

    # Pasar a borrador registra una versión nueva sin tocar las marcas
    assert client.post(f"/api/sessions/{sid}/draft-revision").status_code == 200
    assert [v["event"] for v in store.load(sid).versions] == [
        "aprobada",
        "borrador_desde_aprobada",
    ]
    model = client.get(
        f"/api/sessions/{sid}/view-model?include_svg=false&mark={link_id}"
    ).json()
    history = model["trace"]["history"]
    assert [e["change"] for e in history["entries"]] == ["added", "unchanged"]
    assert history["changed"] is False
    assert history["entries"][1]["status"] == "draft"

    # Una edición posterior de la cartilla de la sesión aparece como cambio
    session = store.load(sid)
    session.schedule.marks[0].quantity += 1
    assert record_version(session, session.schedule, "importada") is True
    store.save(session)
    model = client.get(
        f"/api/sessions/{sid}/view-model?include_svg=false&mark={link_id}"
    ).json()
    last = model["trace"]["history"]["entries"][-1]
    assert last["change"] == "changed"
    assert any(d[0] == "quantity" for d in last["diffs"])


def test_session_without_versions_shows_the_honest_note(workspace):
    tmp_path, store = workspace
    sid = _new_session(tmp_path, store)
    session = store.load(sid)
    session.versions = []  # sesión anterior al registro
    store.save(session)
    client = TestClient(web_app.app)
    link_id = client.get(f"/api/sessions/{sid}/view-model?include_svg=false").json()["table"][0][
        "link_id"
    ]
    model = client.get(
        f"/api/sessions/{sid}/view-model?include_svg=false&mark={link_id}"
    ).json()
    assert model["trace"]["history"]["entries"] == []
    assert model["trace"]["history"]["note"] == EMPTY_NOTE


def test_web_apply_records_an_approved_version_and_a_blocked_apply_records_nothing(
    tmp_path, monkeypatch
):
    from test_web_api import _seed_approvable_session
    from despiece.validation.approval_seal import APPROVAL_SECRET_ENV

    monkeypatch.setattr(session_store_mod, "ROOT", tmp_path / "web_sessions")
    store = SessionStore()
    monkeypatch.setattr(web_app, "store", store)
    sid = _seed_approvable_session(store, project_name="Web Versions")
    client = TestClient(web_app.app)

    with monkeypatch.context() as m:
        m.delenv(APPROVAL_SECRET_ENV, raising=False)
        blocked = client.post(
            f"/api/sessions/{sid}/apply",
            data={"reviewed_by": "Ing. Pérez", "acknowledge_warnings": "true"},
        )
    assert blocked.status_code == 400
    assert store.load(sid).versions == []

    applied = client.post(
        f"/api/sessions/{sid}/apply",
        data={"reviewed_by": "Ing. Pérez", "acknowledge_warnings": "true"},
    )
    assert applied.status_code == 200, applied.text
    versions = store.load(sid).versions
    assert [v["event"] for v in versions] == ["aprobada"]
    assert versions[0]["status"] == "approved"
    assert versions[0]["content_hash"]


def _with_row_id(schedule, row_id="ROW-001", mark=None):
    first = schedule.marks[0]
    first.link_id = row_id
    if mark is not None:
        first.mark = mark
    return schedule


def test_renamed_commercial_mark_on_the_same_row_is_a_change():
    schedule = _with_row_id(_approved("Hist"))
    original = schedule.marks[0].mark
    session = _Session()
    record_version(session, schedule, "importada")
    _with_row_id(schedule, mark="A-RENAMED")
    assert record_version(session, schedule, "aprobada") is True  # el nombre ya distingue la foto

    history = mark_history(session.versions, "ROW-001")
    assert [e["change"] for e in history["entries"]] == ["added", "changed"]
    assert history["entries"][1]["diffs"] == [["mark", original, "A-RENAMED"]]
    assert history["changed"] is True


def test_mark_added_in_a_later_version_counts_as_a_change():
    schedule = _approved("Hist")
    key = _key(schedule)
    mark = schedule.marks[0]
    session = _Session()
    schedule.marks = []
    record_version(session, schedule, "importada")  # v1: la marca no existe
    schedule.marks = [mark]
    record_version(session, schedule, "aprobada")  # v2: recién incorporada

    history = mark_history(session.versions, key)
    assert [e["change"] for e in history["entries"]] == ["added"]
    assert history["entries"][0]["version"] == 2
    assert history["changed"] is True


def test_mark_present_in_the_first_version_is_not_a_change_but_reappearing_is():
    schedule = _approved("Hist")
    key = _key(schedule)
    mark = schedule.marks[0]
    session = _Session()
    record_version(session, schedule, "importada")
    assert mark_history(session.versions, key)["changed"] is False  # punto de partida

    schedule.marks = []
    record_version(session, schedule, "aprobada")
    schedule.marks = [mark]
    record_version(session, schedule, "borrador_desde_aprobada")
    history = mark_history(session.versions, key)
    assert [e["change"] for e in history["entries"]] == ["added", "removed", "added"]
    assert history["changed"] is True
