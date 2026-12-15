"""Varios detalles próximos: una nota no puede pasar al elemento de al lado.

La nota se une por líder, bloque, identificador o por caer en la columna del
título medida en milímetros. Una nota lejana, o entre dos títulos, no se asigna.
"""

from __future__ import annotations

from pathlib import Path

import ezdxf
from fastapi.testclient import TestClient

from despiece.intelligence.pipeline import interpret_file, schedule_from_interpretation
from despiece.models.review import session_from_interpretation
from despiece.web.app import app

client = TestClient(app)
ROOT = Path(__file__).resolve().parents[1] / "examples" / "real" / "CASA_DESPIECE_TEST_001"
DETAIL = ROOT / "02_ESTRUCTURA" / "detalles_refuerzo_sinteticos_mm.dxf"


def _interpret(tmp_path: Path, texts: list[tuple[str, float, float, float]]):
    path = tmp_path / "detalles.dxf"
    doc = ezdxf.new("R2010")
    doc.header["$INSUNITS"] = 4
    msp = doc.modelspace()
    for wording, x, y, rotation in texts:
        msp.add_text(
            wording,
            dxfattribs={"height": 20, "rotation": rotation, "layer": "0"},
        ).set_placement((x, y))
    doc.saveas(path)
    return interpret_file(path, project_name="asociacion")


def _by_source(result):
    return {proposal.source_text: proposal for proposal in result.proposals}


def _marks(proposal) -> set[str]:
    return {item["mark"] for item in proposal.metadata.get("recognized") or [] if item.get("mark")}


def test_two_columns_keep_their_own_notes(tmp_path: Path):
    _drawing, result = _interpret(
        tmp_path,
        [
            ("DETALLE COLUMNA C1 - 250x250 mm", 0, 400, 0),
            ("4 barras longitudinales M001 Ø12", 0, -100, 0),
            ("DETALLE COLUMNA C2 - 300x300 mm", 2000, 400, 0),
            ("6 barras longitudinales M009 Ø16", 2000, -100, 0),
        ],
    )
    by_id = {proposal.element_id: proposal for proposal in result.proposals}
    assert _marks(by_id["C-1"]) == {"M001"}
    assert _marks(by_id["C-2"]) == {"M009"}
    assert by_id["C-1"].bars == []
    assert by_id["C-2"].bars == []


def test_nearby_beams_do_not_exchange_notes(tmp_path: Path):
    _drawing, result = _interpret(
        tmp_path,
        [
            ("DETALLE VIGA V1 - 250x350 mm", 0, 400, 0),
            ("4 barras longitudinales M003 Ø12", 0, -80, 0),
            ("DETALLE VIGA V2 - 300x400 mm", 80, 400, 0),
            ("4 barras longitudinales M011 Ø12", 80, -80, 0),
        ],
    )
    by_id = {proposal.element_id: proposal for proposal in result.proposals}
    assert _marks(by_id["V-1"]) == {"M003"}
    assert _marks(by_id["V-2"]) == {"M011"}


def test_note_between_two_close_titles_stays_unassigned(tmp_path: Path):
    _drawing, result = _interpret(
        tmp_path,
        [
            ("DETALLE COLUMNA C1 - 250x250 mm", 0, 400, 0),
            ("DETALLE COLUMNA C2 - 300x300 mm", 0.4, 200, 0),
            ("4 barras longitudinales M001 Ø12", 0.2, 0, 0),
        ],
    )
    assert all(_marks(proposal) == set() for proposal in result.proposals)
    assert any("M001" in text for text in result.unmatched_texts)


def test_rotated_note_follows_its_insertion_column(tmp_path: Path):
    _drawing, result = _interpret(
        tmp_path,
        [
            ("DETALLE COLUMNA C1 - 250x250 mm", 0, 400, 0),
            ("4 barras longitudinales M001 Ø12", 0, -100, 90),
            ("DETALLE COLUMNA C2 - 300x300 mm", 1500, 400, 0),
            ("6 barras longitudinales M009 Ø16", 1500, -100, 270),
        ],
    )
    by_id = {proposal.element_id: proposal for proposal in result.proposals}
    assert _marks(by_id["C-1"]) == {"M001"}
    assert _marks(by_id["C-2"]) == {"M009"}


def test_vertical_gap_does_not_attach_the_far_note(tmp_path: Path):
    _drawing, result = _interpret(
        tmp_path,
        [
            ("DETALLE COLUMNA C1 - 250x250 mm", 0, 5000, 0),
            ("4 barras longitudinales M001 Ø12", 0, -8000, 0),
            ("DETALLE COLUMNA C2 - 300x300 mm", 3000, 0, 0),
            ("6 barras longitudinales M009 Ø16", 3000, -200, 0),
        ],
    )
    by_id = {proposal.element_id: proposal for proposal in result.proposals}
    assert _marks(by_id["C-1"]) == set()
    assert "M001" in " ".join(result.unmatched_texts)
    assert _marks(by_id["C-2"]) == {"M009"}


def test_stacked_titles_on_the_same_x_reject_the_note(tmp_path: Path):
    _drawing, result = _interpret(
        tmp_path,
        [
            ("DETALLE COLUMNA C1 - 250x250 mm", 0, 300, 0),
            ("DETALLE VIGA V1 - 250x350 mm", 0, 0, 0),
            ("4 barras longitudinales M001 Ø12", 0, -100, 0),
        ],
    )
    assert all(_marks(proposal) == set() for proposal in result.proposals)
    assert any("M001" in text for text in result.unmatched_texts)


def test_entity_order_does_not_reassign_the_note(tmp_path: Path):
    _drawing, result = _interpret(
        tmp_path,
        [
            ("4 barras longitudinales M003 Ø12", 1000, 200, 0),
            ("Estribo M004 Ø8 @150 mm", 1000, 80, 0),
            ("DETALLE VIGA V1 - 250x350 mm", 1000, 400, 0),
        ],
    )
    proposal = result.proposals[0]
    assert proposal.element_id == "V-1"
    assert _marks(proposal) == {"M003", "M004"}


def test_note_without_a_title_creates_no_element(tmp_path: Path):
    _drawing, result = _interpret(
        tmp_path,
        [("4 barras longitudinales M001 Ø12", 4000, 0, 0)],
    )
    assert result.proposals == []
    assert any("M001" in text for text in result.unmatched_texts)


def test_repeated_identifier_does_not_cross_columns(tmp_path: Path):
    _drawing, result = _interpret(
        tmp_path,
        [
            ("DETALLE COLUMNA C1 - 250x250 mm", 0, 400, 0),
            ("4 barras longitudinales M001 Ø12", 0, -100, 0),
            ("DETALLE COLUMNA C1 - 250x250 mm", 2500, 400, 0),
            ("8 barras longitudinales M008 Ø10", 2500, -100, 0),
        ],
    )
    assert [proposal.element_id for proposal in result.proposals] == ["C-1", "C-1"]
    assert _marks(result.proposals[0]) == {"M001"}
    assert _marks(result.proposals[1]) == {"M008"}


def test_incomplete_house_detail_is_not_an_approvable_schedule():
    _drawing, result = interpret_file(DETAIL, project_name="detalle")
    assert result.review_count == len(result.proposals) == 3
    for proposal in result.proposals:
        assert proposal.needs_review is True
        assert proposal.metadata["needs_review"] is True
        assert proposal.confidence.value == "low"
        assert proposal.bars == []
        assert proposal.metadata.get("length_m") in (None, proposal.metadata.get("height_m"))
    schedule = schedule_from_interpretation(result)
    assert schedule.total_bars == 0
    assert schedule.status == "draft"
    assert schedule.approval_seal == ""
    session = session_from_interpretation(result)
    assert all(decision.status.value == "pending" for decision in session.decisions)

    response = client.post(
        "/api/sessions",
        files={"file": ("detalles.dxf", DETAIL.read_bytes(), "application/dxf")},
        data={"project_name": "CASA detalles segunda"},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["totals"]["bars"] == 0
    assert all(row["needs_review"] is True and row["bar_count"] == 0 for row in body["proposals"])
    accepted = client.post(f"/api/sessions/{body['id']}/accept-all")
    assert accepted.status_code == 200
    skipped = set(accepted.json()["accept_all_skipped"])
    assert skipped == {row["proposal_id"] for row in body["proposals"]}
    assert len(skipped) == 3
    assert all(row["status"] == "pending" for row in accepted.json()["proposals"])
