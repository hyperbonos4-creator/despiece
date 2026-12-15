"""Resaltado de entidades / marcador xy."""

from __future__ import annotations

from typing import Any

from despiece.visualization.linking.index import LinkIndex
from despiece.visualization.selection.sync import SelectionState


def highlight_payload(
    index: LinkIndex,
    selection: SelectionState | None = None,
) -> dict[str, Any]:
    handles: list[str] = []
    points: list[list[float]] = []
    orphan_kind: str | None = None
    link_id = selection.link_id if selection else None
    handle = selection.handle if selection else None

    if link_id and link_id in index.by_mark:
        entry = index.by_mark[link_id]
        handles = list(entry.handles)
        if not handles:
            points = [[p[0], p[1]] for p in entry.points]
        if link_id in index.orphans_schedule:
            orphan_kind = "schedule"
    elif selection and selection.marks:
        # Ambigüedad: resaltar todos los handles de los candidatos
        for lid in selection.marks:
            entry = index.by_mark.get(lid)
            if not entry:
                continue
            handles.extend(h for h in entry.handles if h not in handles)
            if not entry.handles:
                points.extend([[p[0], p[1]] for p in entry.points])
    elif handle:
        handles = [handle]
        if handle in index.orphans_cad:
            orphan_kind = "cad"
        lids = index.by_handle.get(handle, [])
        if lids:
            entry = index.by_mark[lids[0]]
            if not handles:
                points = [[p[0], p[1]] for p in entry.points]

    return {
        "handles": handles,
        "points": points,
        "orphan_kind": orphan_kind,
        "link_id": link_id,
        "mark": selection.mark if selection else None,
        "handle": handle,
        "ambiguous": bool(selection.ambiguous) if selection else False,
    }
