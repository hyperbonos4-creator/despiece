"""Regresión oficial: 1001.SDI → 80 marcas, 5 elementos, 4260 barras."""

from __future__ import annotations

from pathlib import Path

from despiece.bbs.convert import bars_from_rows, element_totals, schedule_from_rows
from despiece.bbs.sdi import load_sdi, sdi_header

REAL = Path(__file__).resolve().parents[1] / "examples" / "real"
SDI = REAL / "1001.SDI"


def test_sdi_uk_sample_regression():
    assert SDI.exists(), "Falta examples/real/1001.SDI"
    rows = load_sdi(SDI)
    assert len(rows) == 80

    totals = element_totals(rows)
    assert set(totals) == {"FOUND 1", "FOUND 2", "FOUND 3", "P1", "P2"}
    assert totals["FOUND 1"] == {"records": 18, "bars": 1044}
    assert totals["FOUND 2"] == {"records": 8, "bars": 597}
    assert totals["FOUND 3"] == {"records": 30, "bars": 1455}
    assert totals["P1"] == {"records": 19, "bars": 648}
    assert totals["P2"] == {"records": 5, "bars": 516}

    total_bars = sum(r.total for r in rows)
    assert total_bars == 4260

    # Marcas originales 01..80
    marks = sorted(rows, key=lambda r: int(r.mark))
    assert [r.mark for r in marks] == [f"{i:02d}" for i in range(1, 81)]

    # Dimensiones G en marcas 59/60
    m59 = next(r for r in rows if r.mark == "59")
    m60 = next(r for r in rows if r.mark == "60")
    assert m59.shape == "9944"
    assert m59.G == 835
    assert m60.G == 835
    assert m59.F == 835

    header = sdi_header(SDI)
    assert header.get("FHSYS") == "SCORPIO"

    schedule = schedule_from_rows(
        rows,
        project_name="UK Sample SDI",
        project_code="1001",
    )
    assert schedule.total_bars == 4260
    assert len(schedule.marks) == 80

    bars = bars_from_rows(rows)
    assert all(b.original_mark for b in bars)
    assert all(b.original_shape for b in bars)
    # Figura 9944 y tramo G preservados
    bar59 = next(b for b in bars if b.original_mark == "59")
    assert str(bar59.figure.code) == "9944" or (
        hasattr(bar59.figure.code, "value") and bar59.figure.code.value == "9944"
    )
    assert abs(bar59.figure.legs["G"] - 0.835) < 1e-9

    # Peso archivo declarado vs calculado (tabla interna); no se pierden
    assert schedule.source_file_weight_kg == 22972.5
    assert schedule.total_weight_kg == 22964.78
    recon = schedule.weight_reconciliation()
    assert recon["delta_file_minus_calculated_kg"] == 7.72


def test_sdi_preserves_bend_types():
    rows = load_sdi(SDI)
    shapes = {r.shape for r in rows}
    assert {"00", "11", "21", "23", "32", "47", "51", "98", "9944"}.issubset(shapes)
