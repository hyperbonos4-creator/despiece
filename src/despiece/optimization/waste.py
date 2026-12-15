"""Agrega scrap y remanentes del plan (kg con tabla interna, no declared)."""

from __future__ import annotations

from despiece.models.diameters import resolve_diameter
from despiece.optimization.constraints import PlantProfile
from despiece.optimization.types import DiameterCutPlan, WasteReport


def _kg_per_m(diameter_code: str) -> float:
    return float(resolve_diameter(diameter_code).weight_kg_per_m)


def aggregate_waste(plans: list[DiameterCutPlan], profile: PlantProfile) -> WasteReport:
    scrap_m = 0.0
    scrap_kg = 0.0
    remnant_m = 0.0
    remnant_kg = 0.0
    useful_kg = 0.0
    stock_kg = 0.0
    by_diameter: list[dict] = []

    for plan in plans:
        wpm = _kg_per_m(plan.diameter_code)
        d_scrap_m = sum(p.scrap_m * p.bar_count for p in plan.patterns)
        d_rem_m = sum(p.remnant_m * p.bar_count for p in plan.patterns)
        d_useful_m = plan.total_demand_length_m
        d_stock_m = plan.total_stock_length_m
        scrap_m += d_scrap_m
        remnant_m += d_rem_m
        scrap_kg += d_scrap_m * wpm
        remnant_kg += d_rem_m * wpm
        useful_kg += d_useful_m * wpm
        stock_kg += d_stock_m * wpm
        by_diameter.append(
            {
                "diameter": plan.diameter_code,
                "bars_used": plan.bars_used,
                "stock_m": round(d_stock_m, 4),
                "demand_m": round(d_useful_m, 4),
                "kerf_m": plan.total_kerf_m,
                "scrap_m": round(d_scrap_m, 4),
                "scrap_kg": round(d_scrap_m * wpm, 3),
                "remnant_reusable_m": round(d_rem_m, 4),
                "utilization_pct": plan.utilization_pct,
                "solver": plan.solver,
                "min_remnant_m": profile.min_remnant_m,
            }
        )

    util = (useful_kg / stock_kg * 100.0) if stock_kg > 0 else 0.0
    return WasteReport(
        scrap_m=round(scrap_m, 4),
        scrap_kg=round(scrap_kg, 3),
        remnant_reusable_m=round(remnant_m, 4),
        remnant_reusable_kg=round(remnant_kg, 3),
        useful_kg=round(useful_kg, 3),
        stock_kg=round(stock_kg, 3),
        utilization_pct=round(util, 4),
        by_diameter=by_diameter,
    )
