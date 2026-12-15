"""Importador Excel BBS: fidelidad geométrica y campos completos."""

from __future__ import annotations

from pathlib import Path

import pytest

from despiece.bbs.convert import BbsGeometryError, bars_from_rows, load_bbs_rows, schedule_from_rows
from despiece.bbs.rows import BbsRow

REAL = Path(__file__).resolve().parents[1] / "examples" / "real"
XLS = REAL / "uk_bbs_form.xls"


def test_uk_xls_preserves_geometry_qty_and_weight():
    if not XLS.exists():
        pytest.skip("uk_bbs_form.xls no disponible")
    rows = load_bbs_rows(XLS)
    assert len(rows) == 48
    assert sum(r.total for r in rows) == 1814

    # Campos que antes se perdían
    assert all(r.members is not None for r in rows)
    assert all(r.qty_each is not None for r in rows)
    assert any(r.A for r in rows)
    assert any(r.weight_cut_kg for r in rows)

    shapes = {r.shape for r in rows}
    assert {"00", "11", "15", "21", "29"}.issubset(shapes)

    # Marca 01: L shape 11 con A/B y peso
    m01 = next(r for r in rows if r.mark == "01")
    assert m01.shape == "11"
    assert m01.A == 300
    assert m01.B == 3850
    assert m01.members == 1
    assert m01.qty_each == 550
    assert m01.total == 550
    assert m01.weight_cut_kg == pytest.approx(8640.019, rel=1e-4)

    # Marca 03: shape 15 con A,B,C
    m03 = next(r for r in rows if r.mark == "03")
    assert m03.shape == "15"
    assert m03.A == 2770
    assert m03.B == 855
    assert m03.C == 4140

    schedule = schedule_from_rows(rows, project_name="UK XLS")
    assert len(schedule.marks) == 48
    assert schedule.total_bars == 1814
    # No todas rectas
    figures = {
        str(m.figure.code.value if hasattr(m.figure.code, "value") else m.figure.code)
        for m in schedule.marks
    }
    assert "11" in figures
    assert "15" in figures
    assert schedule.total_declared_weight_kg is not None
    assert schedule.total_declared_weight_kg > 0

    # Geometría real: no falso PASS por haber inventado rectas
    bent = [m for m in schedule.marks if str(
        m.figure.code.value if hasattr(m.figure.code, "value") else m.figure.code
    ) not in {"00", "01"}]
    assert bent
    assert all(m.figure.legs for m in bent)


def test_bars_from_rows_refuses_to_invent_straight_geometry():
    rows = [
        BbsRow(
            mark="99",
            element="RW1",
            size="H16",
            total=2,
            cut_mm=3000,
            shape="21",  # U sin tramos
            source="excel",
        )
    ]
    with pytest.raises(BbsGeometryError, match="incompleta|inventa|parcial"):
        bars_from_rows(rows)
