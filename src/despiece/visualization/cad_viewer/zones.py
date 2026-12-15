"""Zonas de encuadre: agrupa la geometría por proximidad.

Un DWG real suele traer varias plantas, cortes y detalles en un mismo
espacio modelo. El encuadre «todo» las muestra juntas y queda ilegible.
Aquí se agrupan por densidad (rejilla + componentes conexas) para ofrecer
«Fit a zona» sin interpretar nada del dibujo: una zona es solo un conjunto
de entidades próximas, no «una planta» ni «un eje». El nombre es genérico.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass

from despiece.models.drawing import DrawingEntity, DrawingSnapshot
from despiece.visualization.cad_viewer.camera import (
    _GEOMETRY,
    _MARKERS,
    _NEAR_MARGIN,
    Camera,
    _inside,
    fit_bbox,
)

GRID = 64  # celdas por lado sobre el bbox total
DILATE = 1  # celdas vacías (hasta 2 seguidas) que aún se consideran «juntas»
MIN_ENTITIES = 5
MIN_SHARE = 0.01  # una zona con menos del 1 % de la geometría no se ofrece
MAX_ZONES = 12


@dataclass(frozen=True)
class Zone:
    id: str
    label: str
    bbox: tuple[float, float, float, float]
    entities: int
    share: float

def zone_camera(
    drawing: DrawingSnapshot,
    zone: Zone,
    *,
    layers_on: dict[str, bool] | None = None,
) -> Camera:
    """Cámara de una zona: su geometría más bloques, textos y rellenos cercanos."""
    margin = max(zone.bbox[2] - zone.bbox[0], zone.bbox[3] - zone.bbox[1], 1e-6) * _NEAR_MARGIN
    min_x, min_y, max_x, max_y = zone.bbox
    for ent in drawing.entities:
        if ent.kind not in _MARKERS or not ent.points:
            continue
        if layers_on is not None and not layers_on.get(ent.layer, True):
            continue
        x, y = float(ent.points[0][0]), float(ent.points[0][1])
        if _inside(x, y, zone.bbox, margin):
            min_x, min_y = min(min_x, x), min(min_y, y)
            max_x, max_y = max(max_x, x), max(max_y, y)
    return Camera(min_x, min_y, max_x, max_y)


def _entity_box(ent: DrawingEntity) -> tuple[float, float, float, float] | None:
    if not ent.points:
        return None
    xs = [float(p[0]) for p in ent.points]
    ys = [float(p[1]) for p in ent.points]
    radius = (ent.attributes or {}).get("radius")
    if radius is not None:
        r = float(radius)
        xs.extend([xs[0] - r, xs[0] + r])
        ys.extend([ys[0] - r, ys[0] + r])
    return min(xs), min(ys), max(xs), max(ys)


def _where(fx: float, fy: float) -> str:
    """Ubicación aproximada en el espacio modelo (fx, fy en 0–1, Y hacia arriba)."""
    col = "izquierda" if fx < 1 / 3 else ("derecha" if fx > 2 / 3 else "centro")
    row = "abajo" if fy < 1 / 3 else ("arriba" if fy > 2 / 3 else "medio")
    return f"{row} {col}"


def fit_zones(
    drawing: DrawingSnapshot,
    *,
    layers_on: dict[str, bool] | None = None,
) -> list[Zone]:
    """Zonas de geometría visible, de mayor a menor. Vacío si no hay cuántas."""
    boxes: list[tuple[float, float, float, float]] = []
    for ent in drawing.entities:
        if ent.kind not in _GEOMETRY:
            continue
        if layers_on is not None and not layers_on.get(ent.layer, True):
            continue
        box = _entity_box(ent)
        if box is not None:
            boxes.append(box)
    if len(boxes) < MIN_ENTITIES:
        return []

    min_x = min(b[0] for b in boxes)
    min_y = min(b[1] for b in boxes)
    max_x = max(b[2] for b in boxes)
    max_y = max(b[3] for b in boxes)
    span_x = max(max_x - min_x, 1e-6)
    span_y = max(max_y - min_y, 1e-6)

    def cell(x: float, y: float) -> tuple[int, int]:
        cx = min(GRID - 1, int((x - min_x) / span_x * GRID))
        cy = min(GRID - 1, int((y - min_y) / span_y * GRID))
        return cx, cy

    # Cada entidad ocupa la celda de su centro: una línea larga no une zonas.
    owner: dict[tuple[int, int], list[int]] = {}
    for idx, b in enumerate(boxes):
        owner.setdefault(cell((b[0] + b[2]) / 2, (b[1] + b[3]) / 2), []).append(idx)

    occupied = set(owner)
    grown: set[tuple[int, int]] = set()
    for cx, cy in occupied:
        for dx in range(-DILATE, DILATE + 1):
            for dy in range(-DILATE, DILATE + 1):
                grown.add((cx + dx, cy + dy))

    seen: set[tuple[int, int]] = set()
    groups: list[list[int]] = []
    for start in sorted(grown):
        if start in seen:
            continue
        seen.add(start)
        queue = deque([start])
        members: list[int] = []
        while queue:
            cx, cy = queue.popleft()
            members.extend(owner.get((cx, cy), []))
            for dx in (-1, 0, 1):
                for dy in (-1, 0, 1):
                    nxt = (cx + dx, cy + dy)
                    if nxt in grown and nxt not in seen:
                        seen.add(nxt)
                        queue.append(nxt)
        if members:
            groups.append(members)

    total = len(boxes)
    groups = [g for g in groups if len(g) >= max(MIN_ENTITIES, MIN_SHARE * total)]
    groups.sort(key=len, reverse=True)
    zones: list[Zone] = []
    for number, members in enumerate(groups[:MAX_ZONES], start=1):
        member_boxes = [boxes[i] for i in members]
        bbox = (
            min(b[0] for b in member_boxes),
            min(b[1] for b in member_boxes),
            max(b[2] for b in member_boxes),
            max(b[3] for b in member_boxes),
        )
        where = _where(
            ((bbox[0] + bbox[2]) / 2 - min_x) / span_x,
            ((bbox[1] + bbox[3]) / 2 - min_y) / span_y,
        )
        zones.append(
            Zone(
                id=f"z{number}",
                label=f"Zona {number} · {where}",
                bbox=bbox,
                entities=len(members),
                share=len(members) / total,
            )
        )
    return zones


# La vista inicial salta a la zona principal solo si es claramente el dibujo y
# el resto del espacio modelo es mucho mayor que ella.
_MAIN_SHARE = 0.80
_MAIN_AREA = 0.40


def _area(cam: Camera) -> float:
    return cam.width * cam.height


def build_fit(
    drawing: DrawingSnapshot,
    *,
    layers_on: dict[str, bool] | None = None,
) -> tuple[Camera, dict]:
    """Cámara inicial y opciones de encuadre (`all`, `visible`, zonas).

    Nunca oculta nada sin decirlo: si arranca en una zona, `note` lo explica y
    `all` sigue disponible.
    """
    all_cam = fit_bbox(drawing)
    visible_cam = fit_bbox(drawing, layers_on=layers_on)
    zones = fit_zones(drawing, layers_on=layers_on)
    cams = {z.id: zone_camera(drawing, z, layers_on=layers_on) for z in zones}

    initial = "visible"
    note = ""
    if zones:
        main = zones[0]
        ratio = _area(cams[main.id]) / max(_area(visible_cam), 1e-9)
        if main.share >= _MAIN_SHARE and ratio <= _MAIN_AREA:
            initial = main.id
            note = (
                f"Vista inicial: {main.label} ({main.share:.0%} de la geometría). "
                "«Todo el plano» muestra el resto."
            )
    layers_hidden = layers_on is not None and any(not v for v in layers_on.values())
    payload = {
        "all": all_cam.view_box(),
        "visible": visible_cam.view_box(),
        "layers_hidden": layers_hidden,
        "initial": initial,
        "note": note,
        "zones": [
            {
                "id": z.id,
                "label": z.label,
                "view_box": cams[z.id].view_box(),
                "entities": z.entities,
                "share": round(z.share, 4),
            }
            for z in zones
        ],
    }
    start = visible_cam if initial == "visible" else cams[initial]
    return start, payload

