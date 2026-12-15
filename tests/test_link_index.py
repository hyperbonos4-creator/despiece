"""Índice de linking mark ↔ handle / xy (≥95% en uk_sample)."""

from __future__ import annotations

from pathlib import Path

import pytest

from despiece.bbs.convert import load_bbs_rows, schedule_from_rows
from despiece.cad.importer import import_drawing
from despiece.geometry.figures_factory import straight
from despiece.models.bar import BarInstance
from despiece.models.drawing import DrawingEntity, DrawingLayer, DrawingSnapshot
from despiece.schedule.builder import build_schedule
from despiece.visualization.linking.index import build_link_index, linked_mark_ratio
from despiece.visualization.linking.resolve import (
    primary_handle,
    resolve_from_handle,
    resolve_from_xy,
)
from despiece.visualization.selection.sync import apply_selection

REAL = Path(__file__).resolve().parents[1] / "examples" / "real"
SDI = REAL / "1001.SDI"
DXF = REAL / "dxf" / "uk_sample.dxf"


def test_link_index_synthetic_and_resolve():
    bars = [
        BarInstance(
            diameter_code="#4",
            figure=straight(1.0),
            quantity=1,
            element_id="E1",
            original_mark="01",
            cad_handle="H01",
            location_xy=(100.0, 200.0),
        ),
        BarInstance(
            diameter_code="#5",
            figure=straight(2.0),
            quantity=2,
            element_id="E2",
            original_mark="02",
            # sin handle ni xy → orphan schedule
        ),
    ]
    schedule = build_schedule(bars, project_name="Link syn")
    drawing = DrawingSnapshot(
        source_path="mem.dxf",
        source_format="dxf",
        layers=[DrawingLayer(name="0", on=True)],
        entities=[
            DrawingEntity(
                id="INSERT-0",
                kind="block_ref",
                layer="0",
                points=[(50.0, 50.0, 0.0)],
                attributes={
                    "handle": "ORPHAN1",
                    "name": "BBS_ROW",
                    "attribs": {"Bar_Mark": "99"},
                },
            ),
            DrawingEntity(
                id="INSERT-1",
                kind="block_ref",
                layer="0",
                points=[(100.0, 200.0, 0.0)],
                attributes={
                    "handle": "H01",
                    "name": "BBS_ROW",
                    "attribs": {"Bar_Mark": "01"},
                },
            ),
        ],
    )
    index = build_link_index(schedule, drawing)
    lid01 = next(lid for lid, e in index.by_mark.items() if e.mark == "01")
    lid02 = next(lid for lid, e in index.by_mark.items() if e.mark == "02")
    assert index.by_mark[lid01].link_ok
    assert index.by_mark[lid02].link_ok is False
    assert lid02 in index.orphans_schedule
    assert "ORPHAN1" in index.orphans_cad
    assert "H01" not in index.orphans_cad
    assert resolve_from_handle(index, "H01") == [lid01]
    assert primary_handle(index.by_mark[lid01]) == "H01"
    assert resolve_from_xy(index, (100.0, 200.0)) == [lid01]

    sel = apply_selection(index, handle="H01")
    assert sel.mark == "01"
    assert sel.link_id == lid01
    assert sel.event == "EntitySelected"
    sel2 = apply_selection(index, mark="01")
    assert sel2.handle == "H01"
    assert sel2.event == "MarkSelected"


def test_link_index_uk_sample_coverage():
    if not DXF.exists():
        pytest.skip("uk_sample.dxf no disponible")

    rows = load_bbs_rows(DXF, sdi_path=SDI if SDI.exists() else None)
    schedule = schedule_from_rows(rows, project_name="UK link")
    drawing = import_drawing(DXF)
    index = build_link_index(schedule, drawing)

    assert len(schedule.marks) == 80
    ratio = linked_mark_ratio(index)
    assert ratio >= 0.95, f"linked ratio {ratio:.2%} < 95%"
    # Bidireccional: al menos un handle de cartilla resuelve a su marca
    linked = [e for e in index.by_mark.values() if e.handles]
    assert linked
    sample = linked[0]
    assert sample.link_id in resolve_from_handle(index, sample.handles[0])
