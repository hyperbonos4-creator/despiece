"""El Fit no deja que un bloque lejano saque la planta de la pantalla."""

from __future__ import annotations

from despiece.models.drawing import DrawingEntity, DrawingSnapshot
from despiece.visualization.cad_viewer.camera import fit_bbox


def _drawing(entities: list[DrawingEntity]) -> DrawingSnapshot:
    return DrawingSnapshot(source_path="fit.dxf", source_format="dxf", entities=entities)


def _line(eid: str, a: tuple[float, float], b: tuple[float, float]) -> DrawingEntity:
    return DrawingEntity(
        id=eid,
        kind="line",
        points=[(a[0], a[1], 0.0), (b[0], b[1], 0.0)],
    )


def _block(eid: str, xy: tuple[float, float]) -> DrawingEntity:
    return DrawingEntity(id=eid, kind="block_ref", points=[(xy[0], xy[1], 0.0)])


def test_remote_block_does_not_move_fit():
    drawing = _drawing(
        [
            _line("L1", (0.0, 0.0), (100.0, 0.0)),
            _line("L2", (0.0, 0.0), (0.0, 40.0)),
            _block("NEAR", (2.0, 2.0)),
            _block("EDGE", (109.0, 0.0)),
            _block("FAR", (1_000_000.0, -1_000_000.0)),
        ]
    )
    cam = fit_bbox(drawing)
    assert cam.width == 109.0
    assert cam.height == 40.0
    assert cam.min_x == 0.0
    assert cam.max_x == 109.0


def test_block_only_drawing_keeps_full_extent():
    drawing = _drawing(
        [
            _block("A", (0.0, 0.0)),
            _block("B", (100.0, 0.0)),
            _block("C", (0.0, 40.0)),
        ]
    )
    cam = fit_bbox(drawing)
    assert cam.min_x == 0.0
    assert cam.min_y == 0.0
    assert cam.max_x == 100.0
    assert cam.max_y == 40.0
