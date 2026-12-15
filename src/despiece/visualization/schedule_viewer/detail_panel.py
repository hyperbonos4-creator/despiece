"""Panel de detalle A–K, figura, elemento, source, tres pesos."""

from __future__ import annotations

import re
from typing import Any

from despiece.models.bar import BarMark
from despiece.models.schedule import Schedule
from despiece.visualization.linking.index import LinkIndex

_SHAPE_IN_REF = re.compile(r"(?:^|\|)shape:([^|]+)")
_SHAPE_IN_TEXT = re.compile(r"shape\s+([0-9A-Za-z]+)", re.IGNORECASE)
_LEG_KEYS = ("A", "B", "C", "D", "E", "F", "G", "H", "J", "K")


def origin_shape_code(
    source_refs: list[str] | None,
    notes: str = "",
    description: str = "",
) -> str:
    """Código de figura escrito en la procedencia. Vacío si el archivo no lo trae."""
    for ref in source_refs or []:
        match = _SHAPE_IN_REF.search(str(ref))
        if match:
            return match.group(1).strip()
    for text in (notes, description):
        match = _SHAPE_IN_TEXT.search(str(text or ""))
        if match:
            return match.group(1).strip()
    return ""


def nominated_dims(legs: dict[str, float]) -> dict[str, float]:
    dims: dict[str, float] = {}
    for key in _LEG_KEYS:
        value = legs.get(key)
        if value is None:
            continue
        dims[key] = float(value)
    return dims


def mark_detail(
    schedule: Schedule,
    link_or_mark: str | None,
    link_index: LinkIndex | None = None,
) -> dict[str, Any] | None:
    if not link_or_mark:
        return None

    mark: BarMark | None = None
    link_id = link_or_mark
    for idx, m in enumerate(schedule.marks, start=1):
        lid = (m.link_id or "").strip() or f"{m.mark}::{idx}"
        if lid == link_or_mark or m.mark == link_or_mark:
            mark = m
            link_id = lid
            if lid == link_or_mark:
                break

    if mark is None:
        return None

    legs = mark.figure.legs
    dims = nominated_dims(legs)
    figure = str(
        mark.figure.code.value
        if hasattr(mark.figure.code, "value")
        else mark.figure.code
    )
    entry = link_index.by_mark.get(link_id) if link_index else None

    return {
        "link_id": link_id,
        "mark": mark.mark,
        "diameter": mark.diameter_code,
        "figure": figure,
        "origin_shape": origin_shape_code(
            list(mark.source_refs),
            mark.notes,
            mark.figure.description or "",
        ),
        "dims": dims,
        "cut_length_m": round(mark.cut_length_m, 3),
        "quantity": mark.quantity,
        "elements": list(mark.element_ids),
        "source_refs": list(mark.source_refs),
        "cad_handles": list(mark.cad_handles),
        "locations_xy": [[x, y] for x, y in mark.locations_xy],
        "notes": mark.notes,
        "weights": {
            "calculated_kg": round(mark.total_weight_kg, 2),
            "declared_kg": (
                round(mark.declared_weight_kg, 2)
                if mark.declared_weight_kg is not None
                else None
            ),
            "source_file_kg": schedule.source_file_weight_kg,
        },
        "link_ok": bool(entry.link_ok) if entry else False,
        "link_status": "ok" if entry and entry.link_ok else "orphan",
    }
