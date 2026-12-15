"""Cálculo de longitudes desarrolladas y ganchos."""

from __future__ import annotations

from despiece.models.diameters import Diameter
from despiece.models.figures import FigureCode, RebarFigure

# Factores típicos (ACI / NSR-10 orientativos). Ajustables por proyecto.
HOOK_90_FACTOR = 12.0  # 12 db
HOOK_180_FACTOR = 8.0  # 8 db (mínimo común; validar con norma del proyecto)
BEND_DEDUCTION_FACTOR = 0.0  # Por defecto sin deducción; se calibrará con proveedor


def hook_allowance_m(diameter: Diameter, angle_deg: float | None) -> float:
    """Longitud adicional de gancho en metros."""
    if angle_deg is None:
        return 0.0
    db = diameter.nominal_m
    if abs(angle_deg - 90.0) < 1e-6:
        return HOOK_90_FACTOR * db
    if abs(angle_deg - 180.0) < 1e-6:
        return HOOK_180_FACTOR * db
    # Interpolación simple para ángulos intermedios
    return max(angle_deg / 90.0, 1.0) * HOOK_90_FACTOR * db * 0.5


def developed_length(figure: RebarFigure, diameter: Diameter) -> float:
    """
    Longitud de corte aproximada a partir de tramos + ganchos.

    No sustituye el criterio del ingeniero ni las tablas del proveedor;
    es la base matemática del motor para agrupar y cuantificar.
    """
    legs = sum(figure.ordered_lengths())
    hooks = hook_allowance_m(diameter, figure.hook_start_deg) + hook_allowance_m(
        diameter, figure.hook_end_deg
    )

    code = figure.code.value if isinstance(figure.code, FigureCode) else str(figure.code)

    # Estribos cerrados: si solo dan A y B (ancho x alto), desarrollar perímetro + ganchos.
    if code == FigureCode.STIRRUP_CLOSED.value and set(figure.legs) <= {"A", "B"}:
        a = figure.legs.get("A", 0.0)
        b = figure.legs.get("B", 0.0)
        # 2A + 2B + ganchos de cierre (si no vienen en legs)
        if "C" not in figure.legs:
            legs = 2 * a + 2 * b
            if figure.hook_end_deg is None and figure.hook_start_deg is None:
                hooks = hook_allowance_m(diameter, 135.0) * 2

    return round(legs + hooks - BEND_DEDUCTION_FACTOR * diameter.nominal_m, 4)
