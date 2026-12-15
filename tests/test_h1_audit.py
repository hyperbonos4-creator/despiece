"""H1: identidad, asociación, coherencia de avisos, laboratorio, corredor ciego."""
from __future__ import annotations

import json
from pathlib import Path

import ezdxf
import pytest
from audit_paths import CASA, PROJECT, REVIEWER
from fastapi.testclient import TestClient
from typer.testing import CliRunner

from despiece.cli import app as cli_app
from despiece.intelligence.pipeline import interpret_file


def _dxf(path: Path, texts, *, insunits=4, height=20, mtext=False, leaders=(), frames=()):
    doc = ezdxf.new("R2010")
    doc.header["$INSUNITS"] = insunits
    msp = doc.modelspace()
    for i, (w, x, y) in enumerate(texts):
        if mtext and i % 2 == 1:
            msp.add_mtext(w, dxfattribs={"char_height": height, "layer": "D-TEXTO"}).set_location((x, y))  # noqa: E501  # el enunciado no cabe en 100 sin cortar una palabra
        else:
            msp.add_text(w, dxfattribs={"height": height, "layer": "D-TEXTO"}).set_placement((x, y))
    for a, b in leaders:
        msp.add_leader([a, b])
    for c in frames:
        msp.add_lwpolyline(list(c), close=True, dxfattribs={"layer": "D-CONCRETO"})
    doc.saveas(path)
    return path


def _marks(result, eid):
    out = set()
    for p in result.proposals:
        if p.element_id == eid:
            out |= {r["mark"] for r in p.metadata.get("recognized") or [] if r.get("mark")}
    return out


TWO_C1 = [
    ("DETALLE COLUMNA C1 - 250x250 mm", 0, 400), ("4 barras longitudinales M001 Ø12", 0, 200),
    ("DETALLE COLUMNA C1 - 300x300 mm", 3000, 400), ("6 barras longitudinales M009 Ø16", 3000, 200),
]


def test_H1_01_duplicate_element_id_api_independent_decisions(tmp_path, monkeypatch):
    import despiece.web.app as web
    import despiece.web.session_store as ss
    monkeypatch.setattr(ss, "ROOT", tmp_path / "ws")
    monkeypatch.setattr(web, "store", ss.SessionStore())
    c = TestClient(web.app)
    path = _dxf(tmp_path / "dup.dxf", TWO_C1)
    r = c.post("/api/sessions", files={"file": ("dup.dxf", path.read_bytes())})
    assert r.status_code == 200, r.text
    body = r.json()
    props = [p for p in body["proposals"] if p["element_id"] == "C-1"]
    assert len(props) == 2 and props[0]["proposal_id"] != props[1]["proposal_id"]
    a, b = props
    r2 = c.put(f"/api/sessions/{body['id']}/review", json={"reviewed_by": REVIEWER, "decisions": [
        {"proposal_id": a["proposal_id"], "status": "rejected"},
        {"proposal_id": b["proposal_id"], "status": "accepted", "acknowledge_assumptions": True}]})
    assert r2.status_code == 200, r2.text
    st = {p["proposal_id"]: p["status"] for p in c.get(f"/api/sessions/{body['id']}").json()["proposals"]}  # noqa: E501  # el enunciado no cabe en 100 sin cortar una palabra
    assert st[a["proposal_id"]] == "rejected" and st[b["proposal_id"]] == "accepted"
    r3 = c.put(f"/api/sessions/{body['id']}/review", json={"decisions": [{"proposal_id": "", "element_id": "C-1", "status": "accepted"}]})  # noqa: E501  # el enunciado no cabe en 100 sin cortar una palabra
    assert r3.status_code == 400


def test_H1_02_duplicate_element_id_cli(tmp_path):
    path = _dxf(tmp_path / "dup.dxf", TWO_C1)
    run = CliRunner()
    out = tmp_path / "o"
    assert run.invoke(cli_app, ["interpret", str(path), "-o", str(out)]).exit_code == 0
    interp = next(out.glob("*_interpretacion.json"))
    rev = next(out.glob("*_revision.json"))
    ids = [p["proposal_id"] for p in json.loads(interp.read_text())["proposals"]]
    assert len(set(ids)) == 2
    assert run.invoke(cli_app, ["review-decide", str(rev), ids[0], "--status", "rejected"]).exit_code == 0  # noqa: E501  # el enunciado no cabe en 100 sin cortar una palabra
    data = json.loads(rev.read_text())
    st = {d["proposal_id"]: d["status"] for d in data["decisions"]}
    assert st[ids[0]] == "rejected" and st[ids[1]] == "pending"


def test_H1_03_mtext_note_is_associated(tmp_path):
    _d, res = interpret_file(_dxf(tmp_path / "m.dxf", TWO_C1[:2], mtext=True), project_name="m")
    assert _marks(res, "C-1") == {"M001"}


def test_H1_04_proximity_only_is_candidate_not_link(tmp_path):
    _d, res = interpret_file(_dxf(tmp_path / "p.dxf", [("DETALLE COLUMNA C1 - 250x250 mm", 0, 400),
                                                         ("4 barras longitudinales M001 Ø12", 700, 150)]), project_name="p")  # noqa: E501  # el enunciado no cabe en 100 sin cortar una palabra
    assert _marks(res, "C-1") == set()
    assert res.pending_associations


def test_H1_05_leader_in_inches_file(tmp_path):
    f = 25.4
    _d, res = interpret_file(_dxf(tmp_path / "in.dxf", [("DETALLE COLUMNA C1 - 250x250 mm", 0, 400 / f),  # noqa: E501  # el enunciado no cabe en 100 sin cortar una palabra
                                                          ("DETALLE COLUMNA C2 - 300x300 mm", 2000 / f, 400 / f),  # noqa: E501  # el enunciado no cabe en 100 sin cortar una palabra
                                                          ("4 barras longitudinales M001 Ø12", 0, -2000 / f)],  # noqa: E501  # el enunciado no cabe en 100 sin cortar una palabra
                                   insunits=1, height=20 / f, leaders=(((2000 / f, 400 / f), (0, -2000 / f)),)), project_name="in")  # noqa: E501  # el enunciado no cabe en 100 sin cortar una palabra
    assert _marks(res, "C-2") == {"M001"} and _marks(res, "C-1") == set()


def test_H1_06_each_note_in_its_own_frame(tmp_path):
    frames = (((-200, -300), (500, -300), (500, 600), (-200, 600)), ((800, -300), (1500, -300), (1500, 600), (800, 600)))  # noqa: E501  # el enunciado no cabe en 100 sin cortar una palabra
    _d, res = interpret_file(_dxf(tmp_path / "f.dxf", [("DETALLE COLUMNA C1 - 250x250 mm", 0, 400), ("4 barras longitudinales M001 Ø12", 300, 0),  # noqa: E501  # el enunciado no cabe en 100 sin cortar una palabra
                                                         ("DETALLE COLUMNA C2 - 300x300 mm", 1000, 400), ("6 barras longitudinales M009 Ø16", 1300, 0)],  # noqa: E501  # el enunciado no cabe en 100 sin cortar una palabra
                                   frames=frames), project_name="f")
    assert _marks(res, "C-1") == {"M001"} and _marks(res, "C-2") == {"M009"}


def _casa_detail():
    return interpret_file(CASA / "02_ESTRUCTURA" / "detalles_refuerzo_sinteticos_mm.dxf", project_name="casa")[1]  # noqa: E501  # el enunciado no cabe en 100 sin cortar una palabra


def test_H1_07_warning_coherence_C1_says_height_not_section():
    p = next(x for x in _casa_detail().proposals if x.element_id == "C-1")
    msgs = " ".join(w.message.lower() for w in p.warnings)
    assert "altura" in msgs and "secci" not in msgs


def test_H1_08_warning_coherence_V1_no_order_assignment():
    p = next(x for x in _casa_detail().proposals if x.element_id == "V-1")
    assert not any(b.notes in {"inferior", "superior"} for b in p.bars)
    assert not any("por orden" in w.message.lower() and "no se clasifican" not in w.message.lower() for w in p.warnings)  # noqa: E501  # el enunciado no cabe en 100 sin cortar una palabra


def test_H1_09_warning_coherence_Z1_no_contradiction():
    p = next(x for x in _casa_detail().proposals if x.element_id == "Z-1")
    assert not any("no se detect" in w.message.lower() for w in p.warnings)


def test_H1_10_casa_needs_review_flag_is_true():
    for p in _casa_detail().proposals:
        assert p.needs_review is True


def test_H1_11_lab_tr01_matches_86_elements():
    cases = json.loads((CASA / "05_VALIDACION" / "casos_prueba.json").read_text())
    tr = next(c for c in cases if c["id"] == "TR-01")
    assert "86" in tr["expected"] and "106" not in tr["expected"]


@pytest.mark.parametrize("name,expected_mm", [("mm", 5800), ("cm", 5800), ("m", 5800), ("in", 5800)])  # noqa: E501  # el enunciado no cabe en 100 sin cortar una palabra
def test_H1_12_unit_variants_draw_5800mm(name, expected_mm):
    from despiece.cad.importer import import_drawing
    from despiece.cad.units import normalized_geometry
    d = import_drawing(CASA / "06_VARIANTES_UNIDADES" / f"test_units_{name}.dxf")
    lines = [g["length_mm"] for g in normalized_geometry(d) if g["kind"] == "line"]
    assert any(abs(L - expected_mm) <= 1 for L in lines), lines


def test_H1_13_unitless_variant_not_converted():
    from despiece.cad.importer import import_drawing
    from despiece.cad.units import normalized_geometry
    d = import_drawing(CASA / "06_VARIANTES_UNIDADES" / "test_units_sin_unidades.dxf")
    assert normalized_geometry(d) is None and d.unit_scale.reliable is False


def test_H1_14_blind_runner_exists():
    hits = [p for p in PROJECT.rglob("*") if p.is_file() and ".venv" not in p.parts and any(k in p.name.lower() for k in ("blind", "ciego", "runner", "corredor"))]  # noqa: E501  # el enunciado no cabe en 100 sin cortar una palabra
    assert hits


def test_H1_15_h1_report_exists():
    assert list(PROJECT.rglob("RESULTADO_INTEGRIDAD_INTERPRETACION.md"))


def test_H1_17_session_id_rejects_path_traversal(tmp_path, monkeypatch):
    import despiece.web.app as web
    import despiece.web.session_store as ss

    monkeypatch.setattr(ss, "ROOT", tmp_path / "ws")
    monkeypatch.setattr(web, "store", ss.SessionStore())
    evil = tmp_path / "evil"
    evil.mkdir()
    (evil / "session.json").write_text("{}", encoding="utf-8")
    client = TestClient(web.app)
    assert client.get("/corte?session=../evil").status_code == 404
    assert client.get("/api/sessions/..%2Fevil").status_code == 404


def test_H1_18_bbs_import_route_exists():
    from despiece.web.app import app as web_app

    paths = {getattr(route, "path", "") for route in web_app.routes}
    assert "/api/sessions/import-bbs" in paths


def test_H1_16_association_suite_has_at_least_12_cases():
    import re
    n = sum(len(re.findall(r"^def test_", (PROJECT / "tests" / f).read_text(), re.M))
            for f in ("test_spatial_association.py", "test_detail_association.py", "test_geometry_association.py"))  # noqa: E501  # el enunciado no cabe en 100 sin cortar una palabra
    assert n >= 12
