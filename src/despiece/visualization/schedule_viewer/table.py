"""Filas de cartilla para el viewer (+ estado de link)."""

from __future__ import annotations

from typing import Any

from despiece.models.schedule import Schedule
from despiece.visualization.linking.index import LinkIndex
from despiece.visualization.schedule_viewer.detail_panel import (
    nominated_dims,
    origin_shape_code,
)


def schedule_table_rows(
    schedule: Schedule,
    link_index: LinkIndex,
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for idx, mark in enumerate(schedule.marks, start=1):
        link_id = (mark.link_id or "").strip() or f"{mark.mark}::{idx}"
        entry = link_index.by_mark.get(link_id)
        link_status = "ok" if entry and entry.link_ok else "orphan"
        figure = str(
            mark.figure.code.value
            if hasattr(mark.figure.code, "value")
            else mark.figure.code
        )
        rows.append(
            {
                "link_id": link_id,
                "mark": mark.mark,
                "diameter": mark.diameter_code,
                "figure": figure,
                "origin_shape": origin_shape_code(
                    list(mark.source_refs),
                    mark.notes,
                    mark.figure.description or "",
                ),
                "dims": nominated_dims(mark.figure.legs),
                "cut_length_m": round(mark.cut_length_m, 3),
                "quantity": mark.quantity,
                "total_weight_kg": round(mark.total_weight_kg, 2),
                "declared_weight_kg": (
                    round(mark.declared_weight_kg, 2)
                    if mark.declared_weight_kg is not None
                    else None
                ),
                "element": ", ".join(mark.element_ids),
                "link_status": link_status,
                "handles": list(entry.handles) if entry else [],
                "has_xy": bool(entry.points) if entry else False,
            }
        )
    return rows
