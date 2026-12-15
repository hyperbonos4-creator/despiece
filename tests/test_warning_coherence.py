"""Las advertencias dicen lo que falta, no lo contrario de lo reconocido."""

from pathlib import Path

from despiece.intelligence.pipeline import interpret_file

DETAIL = (
    Path(__file__).resolve().parents[1]
    / "examples"
    / "real"
    / "CASA_DESPIECE_TEST_001"
    / "02_ESTRUCTURA"
    / "detalles_refuerzo_sinteticos_mm.dxf"
)


def _by_id(result):
    return {proposal.element_id: proposal for proposal in result.proposals}


def test_house_warnings_match_the_recognized_data():
    _drawing, result = interpret_file(DETAIL, project_name="detalle")
    proposals = _by_id(result)
    column = proposals["C-1"]
    beam = proposals["V-1"]
    footing = proposals["Z-1"]

    column_text = " ".join(item.message for item in column.warnings)
    assert "falta la altura" in column_text
    assert "falta la altura o la sección" not in column_text
    assert column.metadata["width_m"] == 0.25
    height_warning = next(
        item for item in column.warnings if item.condition == "stirrup_without_height_m"
    )
    assert "M002" in height_warning.evidence
    assert height_warning.field == "height_m"
    assert height_warning.resolution == "open"

    beam_text = " ".join(item.message for item in beam.warnings)
    assert "se asignan por orden" not in beam_text
    assert "No se clasifican por el orden del texto" in beam_text
    position = next(
        item for item in beam.warnings if item.condition == "longitudinal_without_position"
    )
    assert "M003" in position.evidence
    assert position.field == "bars"
    recognized = {item["mark"]: item["role"] for item in beam.metadata["recognized"]}
    assert recognized["M003"] == "longitudinal"

    footing_text = " ".join(item.message for item in footing.warnings)
    assert "No se detectó refuerzo" not in footing_text
    assert "M005" in footing_text
    grid = next(item for item in footing.warnings if item.condition == "grid_without_cut_length")
    assert grid.field == "cut_length_m"
    assert grid.code.value == "missing_length"
