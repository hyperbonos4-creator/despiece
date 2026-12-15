"""Círculos, arcos, cotas y bloques se dibujan; el punto queda solo si el bloque está vacío."""

from __future__ import annotations

from pathlib import Path

import ezdxf

from despiece.cad.importer import import_drawing
from despiece.visualization.cad_viewer.renderer import render_svg


def _drawing(path: Path):
    doc = ezdxf.new("R2010")
    msp = doc.modelspace()
    msp.add_circle((0, 0), radius=2.5, dxfattribs={"layer": "GEOM"})
    msp.add_arc((10, 0), radius=3, start_angle=0, end_angle=90, dxfattribs={"layer": "GEOM"})
    block = doc.blocks.new("COLUMNA")
    block.add_line((0, 0), (1, 0))
    block.add_line((1, 0), (1, 2))
    msp.add_blockref("COLUMNA", (5, 5), dxfattribs={"layer": "ESTR"})
    dim = msp.add_linear_dim(base=(0, 4), p1=(0, 0), p2=(5, 0), dxfattribs={"layer": "COTAS"})
    dim.render()
    doc.saveas(path)
    return import_drawing(path)


def test_import_keeps_circle_arc_block_and_dimension(tmp_path: Path):
    drawing = _drawing(tmp_path / "detalle.dxf")
    circle = next(entity for entity in drawing.entities if entity.kind == "circle")
    arc = next(entity for entity in drawing.entities if entity.kind == "arc")
    block = next(entity for entity in drawing.entities if entity.kind == "block_ref")
    dimension = next(entity for entity in drawing.entities if entity.kind == "dimension")

    assert circle.attributes["radius"] == 2.5
    assert arc.attributes["start_angle"] == 0
    assert arc.attributes["end_angle"] == 90
    assert len(block.attributes["primitives"]) == 2
    assert block.attributes["primitives"][0]["points"][0][:2] == (5.0, 5.0)
    assert dimension.attributes["primitives"]
    assert dimension.attributes["text_height"] > 0
    assert dimension.text


def test_svg_draws_circle_arc_block_geometry_and_dimension(tmp_path: Path):
    drawing = _drawing(tmp_path / "detalle.dxf")
    svg = render_svg(drawing)
    assert 'r="2.5000"' in svg
    assert " A 3.0000 3.0000 " in svg
    assert 'x1="5.0000"' in svg and 'y1="-5.0000"' in svg
    assert 'x2="6.0000"' in svg
    assert "dim-text" in svg
    assert "font-size:10" not in svg
    assert "vector-effect:non-scaling-stroke" in svg
    assert "stroke-width:1px" in svg
    assert f'font-size="{drawing.entities and next(e for e in drawing.entities if e.kind == "dimension").attributes["text_height"]:.4f}"' in svg  # noqa: E501  # el enunciado no cabe en 100 sin cortar una palabra


def test_text_uses_cad_height_not_a_fixed_twelve(tmp_path: Path):
    """En metros, font-size 12 tapa la planta. El rótulo sale a la altura del CAD."""
    doc = ezdxf.new("R2010")
    msp = doc.modelspace()
    msp.add_line((0, 0), (20, 0))
    msp.add_text("APTO 201", dxfattribs={"height": 0.15, "rotation": 90}).set_placement((2, 2))
    msp.add_mtext("1000.25", dxfattribs={"char_height": 0.18}).set_location((4, 4))
    msp.add_mtext("sin altura").set_location((6, 6))
    path = tmp_path / "rotulos.dxf"
    doc.saveas(path)

    drawing = import_drawing(path)
    text = next(entity for entity in drawing.entities if entity.kind == "text")
    mtexts = [entity for entity in drawing.entities if entity.kind == "mtext"]
    assert text.attributes["height"] == 0.15
    assert text.attributes["rotation"] == 90
    assert mtexts[0].attributes["height"] == 0.18

    svg = render_svg(drawing)
    assert 'font-size="0.1500"' in svg
    assert 'font-size="0.1800"' in svg
    assert 'font-size="12"' not in svg
    assert "rotate(-90.00" in svg
    # El que no trae altura usa la mediana de los que sí, nunca 12 unidades.
    bare = next(entity for entity in mtexts if entity.text == "sin altura")
    bare.attributes["height"] = 0
    from despiece.visualization.cad_viewer.camera import fit_bbox
    from despiece.visualization.cad_viewer.renderer import fallback_text_height

    assert fallback_text_height(drawing, fit_bbox(drawing)) == 0.18
    svg_bare = render_svg(drawing)
    assert 'font-size="12"' not in svg_bare
    assert svg_bare.count('font-size="0.1800"') >= 2
