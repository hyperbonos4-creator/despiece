"""La casa sintética es una prueba de aceptación, no una entrada del intérprete."""

from __future__ import annotations

import json
from pathlib import Path

import ezdxf
from fastapi.testclient import TestClient

from despiece.bbs.convert import load_bbs_rows
from despiece.cad.importer import import_drawing
from despiece.geometry.figures_factory import straight
from despiece.intelligence.pipeline import interpret_file
from despiece.models.bar import BarInstance
from despiece.models.proposal import Confidence, ElementProposal, InterpretationResult
from despiece.web.app import app

ROOT = Path(__file__).resolve().parents[1] / "examples" / "real" / "CASA_DESPIECE_TEST_001"
DETAIL = ROOT / "02_ESTRUCTURA" / "detalles_refuerzo_sinteticos_mm.dxf"
client = TestClient(app)


def _marks(proposal) -> dict[str, dict]:
    return {item["mark"]: item for item in proposal.metadata["recognized"] if item["mark"]}


def test_detail_keeps_concrete_out_of_the_bars():
    _drawing, result = interpret_file(DETAIL, project_name="detalle")
    codes = [bar.diameter_code for proposal in result.proposals for bar in proposal.bars]
    assert "250mm" not in codes
    assert "300mm" not in codes
    assert all(proposal.bars == [] for proposal in result.proposals)

    by_id = {proposal.element_id: proposal for proposal in result.proposals}
    assert set(by_id) == {"C-1", "V-1", "Z-1"}

    column = by_id["C-1"]
    assert column.metadata["width_m"] == 0.25
    assert column.metadata["height_m"] is None
    assert column.metadata["needs_review"] is True
    assert column.metadata["source_handles"]
    assert _marks(column)["M001"]["quantity"] == 4
    assert _marks(column)["M001"]["diameter_code"] == "12mm"
    assert _marks(column)["M002"]["role"] == "estribo"
    assert _marks(column)["M002"]["spacing_m"] == 0.15
    assert _marks(column)["M002"]["quantity"] is None

    beam = by_id["V-1"]
    assert beam.metadata["width_m"] == 0.25
    assert beam.metadata["height_m"] == 0.35
    assert beam.metadata["length_m"] is None
    assert beam.metadata["needs_review"] is True
    assert _marks(beam)["M003"]["quantity"] == 4
    assert _marks(beam)["M004"]["diameter_code"] == "8mm"

    footing = by_id["Z-1"]
    assert footing.metadata["a_m"] == 1.2
    assert footing.metadata["b_m"] == 1.2
    assert footing.metadata["thickness_m"] == 0.3
    assert _marks(footing)["M005"]["quantity"] == 9
    assert _marks(footing)["M005"]["per_direction"] is True


def test_architecture_does_not_invent_elements():
    _drawing, result = interpret_file(ROOT / "01_ARQUITECTURA" / "planta_arquitectonica_m.dxf")
    assert result.proposals == []


def test_structural_labels_stay_without_invented_section():
    _drawing, result = interpret_file(ROOT / "02_ESTRUCTURA" / "planta_estructural_mm.dxf")
    assert len(result.proposals) == 86
    assert all(not proposal.bars for proposal in result.proposals)
    beam = next(proposal for proposal in result.proposals if proposal.element_id == "V-01")
    assert beam.metadata["width_m"] is None
    assert beam.metadata["suggested_width_m"] == 0.30
    assert beam.metadata["needs_review"] is True
    assert beam.metadata["source_handles"]


def test_text_and_line_keep_dxf_handle():
    drawing = import_drawing(DETAIL)
    text = next(item for item in drawing.texts if "COLUMNA" in (item.text or ""))
    line = next(item for item in drawing.entities if item.kind == "line")
    assert text.attributes["handle"]
    assert line.attributes["handle"]


def test_gold_is_compared_after_interpretation():
    _drawing, result = interpret_file(DETAIL, project_name="detalle")
    recognized = {
        (proposal.element_id, item["mark"])
        for proposal in result.proposals
        for item in proposal.metadata["recognized"]
    }
    gold = json.loads(
        (ROOT / "05_VALIDACION" / "gold_truth_element_bars.json").read_text(encoding="utf-8")
    )
    assert len(gold) == 151
    assert len(recognized) == 5
    gold_marks = {row["mark"] for row in gold}
    assert {mark for _element, mark in recognized} <= gold_marks
    assert not any(item["quantity"] == 23 for proposal in result.proposals for item in proposal.metadata["recognized"])  # noqa: E501  # el enunciado no cabe en 100 sin cortar una palabra


def test_master_schedule_reads_cartilla_sheet_and_csv():
    from despiece.bbs.convert import schedule_from_rows
    from despiece.validation.geometry_review import REVIEW_TOKEN

    excel = load_bbs_rows(ROOT / "03_DESPIECE" / "cartilla_maestra.xlsx")
    csv_rows = load_bbs_rows(ROOT / "03_DESPIECE" / "cartilla_maestra.csv")
    assert [row.mark for row in excel] == [row.mark for row in csv_rows]
    assert len(excel) == 7
    schedule = schedule_from_rows(excel, project_name="CASA", project_code="CASA")
    assert schedule.origin_type == "IMPORTED_BBS"
    assert {mark.mark for mark in schedule.marks} >= {"M001", "M002", "M004"}
    flagged = [mark.mark for mark in schedule.marks if REVIEW_TOKEN in (mark.notes or "")]
    assert flagged == ["M002", "M004"] or set(flagged) == {"M002", "M004"}
    first = excel[0]
    assert first.mark == "M001"
    assert first.size == "12mm"
    assert first.cut_mm == 3600
    assert first.A == 3600
    assert first.total == 84
    assert first.element == "COLUMNA"


def test_unknown_diameter_returns_structured_400(tmp_path: Path, monkeypatch):
    path = tmp_path / "vacio.dxf"
    ezdxf.new("R2010").saveas(path)
    proposal = ElementProposal(
        element_id="C-1",
        element_type="columna",
        source_text="DETALLE COLUMNA C1 - 250x250 mm",
        confidence=Confidence.LOW,
        bars=[
            BarInstance(
                diameter_code="250mm",
                figure=straight(2.8),
                quantity=250,
                element_id="C-1",
                element_type="columna",
            )
        ],
    )
    result = InterpretationResult(project_name="falso", proposals=[proposal])

    def _fake(_path, project_name=""):
        return import_drawing(path), result

    monkeypatch.setattr("despiece.web.app.interpret_file", _fake)
    response = client.post(
        "/api/sessions",
        files={"file": ("vacio.dxf", path.read_bytes(), "application/dxf")},
        data={"project_name": "falso"},
    )
    assert response.status_code == 400
    detail = response.json()["detail"]
    assert detail["code"] == "INTERPRETATION_REQUIRES_CORRECTION"
    assert detail["element_id"] == "C-1"
    assert detail["diameter_code"] == "250mm"
    assert "250mm" in detail["message"]
