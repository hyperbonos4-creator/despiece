"""Índices de linking mark ↔ handle ↔ xy ↔ element."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from despiece.cad.units import link_xy_tolerance
from despiece.models.drawing import DrawingSnapshot
from despiece.models.schedule import Schedule, effective_link_id

# Ventana histórica, en unidades del dibujo, cuando la unidad no es fiable
# o no hay plano. Con unidad fiable se convierte desde milímetros.
XY_TOL_DEFAULT = 1e-3


@dataclass
class MarkLink:
    """Entrada de linking; clave = link_id (único), mark = etiqueta comercial."""

    link_id: str
    mark: str
    handles: list[str] = field(default_factory=list)
    points: list[tuple[float, float]] = field(default_factory=list)
    element: str = ""
    row: dict[str, Any] = field(default_factory=dict)
    link_ok: bool = False


@dataclass
class LinkIndex:
    by_mark: dict[str, MarkLink]  # clave = link_id
    by_handle: dict[str, list[str]]  # handle → link_ids
    by_commercial_mark: dict[str, list[str]]  # mark comercial → link_ids
    orphans_cad: list[str]
    orphans_schedule: list[str]  # link_ids sin handle ni xy
    xy_tol: float = XY_TOL_DEFAULT

    def to_dict(self) -> dict[str, Any]:
        return {
            "by_mark": {
                lid: {
                    "link_id": entry.link_id,
                    "mark": entry.mark,
                    "handles": list(entry.handles),
                    "points": [[p[0], p[1]] for p in entry.points],
                    "element": entry.element,
                    "row": entry.row,
                    "link_ok": entry.link_ok,
                }
                for lid, entry in self.by_mark.items()
            },
            "by_handle": {h: list(ids) for h, ids in self.by_handle.items()},
            "by_commercial_mark": {
                m: list(ids) for m, ids in self.by_commercial_mark.items()
            },
            "orphans_cad": list(self.orphans_cad),
            "orphans_schedule": list(self.orphans_schedule),
        }


def _attr_mark(attribs: dict) -> str:
    for key in ("Bar_Mark", "Bar Mark", "Mark"):
        if attribs.get(key):
            return str(attribs[key]).strip()
    return ""


def _bbs_rows_from_drawing(drawing: DrawingSnapshot | None) -> dict[str, dict[str, Any]]:
    """
    Solo filas BBS reales: INSERT con atributo Bar_Mark / Mark no vacío.

    No basta con que el nombre del bloque contenga «BBS» (headers, bbsblk*, etc.).
    """
    out: dict[str, dict[str, Any]] = {}
    if drawing is None:
        return out
    for entity in drawing.entities:
        if entity.kind != "block_ref":
            continue
        attrs = entity.attributes or {}
        handle = str(attrs.get("handle") or "").strip()
        if not handle:
            continue
        attribs = attrs.get("attribs") or {}
        if not isinstance(attribs, dict):
            continue
        mark = _attr_mark(attribs)
        if not mark:
            # Sin marca de barra → no es fila de cartilla
            continue
        pt = None
        if entity.points:
            pt = (float(entity.points[0][0]), float(entity.points[0][1]))
        out[handle] = {
            "mark": mark,
            "point": pt,
            "entity_id": entity.id,
            "name": str(attrs.get("name") or ""),
        }
    return out


def _points_close(
    a: tuple[float, float],
    b: tuple[float, float],
    *,
    tol: float,
) -> bool:
    return abs(a[0] - b[0]) <= tol and abs(a[1] - b[1]) <= tol


def build_link_index(
    schedule: Schedule,
    drawing: DrawingSnapshot | None = None,
    *,
    xy_tol: float | None = None,
) -> LinkIndex:
    """
    Índices por link_id (único). Enriquece handles desde el plano vía:
    1) handle ya en BarMark
    2) Bar_Mark del INSERT == mark comercial (+ elemento si hay ambigüedad)
    3) proximidad xy cuando la cartilla tiene punto y el INSERT coincide
    """
    if xy_tol is None:
        xy_tol = link_xy_tolerance(drawing, XY_TOL_DEFAULT)

    by_mark: dict[str, MarkLink] = {}
    by_handle: dict[str, list[str]] = {}
    by_commercial: dict[str, list[str]] = {}

    for idx, mark in enumerate(schedule.marks, start=1):
        link_id = effective_link_id(mark, idx)
        if link_id in by_mark:
            raise ValueError(
                f"link_id efectivo duplicado en índice: {link_id!r} "
                f"(colisión entre filas; no se sobrescribe en silencio)"
            )
        handles = [h.strip() for h in mark.cad_handles if h and str(h).strip()]
        points = [(float(x), float(y)) for x, y in mark.locations_xy]
        element = mark.element_ids[0] if mark.element_ids else ""
        entry = MarkLink(
            link_id=link_id,
            mark=mark.mark,
            handles=handles,
            points=points,
            element=element,
            row=mark.to_schedule_dict(),
            link_ok=bool(handles or points),
        )
        by_mark[link_id] = entry
        by_commercial.setdefault(mark.mark, []).append(link_id)
        for handle in handles:
            by_handle.setdefault(handle, [])
            if link_id not in by_handle[handle]:
                by_handle[handle].append(link_id)

    cad_bbs = _bbs_rows_from_drawing(drawing)

    # Enriquecer: INSERT con Bar_Mark → asociar a link_id(s) de esa marca comercial
    for handle, meta in cad_bbs.items():
        commercial = meta["mark"]
        pt = meta.get("point")
        candidates = list(by_commercial.get(commercial, []))
        if not candidates:
            continue

        chosen: list[str] = []
        if len(candidates) == 1:
            chosen = candidates
        elif pt is not None:
            for lid in candidates:
                entry = by_mark[lid]
                if any(_points_close(pt, p, tol=xy_tol) for p in entry.points):
                    chosen.append(lid)
            if not chosen:
                # Sin xy en cartilla: no adivinar entre duplicados
                chosen = []
        # Si un solo candidato sin xy, ya se eligió arriba

        for lid in chosen:
            entry = by_mark[lid]
            if handle not in entry.handles:
                entry.handles.append(handle)
            if pt is not None and not any(
                _points_close(pt, p, tol=xy_tol) for p in entry.points
            ):
                entry.points.append(pt)
            entry.link_ok = True
            by_handle.setdefault(handle, [])
            if lid not in by_handle[handle]:
                by_handle[handle].append(lid)

    # Enriquecer: cartilla con xy pero sin handle ↔ INSERT cercano con mismo Bar_Mark
    for lid, entry in by_mark.items():
        if entry.handles:
            continue
        for handle, meta in cad_bbs.items():
            if meta["mark"] != entry.mark:
                continue
            pt = meta.get("point")
            if pt is None:
                continue
            if any(_points_close(pt, p, tol=xy_tol) for p in entry.points):
                entry.handles.append(handle)
                entry.link_ok = True
                by_handle.setdefault(handle, [])
                if lid not in by_handle[handle]:
                    by_handle[handle].append(lid)
                break

    orphans_schedule = [lid for lid, entry in by_mark.items() if not entry.link_ok]
    schedule_handles = set(by_handle)
    orphans_cad = sorted(h for h in cad_bbs if h not in schedule_handles)

    return LinkIndex(
        by_mark=by_mark,
        by_handle=by_handle,
        by_commercial_mark=by_commercial,
        orphans_cad=orphans_cad,
        orphans_schedule=orphans_schedule,
        xy_tol=xy_tol,
    )


def linked_mark_ratio(index: LinkIndex) -> float:
    """Fracción de filas (link_id) con handle o xy."""
    if not index.by_mark:
        return 0.0
    ok = sum(1 for e in index.by_mark.values() if e.link_ok)
    return ok / len(index.by_mark)
