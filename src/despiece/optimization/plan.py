"""Orquesta demanda → packing → desperdicio. No modifica Schedule.marks."""

from __future__ import annotations

from despiece.models.diameters import resolve_diameter
from despiece.models.schedule import Schedule
from despiece.optimization.constraints import PlantProfile
from despiece.optimization.cutting_stock import CutInfeasibleError, pack_all
from despiece.optimization.types import CutDemand, CutPlan
from despiece.optimization.validate_input import (
    ScheduleNotApprovedError,
    validate_approved_schedule,
)
from despiece.optimization.waste import aggregate_waste


class PlanRejected(Exception):
    """Rechazo de entrada (exit 2) o corte infactible (exit 4)."""

    def __init__(self, message: str, *, exit_code: int) -> None:
        super().__init__(message)
        self.exit_code = exit_code


def demands_from_schedule(schedule: Schedule) -> list[CutDemand]:
    demands: list[CutDemand] = []
    for mark in schedule.marks:
        if mark.quantity <= 0 or mark.cut_length_m <= 0:
            continue
        try:
            resolve_diameter(mark.diameter_code)
        except ValueError as exc:
            raise PlanRejected(str(exc), exit_code=4) from exc
        demands.append(
            CutDemand(
                mark=mark.mark,
                diameter_code=mark.diameter_code,
                length_m=float(mark.cut_length_m),
                quantity=int(mark.quantity),
            )
        )
    if not demands:
        raise PlanRejected("Cartilla sin piezas de corte.", exit_code=4)
    return demands


def build_cut_plan(schedule: Schedule, profile: PlantProfile | None = None) -> CutPlan:
    """Artefacto derivado. La cartilla aprobada no se altera."""
    profile = profile or PlantProfile()
    try:
        content_hash = validate_approved_schedule(schedule)
    except ScheduleNotApprovedError as exc:
        raise PlanRejected(str(exc), exit_code=2) from exc

    snapshot_marks = len(schedule.marks)
    demands = demands_from_schedule(schedule)
    try:
        per_diameter = pack_all(demands, profile)
    except CutInfeasibleError as exc:
        raise PlanRejected(str(exc), exit_code=4) from exc
    except ValueError as exc:
        raise PlanRejected(str(exc), exit_code=4) from exc

    if len(schedule.marks) != snapshot_marks:
        raise RuntimeError("El plan de corte no debe mutar la cartilla")

    waste = aggregate_waste(per_diameter, profile)
    return CutPlan(
        project_name=schedule.project_name,
        export_unit=profile.export_unit,
        schedule_hash=content_hash,
        profile_hash=profile.profile_hash(),
        per_diameter=per_diameter,
        waste=waste,
        notes=[
            "Objetivo: minimizar varillas (stock más largo que quepa). "
            "Desempate: remanente reutilizable. Exacto solo en instancias pequeñas.",
            "Pesos del plan usan tabla interna kg/m; no sustituyen el peso declarado.",
            "Kerf entre piezas; el remanente < min_remnant_m cuenta como scrap.",
        ],
    )
