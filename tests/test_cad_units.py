"""La misma geometría CAD, en cuatro unidades y sin unidad declarada.

Milímetros, centímetros, metros y pulgadas deben normalizar a la misma
geometría en milímetros, dentro de 1 mm. Un archivo sin unidades no se
convierte: la propuesta queda en revisión y no hereda una longitud.
"""

from __future__ import annotations

from pathlib import Path

import ezdxf

from despiece.cad.importer import import_drawing
from despiece.cad.units import (
    ASSOCIATION_RADIUS_MM,
    LENGTH_TOLERANCE_MM,
    normalized_geometry,
)
from despiece.intelligence.pipeline import interpret_drawing, schedule_from_interpretation
from despiece.models.drawing import DrawingEntity, DrawingSnapshot, UnitScale
from despiece.models.proposal import WarningCode
from despiece.models.schedule import Schedule

# Luz de 5.80 m y radio de 150 mm. El texto queda a 4.00 m de la línea:
# dentro del radio de 5.00 m, y fuera de un radio que siguiera en unidades
# de dibujo (4 m son 4000 mm, 400 cm o ~157 in).
LENGTH_MM = 5800.0
OFFSET_MM = 4000.0
RADIUS_MM = 150.0
SPAN_M = LENGTH_MM / 1000.0

BEAM = "V-101 30x40 4#5 inf / 2#4 sup Estribos #3 @20"

CASES = {
    "mm": (4, 1.0, "mm"),
    "cm": (5, 10.0, "cm"),
    "m": (6, 1000.0, "m"),
    "inches": (1, 25.4, "inches"),
}


def test_defined_tolerance_is_one_millimeter():
    assert LENGTH_TOLERANCE_MM == 1.0
    assert ASSOCIATION_RADIUS_MM == 5000.0


def _write(
    path: Path,
    insunits: int,
    factor: float | None,
    *,
    length_mm: float = LENGTH_MM,
    offset_mm: float = OFFSET_MM,
    radius_mm: float = RADIUS_MM,
    text: str = BEAM,
    extra_lines: list[tuple[tuple[float, float], tuple[float, float]]] | None = None,
    with_circle: bool = True,
) -> None:
    doc = ezdxf.new("R2010")
    doc.header["$INSUNITS"] = insunits
    doc.layers.add("VIGAS")
    doc.layers.add("TEXTOS")
    msp = doc.modelspace()
    if factor:
        length = length_mm / factor
        offset = offset_mm / factor
        radius = radius_mm / factor
    else:
        # Mismos números que el archivo en metros, sin declarar la unidad.
        length = length_mm / 1000.0
        offset = offset_mm / 1000.0
        radius = radius_mm / 1000.0
    msp.add_line((0, 0), (length, 0), dxfattribs={"layer": "VIGAS"})
    if with_circle:
        msp.add_circle((length / 2, 0), radius, dxfattribs={"layer": "VIGAS"})
    msp.add_text(
        text,
        dxfattribs={"layer": "TEXTOS", "height": max(offset, length) * 0.02 or 0.1},
    ).set_placement((length / 2, offset))
    for start, end in extra_lines or []:
        msp.add_line(start, end, dxfattribs={"layer": "VIGAS"})
    doc.saveas(path)


def _load(tmp: Path, name: str, insunits: int, factor: float | None, **kwargs):
    path = tmp / name
    _write(path, insunits, factor, **kwargs)
    return import_drawing(path)


def _beam(drawing):
    result = interpret_drawing(drawing, project_name="unidades")
    beams = [item for item in result.proposals if item.element_id == "V-101"]
    assert len(beams) == 1, result.notes
    return result, beams[0]


def _near(value: float, target: float, tol: float = LENGTH_TOLERANCE_MM) -> bool:
    return abs(value - target) <= tol


def test_four_declared_units_share_one_normalized_geometry(tmp_path: Path):
    drawings = {
        name: _load(tmp_path, f"{name}.dxf", insunits, factor)
        for name, (insunits, factor, _unit) in CASES.items()
    }
    geometries = {}
    spans = {}
    for name, (insunits, factor, unit) in CASES.items():
        drawing = drawings[name]
        assert drawing.units_hint == unit
        assert drawing.unit_scale is not None
        assert drawing.unit_scale.original_unit == unit
        assert drawing.unit_scale.factor_to_mm == factor
        assert drawing.unit_scale.source == "$INSUNITS"
        assert drawing.unit_scale.reliable is True
        assert drawing.unit_scale.insunits == insunits

        geo = normalized_geometry(drawing)
        assert geo is not None
        lines = [item for item in geo if item["kind"] == "line"]
        assert len(lines) == 1
        start, end = lines[0]["points"]
        assert _near(start[0], 0.0) and _near(start[1], 0.0)
        assert _near(end[0], LENGTH_MM) and _near(end[1], 0.0)
        assert _near(lines[0]["length_mm"], LENGTH_MM)

        circles = [ent for ent in drawing.entities if ent.kind == "circle"]
        assert len(circles) == 1
        assert _near(float(circles[0].attributes["radius_mm"]), RADIUS_MM)
        # La magnitud original del archivo no se reescribe.
        assert not _near(float(circles[0].attributes["radius"]), RADIUS_MM) or unit == "mm"

        result, proposal = _beam(drawing)
        assert proposal.metadata["length_link"] == "candidate"
        assert proposal.metadata["length_source"] == "candidate"
        assert proposal.metadata["length_m"] is None
        assert proposal.metadata["unit_original"] == unit
        assert proposal.metadata["unit_factor_to_mm"] == factor
        assert proposal.metadata["unit_source"] == "$INSUNITS"
        assert proposal.metadata["unit_reliable"] is True
        assert _near(float(proposal.metadata["candidate_length_m"]) * 1000.0, LENGTH_MM)
        assert not any(bar.notes in {"inferior", "superior"} for bar in proposal.bars)
        assert f"factor a mm: {factor:g}" in result.notes
        geometries[name] = lines[0]
        spans[name] = float(proposal.metadata["candidate_length_m"])

    reference = geometries["mm"]
    for name, item in geometries.items():
        for left, right in zip(item["points"], reference["points"], strict=False):
            assert _near(left[0], right[0]) and _near(left[1], right[1]), name
        assert _near(item["length_mm"], reference["length_mm"]), name
        assert _near(spans[name] * 1000.0, spans["mm"] * 1000.0), name


def test_unitless_file_needs_review_and_does_not_convert(tmp_path: Path):
    drawing = _load(tmp_path, "unitless.dxf", 0, None)
    assert drawing.units_hint == "unitless"
    assert drawing.unit_scale is not None
    assert drawing.unit_scale.reliable is False
    assert drawing.unit_scale.factor_to_mm is None
    assert drawing.unit_scale.original_unit == "unitless"
    assert drawing.unit_scale.source == "$INSUNITS"
    assert normalized_geometry(drawing) is None

    line = next(ent for ent in drawing.entities if ent.kind == "line")
    circle = next(ent for ent in drawing.entities if ent.kind == "circle")
    assert "length_mm" not in line.attributes
    assert "radius_mm" not in circle.attributes
    # El número sigue en unidades del archivo. No se reescribe a milímetros.
    assert abs(float(line.attributes["length"]) - SPAN_M) < 1e-9

    result, proposal = _beam(drawing)
    assert proposal.needs_review is True
    assert proposal.metadata["needs_review"] is True
    assert proposal.metadata["unit_reliable"] is False
    assert proposal.metadata["unit_factor_to_mm"] is None
    assert proposal.metadata["unit_original"] == "unitless"
    assert proposal.metadata["length_m"] is None
    assert any(w.code == WarningCode.UNRELIABLE_UNITS for w in proposal.warnings)
    assert not any(bar.notes in {"inferior", "superior"} for bar in proposal.bars)
    assert "sin factor" in result.notes

    schedule = schedule_from_interpretation(result)
    assert schedule.status == "draft"
    assert schedule.approval_seal == ""
    assert schedule.marks == []


def test_unitless_millimeter_numbers_are_not_assumed_millimeters(tmp_path: Path):
    """Una línea de 5800 sin $INSUNITS no es una luz de 5.80 m."""
    doc = ezdxf.new("R2010")
    doc.header["$INSUNITS"] = 0
    doc.layers.add("VIGAS")
    msp = doc.modelspace()
    msp.add_line((0, 0), (LENGTH_MM, 0), dxfattribs={"layer": "VIGAS"})
    msp.add_text(BEAM, dxfattribs={"layer": "TEXTOS", "height": 50}).set_placement(
        (LENGTH_MM / 2, OFFSET_MM)
    )
    path = tmp_path / "unitless_mm_numbers.dxf"
    doc.saveas(path)
    drawing = import_drawing(path)
    assert normalized_geometry(drawing) is None
    _, proposal = _beam(drawing)
    assert proposal.needs_review is True
    assert proposal.metadata["length_m"] is None
    assert not any(bar.notes in {"inferior", "superior"} for bar in proposal.bars)


def test_explicit_text_unit_on_unitless_file_stays_in_review(tmp_path: Path):
    text = "V-101 30x40 L=5.80m 4#5 inf / 2#4 sup Estribos #3 @20"
    drawing = _load(tmp_path, "unitless_text.dxf", 0, None, text=text)
    assert normalized_geometry(drawing) is None
    _, proposal = _beam(drawing)
    assert proposal.metadata["length_source"] == "text"
    assert proposal.needs_review is True
    assert proposal.metadata["unit_reliable"] is False
    assert _near(float(proposal.metadata["length_m"]) * 1000.0, LENGTH_MM)
    line = next(ent for ent in drawing.entities if ent.kind == "line")
    assert "length_mm" not in line.attributes


def test_bare_length_token_on_unitless_file_is_not_meters(tmp_path: Path):
    text = "V-101 30x40 L=5.80 4#5 inf / 2#4 sup Estribos #3 @20"
    drawing = _load(tmp_path, "unitless_bare.dxf", 0, None, text=text)
    _, proposal = _beam(drawing)
    assert proposal.metadata["length_source"] == "unreliable"
    assert proposal.metadata["length_m"] is None
    assert proposal.needs_review is True
    assert not any(bar.notes in {"inferior", "superior"} for bar in proposal.bars)


def test_ambiguous_geometry_has_no_approvable_length(tmp_path: Path):
    # Segunda línea de 7.20 m, a 1 m de la primera. El texto está a 4 m,
    # así que ambas caen dentro del radio y no coinciden.
    drawing = _load(
        tmp_path,
        "ambiguous.dxf",
        6,
        1000.0,
        with_circle=False,
        extra_lines=[((0.0, 1.0), (7.2, 1.0))],
    )
    _, proposal = _beam(drawing)
    assert proposal.metadata["length_source"] == "ambiguous"
    assert proposal.metadata["length_m"] is None
    assert proposal.needs_review is True
    assert any(w.code == WarningCode.AMBIGUOUS_GEOMETRY for w in proposal.warnings)
    for bar in proposal.bars:
        assert bar.notes not in {"inferior", "superior"}
        for length in bar.figure.legs.values():
            assert not _near(length * 1000.0, LENGTH_MM)
            assert not _near(length * 1000.0, 7200.0)

    result, _proposal = _beam(drawing)
    schedule = schedule_from_interpretation(result)
    assert schedule.status == "draft"
    assert schedule.approval_seal == ""


def test_number_inside_the_old_meter_band_follows_the_file_unit(tmp_path: Path):
    # 8.5 cm y 8 in caben en la banda 2–15 si alguien los leyera como metros.
    cm = _load(tmp_path, "short_cm.dxf", 5, 10.0, length_mm=85.0, offset_mm=200.0)
    inches = _load(
        tmp_path, "short_in.dxf", 1, 25.4, length_mm=203.2, offset_mm=1000.0
    )
    for drawing, stolen in ((cm, 8.5), (inches, 8.0)):
        _, proposal = _beam(drawing)
        assert proposal.metadata["length_m"] is None
        assert proposal.metadata["length_source"] == "missing"
        for bar in proposal.bars:
            for length in bar.figure.legs.values():
                assert abs(length - stolen) > 0.05


def test_association_radius_is_five_meters_in_every_unit(tmp_path: Path):
    inside = _load(tmp_path, "near_mm.dxf", 4, 1.0, offset_mm=4000.0, with_circle=False)
    outside = _load(tmp_path, "far_mm.dxf", 4, 1.0, offset_mm=6000.0, with_circle=False)
    _, near = _beam(inside)
    _, far = _beam(outside)
    assert near.metadata["length_link"] == "candidate"
    assert near.metadata["length_m"] is None
    assert _near(float(near.metadata["candidate_length_m"]) * 1000.0, LENGTH_MM)
    assert far.metadata["length_source"] == "missing"
    assert far.metadata["candidate_count"] == 0
    assert far.metadata["length_m"] is None


def test_legacy_snapshot_with_units_hint_keeps_its_meters():
    text = DrawingEntity(
        id="TEXT-1",
        kind="text",
        layer="TEXTOS",
        points=[(2.9, 1.0, 0.0)],
        text=BEAM,
    )
    drawing = DrawingSnapshot(
        source_path="legacy.dxf",
        source_format="dxf",
        units_hint="m",
        unit_scale=None,
        entities=[
            DrawingEntity(
                id="LINE-0",
                kind="line",
                layer="VIGAS",
                points=[(0.0, 0.0, 0.0), (SPAN_M, 0.0, 0.0)],
                attributes={"length": SPAN_M},
            ),
            text,
        ],
        texts=[text],
    )
    geo = normalized_geometry(drawing)
    assert geo is not None
    assert _near(geo[0]["length_mm"], LENGTH_MM)
    _, proposal = _beam(drawing)
    assert proposal.metadata["unit_source"] == "units_hint"
    assert proposal.metadata["unit_factor_to_mm"] == 1000.0
    assert proposal.metadata["length_link"] == "candidate"
    assert proposal.metadata["length_m"] is None
    assert _near(float(proposal.metadata["candidate_length_m"]) * 1000.0, LENGTH_MM)


def test_contradictory_hint_blocks_conversion():
    text = DrawingEntity(
        id="TEXT-1",
        kind="text",
        layer="TEXTOS",
        points=[(2.9, 1.0, 0.0)],
        text=BEAM,
    )
    drawing = DrawingSnapshot(
        source_path="contradiction.dxf",
        source_format="dxf",
        units_hint="mm",
        unit_scale=UnitScale(
            original_unit="m",
            factor_to_mm=1000.0,
            source="$INSUNITS",
            reliable=True,
            insunits=6,
        ),
        entities=[
            DrawingEntity(
                id="LINE-0",
                kind="line",
                layer="VIGAS",
                points=[(0.0, 0.0, 0.0), (SPAN_M, 0.0, 0.0)],
                attributes={"length": SPAN_M},
            ),
            text,
        ],
        texts=[text],
    )
    assert normalized_geometry(drawing) is None
    _, proposal = _beam(drawing)
    assert proposal.metadata["unit_reliable"] is False
    assert proposal.metadata["unit_factor_to_mm"] is None
    assert proposal.metadata["length_m"] is None
    assert proposal.needs_review is True
    assert any(w.code == WarningCode.UNRELIABLE_UNITS for w in proposal.warnings)


def test_interpretation_does_not_change_an_approved_schedule(tmp_path: Path):
    schedule = Schedule(
        project_name="cartilla-existente",
        status="approved",
        approval_seal="sello-previo",
        reviewed_by="ingeniero",
    )
    before = schedule.model_dump(mode="json")
    drawing = _load(tmp_path, "m.dxf", 6, 1000.0)
    interpret_drawing(drawing)
    assert schedule.status == "approved"
    assert schedule.approval_seal == "sello-previo"
    assert schedule.model_dump(mode="json") == before
