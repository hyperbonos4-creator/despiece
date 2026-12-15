"""Sombreados, sólidos y xrefs: se dibujan o se declaran, no se inventan."""

from __future__ import annotations

import ezdxf

from despiece.cad.importer import import_drawing
from despiece.models.drawing import DrawingEntity, DrawingSnapshot
from despiece.models.schedule import Schedule
from despiece.visualization.api import build_view_model
from despiece.visualization.cad_viewer.camera import fit_bbox
from despiece.visualization.cad_viewer.renderer import render_svg


def _dxf(tmp_path):
    doc = ezdxf.new("R2010")
    msp = doc.modelspace()
    msp.add_lwpolyline([(0, 0), (10, 0), (10, 10), (0, 10)], close=True)
    # SOLID guarda 0,1,3,2: el contorno debe salir en orden de dibujo.
    msp.add_solid([(0, 0), (4, 0), (0, 4), (4, 4)], dxfattribs={"layer": "RELLENO"})
    hatch = msp.add_hatch(color=3, dxfattribs={"layer": "SOMBRA"})
    hatch.paths.add_polyline_path([(2, 2), (8, 2), (8, 8), (2, 8)], is_closed=True)
    doc.blocks.new(name="PLANTA_EXT")
    xref = doc.blocks.get("PLANTA_EXT")
    xref.block.dxf.flags = 4
    xref.block.dxf.xref_path = "C:/otros/planta.dwg"
    msp.add_blockref("PLANTA_EXT", (50, 50))
    path = tmp_path / "relleno.dxf"
    doc.saveas(path)
    return path


def test_import_reads_solid_hatch_and_declares_xrefs(tmp_path):
    drawing = import_drawing(_dxf(tmp_path))
    by_kind = {}
    for entity in drawing.entities:
        by_kind.setdefault(entity.kind, []).append(entity)

    solid = by_kind["solid"][0]
    assert solid.layer == "RELLENO"
    assert [tuple(p[:2]) for p in solid.points] == [(0, 0), (4, 0), (4, 4), (0, 4)]

    hatch = by_kind["hatch"][0]
    assert hatch.layer == "SOMBRA"
    assert len(hatch.attributes["paths"]) == 1
    assert len(hatch.attributes["paths"][0]) >= 4

    assert [x["name"] for x in drawing.xrefs] == ["PLANTA_EXT"]
    assert drawing.xrefs[0]["path"] == "C:/otros/planta.dxf" or "planta.dwg" in drawing.xrefs[0]["path"]  # noqa: E501  # el enunciado no cabe en 100 sin cortar una palabra
    assert drawing.xrefs[0]["inserts"] == 1
    assert drawing.xrefs[0]["resolved"] is False
    ref = next(e for e in by_kind["block_ref"] if e.attributes.get("name") == "PLANTA_EXT")
    assert ref.attributes["xref"] is True


def test_render_draws_fills_under_geometry_and_marks_xref(tmp_path):
    drawing = import_drawing(_dxf(tmp_path))
    svg = render_svg(drawing)
    assert 'class="ent solid"' in svg
    assert 'class="ent hatch"' in svg
    assert "xref-marker" in svg
    # Los rellenos van antes que la polilínea para quedar debajo.
    assert svg.index('class="ent solid"') < svg.index("<polygon class=\"ent\"")
    assert svg.index('class="ent hatch"') < svg.index("<polygon class=\"ent\"")

    hidden = render_svg(drawing, layer_overrides={"SOMBRA": False, "RELLENO": False})
    assert 'class="ent hatch"' not in hidden
    assert 'class="ent solid"' not in hidden

    model = build_view_model(drawing, Schedule(project_name="x", marks=[]))
    assert model["drawing"]["xrefs"][0]["name"] == "PLANTA_EXT"
    assert model["drawing"]["summary"]["xrefs"] == 1


def test_far_hatch_does_not_move_the_fit():
    wall = DrawingEntity(
        id="p", kind="polyline", points=[(0, 0, 0), (10, 0, 0), (10, 10, 0), (0, 10, 0)],
        attributes={"closed": True},
    )
    far_hatch = DrawingEntity(
        id="h", kind="hatch", layer="0", points=[(9000.0, 9000.0, 0.0)],
        attributes={"paths": [[[9000, 9000], [9100, 9000], [9100, 9100]]]},
    )
    drawing = DrawingSnapshot(
        source_path="x.dxf", source_format="dxf", entities=[wall, far_hatch]
    )
    cam = fit_bbox(drawing)
    assert cam.max_x <= 10.0 and cam.max_y <= 10.0
