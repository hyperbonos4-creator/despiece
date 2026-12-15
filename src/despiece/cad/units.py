"""Normalización central de longitudes CAD a milímetros.

Las coordenadas del plano se conservan en la unidad del archivo. Toda longitud
o distancia que se interprete pasa por este módulo: se multiplica por el factor
registrado y se compara en milímetros.

No se inventa un factor. Un archivo sin unidades, con unidades desconocidas o
con una pista que contradice el registro queda sin conversión.
"""

from __future__ import annotations

from despiece.models.drawing import DrawingSnapshot, UnitScale

# Banda de luz de viga/columna y radio de asociación, en milímetros.
SPAN_MIN_MM = 2000.0
SPAN_MAX_MM = 15000.0
ASSOCIATION_RADIUS_MM = 5000.0
LENGTH_TOLERANCE_MM = 1.0
# Contacto real: el extremo de un líder toca el trazo, o dos trazos se pisan.
# No sustituye al radio de búsqueda y no se usa para acortar esa búsqueda.
GEOMETRY_CONTACT_MM = 50.0
# El otro extremo del líder llega a la anotación. Tampoco es el radio de 5 m.
LEADER_LANDING_TOLERANCE_MM = 250.0
# Ventana histórica de coincidencia de coordenadas, expresada en milímetros.
LINK_XY_TOLERANCE_MM = 0.001

# $INSUNITS → (nombre, milímetros por unidad de dibujo).
# Solo códigos con definición fija. El 0 (sin unidades) no tiene factor.
_INSUNITS: dict[int, tuple[str, float]] = {
    1: ("inches", 25.4),
    2: ("feet", 304.8),
    3: ("miles", 1_609_344.0),
    4: ("mm", 1.0),
    5: ("cm", 10.0),
    6: ("m", 1000.0),
    7: ("km", 1_000_000.0),
    8: ("microinches", 25.4e-6),
    9: ("mils", 0.0254),
    10: ("yards", 914.4),
    11: ("angstroms", 1e-7),
    12: ("nanometers", 1e-6),
    13: ("microns", 0.001),
    14: ("decimeters", 100.0),
    15: ("decameters", 10_000.0),
    16: ("hectometers", 100_000.0),
    17: ("gigameters", 1e12),
    18: ("astronomical_units", 149_597_870_700_000.0),
    19: ("light_years", 9.4607304725808e18),
    20: ("parsecs", 3.085677581491367e19),
    21: ("us_survey_feet", (1200.0 / 3937.0) * 1000.0),
    22: ("us_survey_inches", (1200.0 / 3937.0) * 1000.0 / 12.0),
    23: ("us_survey_yards", (1200.0 / 3937.0) * 1000.0 * 3.0),
    24: ("us_survey_miles", (1200.0 / 3937.0) * 1000.0 * 5280.0),
}

_HINT_TO_CODE = {
    "inches": 1,
    "feet": 2,
    "mm": 4,
    "cm": 5,
    "m": 6,
}

# units_hint que el importador ya escribía y que nombran una unidad fiable.
_HINT_NAMES = {
    "inches": "inches",
    "feet": "feet",
    "mm": "mm",
    "cm": "cm",
    "m": "m",
}


def units_hint_for(insunits: int) -> str:
    """Texto de units_hint que el importador ya publicaba."""
    return {
        0: "unitless",
        1: "inches",
        2: "feet",
        4: "mm",
        5: "cm",
        6: "m",
    }.get(insunits, f"insunits:{insunits}")


def scale_from_insunits(insunits: int | None, *, source: str = "$INSUNITS") -> UnitScale:
    """Registro de unidad a partir del código $INSUNITS. Sin factor inventado."""
    if insunits is None:
        return UnitScale(
            original_unit="unknown",
            factor_to_mm=None,
            source="absent",
            reliable=False,
            insunits=None,
        )
    if insunits == 0:
        return UnitScale(
            original_unit="unitless",
            factor_to_mm=None,
            source=source,
            reliable=False,
            insunits=0,
        )
    known = _INSUNITS.get(insunits)
    if known is None:
        return UnitScale(
            original_unit=f"insunits:{insunits}",
            factor_to_mm=None,
            source=source,
            reliable=False,
            insunits=insunits,
        )
    name, factor = known
    return UnitScale(
        original_unit=name,
        factor_to_mm=factor,
        source=source,
        reliable=True,
        insunits=insunits,
    )


def scale_from_hint(units_hint: str | None) -> UnitScale:
    """Deriva el registro desde units_hint cuando el snapshot no trae unit_scale."""
    hint = (units_hint or "").strip()
    if not hint or hint == "unknown":
        return UnitScale(
            original_unit="unknown",
            factor_to_mm=None,
            source="absent",
            reliable=False,
            insunits=None,
        )
    if hint == "unitless":
        return UnitScale(
            original_unit="unitless",
            factor_to_mm=None,
            source="units_hint",
            reliable=False,
            insunits=0,
        )
    if hint in _HINT_NAMES:
        code = _HINT_TO_CODE[hint]
        scale = scale_from_insunits(code, source="units_hint")
        return scale
    if hint.startswith("insunits:"):
        raw = hint.split(":", 1)[1]
        try:
            code = int(raw)
        except ValueError:
            return UnitScale(
                original_unit=hint,
                factor_to_mm=None,
                source="units_hint",
                reliable=False,
                insunits=None,
            )
        return scale_from_insunits(code, source="units_hint")
    return UnitScale(
        original_unit=hint,
        factor_to_mm=None,
        source="units_hint",
        reliable=False,
        insunits=None,
    )


def _unreliable(scale: UnitScale, *, source: str | None = None) -> UnitScale:
    return scale.model_copy(
        update={
            "factor_to_mm": None,
            "reliable": False,
            "source": source or scale.source,
        }
    )


def resolve_unit_scale(drawing: DrawingSnapshot) -> UnitScale:
    """Unidad efectiva del plano, comprobando units_hint contra el registro.

    Si el registro y la pista nombran factores distintos, o la pista dice que
    el archivo no tiene unidades, no se convierte.
    """
    stored = drawing.unit_scale
    hinted = scale_from_hint(drawing.units_hint)
    if stored is None:
        return hinted

    hint = (drawing.units_hint or "").strip()
    if stored.reliable and hint in {"unitless", "unknown", ""}:
        return _unreliable(stored)

    if (
        stored.reliable
        and hinted.reliable
        and stored.factor_to_mm is not None
        and hinted.factor_to_mm is not None
        and abs(stored.factor_to_mm - hinted.factor_to_mm) > 1e-9
    ):
        return _unreliable(stored)

    if stored.reliable and stored.factor_to_mm is None:
        return _unreliable(stored)

    if stored.reliable and stored.factor_to_mm is not None and stored.factor_to_mm <= 0:
        return _unreliable(stored)

    return stored


def to_mm(value: float, scale: UnitScale) -> float | None:
    """Convierte una magnitud del dibujo a milímetros. None si no hay factor fiable."""
    if not scale.reliable or scale.factor_to_mm is None:
        return None
    return float(value) * float(scale.factor_to_mm)


def mm_to_drawing(millimeters: float, scale: UnitScale) -> float | None:
    """Expresa una distancia en milímetros en la unidad del dibujo."""
    if not scale.reliable or scale.factor_to_mm is None or scale.factor_to_mm == 0:
        return None
    return float(millimeters) / float(scale.factor_to_mm)


def text_length_to_mm(value: float, unit: str) -> float | None:
    """Longitud cuyo texto declara la unidad (m, cm, mm). Independiente del archivo."""
    token = (unit or "").strip().lower()
    if token == "m":
        return float(value) * 1000.0
    if token == "cm":
        return float(value) * 10.0
    if token == "mm":
        return float(value)
    return None


def normalize_point(
    point: tuple[float, float, float], scale: UnitScale
) -> tuple[float, float, float] | None:
    if not scale.reliable or scale.factor_to_mm is None:
        return None
    factor = float(scale.factor_to_mm)
    return (float(point[0]) * factor, float(point[1]) * factor, float(point[2]) * factor)


def normalized_geometry(drawing: DrawingSnapshot) -> list[dict] | None:
    """Geometría de líneas y polilíneas en milímetros. None si la unidad no es fiable."""
    scale = resolve_unit_scale(drawing)
    if not scale.reliable or scale.factor_to_mm is None:
        return None
    out: list[dict] = []
    for entity in drawing.entities:
        if entity.kind not in {"line", "polyline"} or not entity.points:
            continue
        points = []
        for point in entity.points:
            converted = normalize_point(point, scale)
            if converted is None:
                return None
            points.append(converted)
        item: dict = {
            "kind": entity.kind,
            "layer": entity.layer,
            "points": points,
        }
        if entity.kind == "line" and "length" in entity.attributes:
            length_mm = to_mm(float(entity.attributes["length"]), scale)
            item["length_mm"] = length_mm
        if entity.kind == "polyline" and len(points) >= 2:
            xs = [p[0] for p in points]
            ys = [p[1] for p in points]
            item["span_mm"] = max(max(xs) - min(xs), max(ys) - min(ys))
        out.append(item)
    return out


def attach_normalized_lengths(entities: list, scale: UnitScale) -> None:
    """Anota length_mm / measurement_mm / radius_mm sin cambiar la magnitud original."""
    for entity in entities:
        attrs = entity.attributes
        if "length" in attrs:
            converted = to_mm(float(attrs["length"]), scale)
            if converted is not None:
                attrs["length_mm"] = converted
        if "measurement" in attrs:
            converted = to_mm(float(attrs["measurement"]), scale)
            if converted is not None:
                attrs["measurement_mm"] = converted
        if "radius" in attrs:
            converted = to_mm(float(attrs["radius"]), scale)
            if converted is not None:
                attrs["radius_mm"] = converted


def link_xy_tolerance(drawing: DrawingSnapshot | None, fallback: float) -> float:
    """Tolerancia de coincidencia xy, en unidades del dibujo.

    Con unidad fiable, la ventana es LINK_XY_TOLERANCE_MM convertida al archivo.
    Sin unidad fiable se conserva la ventana histórica: ambos puntos están en
    el mismo sistema de coordenadas y no se interpreta una longitud.
    """
    if drawing is None:
        return fallback
    scale = resolve_unit_scale(drawing)
    converted = mm_to_drawing(LINK_XY_TOLERANCE_MM, scale)
    if converted is None:
        return fallback
    return converted
