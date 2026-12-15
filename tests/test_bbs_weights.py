"""Pesos declarados (CAD/SDI) no se pierden al construir la cartilla."""

from __future__ import annotations

from pathlib import Path

import pytest

from despiece.bbs.convert import load_bbs_rows, schedule_from_rows
from despiece.bbs.sdi import load_sdi

REAL = Path(__file__).resolve().parents[1] / "examples" / "real"
SDI = REAL / "1001.SDI"
DXF = REAL / "dxf" / "uk_sample.dxf"


def test_declared_weight_propagates_from_cad_to_schedule():
    if not DXF.exists():
        pytest.skip("uk_sample.dxf no disponible")

    rows = load_bbs_rows(DXF, sdi_path=SDI if SDI.exists() else None)
    assert len(rows) == 80
    with_weight = [r for r in rows if r.weight_cut_kg is not None]
    assert len(with_weight) == 80

    declared_sum = round(sum(r.weight_cut_kg for r in with_weight), 2)  # type: ignore[arg-type]
    assert declared_sum == 22972.50

    schedule = schedule_from_rows(rows, project_name="UK CAD weights")
    assert schedule.total_declared_weight_kg == 22972.50
    assert all(m.declared_weight_kg is not None for m in schedule.marks)

    recon = schedule.weight_reconciliation()
    assert recon["declared_kg"] == 22972.50
    assert recon["calculated_kg"] == 22964.78
    assert recon["delta_declared_minus_calculated_kg"] == 7.72

    # Conciliación por diámetro (CAD - calculado)
    by_d = {row["diameter"]: row for row in recon["by_diameter"]}
    assert by_d["10mm"]["delta_kg"] == pytest.approx(-0.14, abs=0.02)
    assert by_d["16mm"]["delta_kg"] == pytest.approx(6.54, abs=0.02)


def test_sdi_keeps_calculated_and_file_weight_separate():
    rows = load_sdi(SDI)
    schedule = schedule_from_rows(rows, project_name="UK SDI")
    # SDI no trae Weight_-_CUT por fila; el peso de archivo sí
    assert schedule.source_file_weight_kg == 22972.5
    assert schedule.total_weight_kg == 22964.78
    assert schedule.total_declared_weight_kg is None
    recon = schedule.weight_reconciliation()
    assert recon["delta_file_minus_calculated_kg"] == 7.72
