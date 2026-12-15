"""Pan / zoom / fit bbox."""

from __future__ import annotations

from dataclasses import dataclass

from despiece.models.drawing import DrawingEntity, DrawingSnapshot


@dataclass
class Camera:
    min_x: float
    min_y: float
    max_x: float
    max_y: float
    padding: float = 0.05

    @property
    def width(self) -> float:
        return max(self.max_x - self.min_x, 1e-6)

    @property
    def height(self) -> float:
        return max(self.max_y - self.min_y, 1e-6)

    def view_box(self) -> str:
        pad_x = self.width * self.padding
        pad_y = self.height * self.padding
        # SVG Y crece hacia abajo: invertimos con un flip en el renderer
        return (
            f"{self.min_x - pad_x} {-(self.max_y + pad_y)} "
            f"{self.width + 2 * pad_x} {self.height + 2 * pad_y}"
        )


_GEOMETRY = frozenset({"line", "polyline", "circle", "arc"})
# Rellenos (solid/hatch) no mandan en el encuadre: un sombreado enorme no
# debe desplazar la planta. Entran solo si su primer vértice cae cerca.
_MARKERS = frozenset({"block_ref", "text", "mtext", "solid", "hatch"})
# Fracción del lado mayor de la geometría. Un bloque más lejos no mueve el Fit.
_NEAR_MARGIN = 0.10


def entities_bbox(entities: list[DrawingEntity]) -> tuple[float, float, float, float] | None:
    xs: list[float] = []
    ys: list[float] = []
    for ent in entities:
        for p in ent.points:
            xs.append(float(p[0]))
            ys.append(float(p[1]))
        radius = ent.attributes.get("radius") if ent.attributes else None
        if radius is not None and ent.points:
            r = float(radius)
            cx, cy = float(ent.points[0][0]), float(ent.points[0][1])
            xs.extend([cx - r, cx + r])
            ys.extend([cy - r, cy + r])
    if not xs:
        return None
    return min(xs), min(ys), max(xs), max(ys)


def _inside(x: float, y: float, box: tuple[float, float, float, float], margin: float) -> bool:
    min_x, min_y, max_x, max_y = box
    return (min_x - margin) <= x <= (max_x + margin) and (min_y - margin) <= y <= (max_y + margin)


def fit_bbox(
    drawing: DrawingSnapshot,
    *,
    layers_on: dict[str, bool] | None = None,
) -> Camera:
    """
    Encuadre de la geometría visible.

    Las inserciones de bloque y los textos solo entran si caen cerca de
    líneas, polilíneas, círculos o arcos. Un bloque aislado no desplaza
    la planta. Si el dibujo no tiene esa geometría, se usan todos los
    puntos (un plano hecho solo de bloques sigue encuadrándose entero).
    """
    geometry: list[DrawingEntity] = []
    markers: list[DrawingEntity] = []
    for ent in drawing.entities:
        if layers_on is not None and not layers_on.get(ent.layer, True):
            continue
        if ent.kind in _GEOMETRY:
            geometry.append(ent)
        elif ent.kind in _MARKERS:
            markers.append(ent)

    geo_box = entities_bbox(geometry)
    if geo_box is None:
        box = entities_bbox(markers)
        if box is None:
            return Camera(0.0, 0.0, 100.0, 100.0)
        return Camera(*box)

    span = max(geo_box[2] - geo_box[0], geo_box[3] - geo_box[1], 1e-6)
    margin = span * _NEAR_MARGIN
    near: list[DrawingEntity] = []
    for ent in markers:
        if not ent.points:
            continue
        x, y = float(ent.points[0][0]), float(ent.points[0][1])
        if _inside(x, y, geo_box, margin):
            near.append(ent)
    box = entities_bbox([*geometry, *near])
    if box is None:
        return Camera(*geo_box)
    return Camera(*box)
