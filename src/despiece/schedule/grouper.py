"""Agrupación de barras idénticas en marcas de despiece."""

from __future__ import annotations

from despiece.models.bar import BarInstance, BarMark


def _ordered_unique_handles(group: list[BarInstance]) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for bar in group:
        handle = (bar.cad_handle or "").strip()
        if handle and handle not in seen:
            seen.add(handle)
            out.append(handle)
    return out


def _ordered_unique_locations(group: list[BarInstance]) -> list[tuple[float, float]]:
    seen: set[tuple[float, float]] = set()
    out: list[tuple[float, float]] = []
    for bar in group:
        if bar.location_xy is None:
            continue
        xy = (float(bar.location_xy[0]), float(bar.location_xy[1]))
        if xy not in seen:
            seen.add(xy)
            out.append(xy)
    return out


def group_bars(bars: list[BarInstance], *, mark_prefix: str = "N") -> list[BarMark]:
    """
    Agrupa barras con la misma geometría, diámetro y longitud de corte.

    Ejemplo: 380 barras #6 de 2.90 m → una sola marca con quantity=380.
    Preserva cad_handles / locations_xy (unión ordenada, sin inventar).
    """
    buckets: dict[tuple, list[BarInstance]] = {}
    for bar in bars:
        key = bar.grouping_key()
        buckets.setdefault(key, []).append(bar)

    marks: list[BarMark] = []
    for index, (_key, group) in enumerate(buckets.items(), start=1):
        first = group[0]
        quantity = sum(b.quantity for b in group)
        element_ids = sorted({b.element_id for b in group if b.element_id})
        source_refs = sorted({b.source_ref for b in group if b.source_ref})
        notes = "; ".join(sorted({b.notes for b in group if b.notes}))
        mark_id = first.original_mark or f"{mark_prefix}{index}"
        declared_parts = [b.weight_cut_kg for b in group if b.weight_cut_kg is not None]
        declared_weight = sum(declared_parts) if declared_parts else None
        element_key = element_ids[0] if element_ids else ""
        link_id = f"{mark_id}::{element_key}::{index}"
        marks.append(
            BarMark(
                mark=mark_id,
                link_id=link_id,
                diameter_code=first.diameter_code,
                figure=first.figure,
                cut_length_m=first.resolved_cut_length_m(),
                quantity=quantity,
                element_ids=element_ids,
                source_refs=source_refs,
                cad_handles=_ordered_unique_handles(group),
                locations_xy=_ordered_unique_locations(group),
                notes=notes,
                declared_weight_kg=declared_weight,
            )
        )
    return marks
