"""Proyecta una cartilla Schedule a filas BbsRow para el mismo motor de validación."""

from __future__ import annotations

from despiece.bbs.rows import BbsRow
from despiece.models.schedule import Schedule

_LEG_KEYS = ("A", "B", "C", "D", "E", "F", "G", "H", "J", "K")


def rows_from_schedule(schedule: Schedule) -> list[BbsRow]:
    """
    Reconstruye filas BBS desde marcas de cartilla.

    Permite que `verify_schedule` ejecute la misma profundidad que `verify_bbs`.
    """
    rows: list[BbsRow] = []
    for mark in schedule.marks:
        figure_code = str(
            mark.figure.code.value
            if hasattr(mark.figure.code, "value")
            else mark.figure.code
        )
        legs_mm: dict[str, float | None] = {k: None for k in _LEG_KEYS}
        for key, value in mark.figure.legs.items():
            if key in legs_mm and value is not None:
                legs_mm[key] = float(value) * 1000.0

        element = ", ".join(mark.element_ids) if mark.element_ids else ""
        rows.append(
            BbsRow(
                mark=mark.mark,
                element=element,
                size=mark.diameter_code,
                total=int(mark.quantity),
                cut_mm=float(mark.cut_length_m) * 1000.0,
                shape=figure_code,
                A=legs_mm["A"],
                B=legs_mm["B"],
                C=legs_mm["C"],
                D=legs_mm["D"],
                E=legs_mm["E"],
                F=legs_mm["F"],
                G=legs_mm["G"],
                H=legs_mm["H"],
                J=legs_mm["J"],
                K=legs_mm["K"],
                weight_cut_kg=mark.declared_weight_kg,
                source="schedule",
                raw={"from_schedule": True, "source_refs": list(mark.source_refs)},
            )
        )
    # Propagar peso de archivo si existe
    if schedule.source_file_weight_kg is not None and rows:
        for row in rows:
            row.raw["file_weight_kg"] = schedule.source_file_weight_kg
    return rows
