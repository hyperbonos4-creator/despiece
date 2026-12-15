"""Resolución tolerante: link_id / mark comercial / handle / xy."""

from __future__ import annotations

from despiece.visualization.linking.index import XY_TOL_DEFAULT, LinkIndex, MarkLink


def primary_handle(entry: MarkLink | None) -> str | None:
    if entry is None or not entry.handles:
        return None
    return entry.handles[0]


def resolve_from_handle(index: LinkIndex, handle: str) -> list[str]:
    """link_ids asociados a un handle CAD."""
    key = (handle or "").strip()
    if not key:
        return []
    return list(index.by_handle.get(key, []))


def _index_tol(index: LinkIndex, tol: float | None) -> float:
    if tol is not None:
        return tol
    return float(getattr(index, "xy_tol", XY_TOL_DEFAULT))


def resolve_from_xy(
    index: LinkIndex,
    xy: tuple[float, float],
    *,
    mark_hint: str | None = None,
    tol: float | None = None,
) -> list[str]:
    """Fallback espacial → lista de link_ids."""
    tol = _index_tol(index, tol)
    x, y = float(xy[0]), float(xy[1])
    hits: list[str] = []
    for link_id, entry in index.by_mark.items():
        for px, py in entry.points:
            if abs(px - x) <= tol and abs(py - y) <= tol:
                hits.append(link_id)
                break
    if mark_hint:
        prioritized = [
            lid
            for lid in hits
            if index.by_mark[lid].mark == mark_hint or lid == mark_hint
        ]
        if prioritized:
            return prioritized + [m for m in hits if m not in prioritized]
    return hits


def _resolve_mark_key(index: LinkIndex, key: str) -> list[str]:
    """Acepta link_id exacto o marca comercial (puede ser ambigua)."""
    if key in index.by_mark:
        return [key]
    return list(index.by_commercial_mark.get(key, []))


def resolve_selection(
    index: LinkIndex,
    *,
    mark: str | None = None,
    handle: str | None = None,
    xy: tuple[float, float] | None = None,
) -> dict:
    """
    Resuelve focus. `mark` puede ser link_id o marca comercial.

    Ambigüedad → lista; no auto-merge.
    """
    link_ids: list[str] = []
    resolved_handle = (handle or "").strip() or None
    ambiguous = False
    commercial: str | None = None

    if mark:
        link_ids = _resolve_mark_key(index, mark)
        if len(link_ids) > 1 and xy is not None:
            link_ids = _narrow_by_xy(index, link_ids, xy)
        if len(link_ids) > 1:
            ambiguous = True
        if link_ids and not resolved_handle:
            resolved_handle = primary_handle(index.by_mark.get(link_ids[0]))
    elif resolved_handle:
        link_ids = resolve_from_handle(index, resolved_handle)
        # XY reduce candidatos antes de declarar ambigüedad
        if len(link_ids) > 1 and xy is not None:
            link_ids = _narrow_by_xy(index, link_ids, xy)
        if len(link_ids) > 1:
            ambiguous = True
        elif not link_ids and xy is not None:
            link_ids = resolve_from_xy(index, xy)
            if len(link_ids) > 1:
                ambiguous = True
    elif xy is not None:
        link_ids = resolve_from_xy(index, xy)
        if len(link_ids) > 1:
            ambiguous = True
        if link_ids and not resolved_handle:
            resolved_handle = primary_handle(index.by_mark.get(link_ids[0]))

    # Sin elección inequívoca no promover un link_id «primario» silencioso
    primary = None if ambiguous else (link_ids[0] if len(link_ids) == 1 else None)

    if primary and primary in index.by_mark:
        commercial = index.by_mark[primary].mark

    return {
        "link_id": primary,
        "mark": commercial,
        "marks": link_ids,  # link_ids (nombre histórico del campo)
        "handle": resolved_handle,
        "ambiguous": ambiguous,
    }


def _narrow_by_xy(
    index: LinkIndex,
    link_ids: list[str],
    xy: tuple[float, float],
    *,
    tol: float | None = None,
) -> list[str]:
    """Filtra candidatos cuyos points están cerca de xy; si ninguno, conserva lista."""
    tol = _index_tol(index, tol)
    x, y = float(xy[0]), float(xy[1])
    narrowed: list[str] = []
    for lid in link_ids:
        entry = index.by_mark.get(lid)
        if entry is None:
            continue
        if any(abs(px - x) <= tol and abs(py - y) <= tol for px, py in entry.points):
            narrowed.append(lid)
    return narrowed if narrowed else list(link_ids)
