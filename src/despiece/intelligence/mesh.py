"""Utilidades compartidas para mallas de losa/zapata."""

from __future__ import annotations

import math

from despiece.geometry.figures_factory import straight
from despiece.intelligence.annotations import ParsedBars
from despiece.models.bar import BarInstance


def mesh_bar_count(span_m: float, spacing_m: float) -> int:
    """Cantidad de barras transversales a `span`: floor(span/sep)+1."""
    if spacing_m <= 0:
        return 0
    return max(int(math.floor(span_m / spacing_m + 1e-9)) + 1, 2)


def bars_from_mesh_layer(
    group: ParsedBars,
    *,
    length_m: float,
    width_m: float,
    element_id: str,
    element_type: str,
    role: str,
    both_ways: bool,
    source_refs: list[str],
    hooks: str = "none",
) -> list[BarInstance]:
    """
    Genera barras de malla.

    `both_ways` debe ser explícito del caller. No se fuerza a True por rol.
    role=="ambos" también activa dos direcciones.
    """
    spacing = group.spacing_m or 0.20
    out: list[BarInstance] = []
    two_way = bool(both_ways) or role == "ambos"

    qty_x = group.quantity if (group.quantity and not two_way) else mesh_bar_count(width_m, spacing)
    out.append(
        BarInstance(
            diameter_code=group.diameter_code,
            figure=straight(length_m, hooks=hooks),
            quantity=qty_x,
            element_id=element_id,
            element_type=element_type,
            source_ref=";".join(source_refs) or group.raw,
            notes=f"{role or 'malla'} dir-X @{spacing * 100:.0f}cm",
        )
    )

    if two_way:
        qty_y = mesh_bar_count(length_m, spacing)
        out.append(
            BarInstance(
                diameter_code=group.diameter_code,
                figure=straight(width_m, hooks=hooks),
                quantity=qty_y,
                element_id=element_id,
                element_type=element_type,
                source_ref=";".join(source_refs) or group.raw,
                notes=f"{role or 'malla'} dir-Y @{spacing * 100:.0f}cm",
            )
        )
    return out
