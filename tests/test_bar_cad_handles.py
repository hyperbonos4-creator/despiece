"""Preservación de cad_handles / locations_xy al agrupar y en content_hash."""

from __future__ import annotations

from pathlib import Path

import pytest

from despiece.bbs.convert import load_bbs_rows, schedule_from_rows
from despiece.geometry.figures_factory import straight
from despiece.models.bar import BarInstance
from despiece.schedule.builder import build_schedule
from despiece.schedule.grouper import group_bars
from despiece.validation.engine import schedule_content_hash

REAL = Path(__file__).resolve().parents[1] / "examples" / "real"
SDI = REAL / "1001.SDI"
DXF = REAL / "dxf" / "uk_sample.dxf"


def test_group_bars_preserves_handles_and_xy():
    fig = straight(2.0)
    bars = [
        BarInstance(
            diameter_code="#4",
            figure=fig,
            quantity=1,
            element_id="E1",
            original_mark="01",
            cad_handle="A1",
            location_xy=(10.0, 20.0),
        ),
        BarInstance(
            diameter_code="#4",
            figure=fig,
            quantity=1,
            element_id="E1",
            original_mark="01",
            cad_handle="A2",
            location_xy=(11.0, 21.0),
        ),
        BarInstance(
            diameter_code="#4",
            figure=fig,
            quantity=1,
            element_id="E1",
            original_mark="01",
            cad_handle="A1",  # duplicado: no se inventa ni se repite
            location_xy=(10.0, 20.0),
        ),
        BarInstance(
            diameter_code="#4",
            figure=fig,
            quantity=1,
            element_id="E1",
            original_mark="01",
            cad_handle="",
            location_xy=None,
        ),
    ]
    marks = group_bars(bars, mark_prefix="")
    assert len(marks) == 1
    assert marks[0].cad_handles == ["A1", "A2"]
    assert marks[0].locations_xy == [(10.0, 20.0), (11.0, 21.0)]


def test_content_hash_includes_handles_and_xy():
    fig = straight(1.5)
    base = BarInstance(
        diameter_code="#5",
        figure=fig,
        quantity=2,
        element_id="C1",
        original_mark="10",
        cad_handle="H1",
        location_xy=(1.0, 2.0),
    )
    schedule_a = build_schedule([base], project_name="HashHandles")
    schedule_b = build_schedule(
        [
            BarInstance(
                diameter_code="#5",
                figure=fig,
                quantity=2,
                element_id="C1",
                original_mark="10",
                cad_handle="H2",
                location_xy=(1.0, 2.0),
            )
        ],
        project_name="HashHandles",
    )
    assert schedule_content_hash(schedule_a) != schedule_content_hash(schedule_b)

    schedule_c = build_schedule(
        [
            BarInstance(
                diameter_code="#5",
                figure=fig,
                quantity=2,
                element_id="C1",
                original_mark="10",
                cad_handle="H1",
                location_xy=(9.0, 9.0),
            )
        ],
        project_name="HashHandles",
    )
    assert schedule_content_hash(schedule_a) != schedule_content_hash(schedule_c)


def test_cad_sdi_marks_preserve_handles_xy():
    if not DXF.exists():
        pytest.skip("uk_sample.dxf no disponible")

    rows = load_bbs_rows(DXF, sdi_path=SDI if SDI.exists() else None)
    schedule = schedule_from_rows(rows, project_name="UK CAD handles")
    with_handle = [m for m in schedule.marks if m.cad_handles]
    with_xy = [m for m in schedule.marks if m.locations_xy]
    assert len(with_handle) >= 70
    assert len(with_xy) >= 70
    # No se inventan handles vacíos
    assert all(all(h.strip() for h in m.cad_handles) for m in schedule.marks)
