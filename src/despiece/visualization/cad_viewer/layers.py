"""Visibilidad y estilos por capa."""

from __future__ import annotations

from despiece.models.drawing import DrawingSnapshot


def layer_visibility(
    drawing: DrawingSnapshot,
    overrides: dict[str, bool] | None = None,
) -> dict[str, bool]:
    """Mapa capa → visible (respeta DrawingLayer.on + overrides)."""
    base = {layer.name: layer.on for layer in drawing.layers}
    if not base:
        base = {e.layer: True for e in drawing.entities}
    if overrides:
        for name, on in overrides.items():
            base[name] = bool(on)
    return base


def layer_payload(drawing: DrawingSnapshot, visibility: dict[str, bool]) -> list[dict]:
    counts: dict[str, int] = {}
    for ent in drawing.entities:
        counts[ent.layer] = counts.get(ent.layer, 0) + 1
    names = sorted(set(visibility) | set(counts) | {L.name for L in drawing.layers})
    out = []
    for name in names:
        meta = next((L for L in drawing.layers if L.name == name), None)
        out.append(
            {
                "name": name,
                "on": visibility.get(name, True),
                "color": meta.color if meta else None,
                "entity_count": counts.get(name, meta.entity_count if meta else 0),
            }
        )
    return out
