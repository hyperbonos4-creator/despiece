"""Parser de anotaciones de refuerzo en textos de plano."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from despiece.models.diameters import resolve_diameter

# Zapatas / cimentación: Z-1, ZAP-3, ZAPATA 2, CIM-1
_FOOTING_RE = re.compile(
    r"\b(?:ZAPATA|ZAP|CIM(?:ENTACION|ENTACIÓN)?|Z)[-\s]?(\d+[A-Z]?)\b",
    re.IGNORECASE,
)

# Losas: LOSA L-1, LS-2, LOSA 3
_SLAB_RE = re.compile(
    r"\b(?:LOSA|LS|L)[-\s]?(\d+[A-Z]?)\b",
    re.IGNORECASE,
)

# Columnas: C-101, COL-12, COLUMNA 3
_COLUMN_RE = re.compile(
    r"\b(?:COLUMNA|COL|C)[-\s]?(\d+[A-Z]?)\b",
    re.IGNORECASE,
)

# Vigas: V-101, VG-12, VIGA 3, B-10
_BEAM_RE = re.compile(
    r"\b(?:VIGA|VIG|VG|V|B)[-\s]?(\d+[A-Z]?)\b",
    re.IGNORECASE,
)

# 4#5, 4 Ø #5, 4Ø5/8", #5, 1/2", 12mm
_DIAMETER_TOKEN = r"(?:#\s*\d{1,2}|\d+\s*/\s*\d+\s*\"?|\d+\s*mm|Ø\s*#?\s*\d{1,2})"

# Espesor de losa: e=15, e=0.15m
_THICKNESS_RE = re.compile(
    r"(?:e\s*=\s*|ESP(?:ESOR)?\s*=?\s*)(\d+(?:[.,]\d+)?)\s*(cm|mm|m)?",
    re.IGNORECASE,
)

# Cantidad solo si está escrita junto al diámetro (4#5, 4 #5).
# No toma el índice del elemento (Z-1), el espesor (e=15) ni la separación.
_EXPLICIT_QTY = r"(?<![\w.\-=])(\d+)\s*[x×]?\s*"

# Malla: #4 @20, 1/2" c/15. La separación no es cantidad.
_MESH_RE = re.compile(
    rf"(?:{_EXPLICIT_QTY})?(?:Ø\s*)?({_DIAMETER_TOKEN})\s*(?:@|c\/|cada)\s*"
    rf"(\d+(?:[.,]\d+)?)\s*(cm|mm|m)?",
    re.IGNORECASE,
)

_BOTH_WAYS_RE = re.compile(r"\b(AMBOS\s+SENTIDOS|AMBOS|2\s*DIR(?:ECCIONES)?)\b", re.IGNORECASE)

# 30x40, 0.30x0.40, 250x250 mm, 1200x1200x300 mm.
# La unidad, si está escrita, manda. El tramo no se vuelve a leer como barras.
# No se empieza a mitad de un decimal (2.50 no deja el "50" suelto).
_SECTION_RE = re.compile(
    r"(?<![\d.,])(\d+(?:[.,]\d+)?)\s*[x×]\s*(\d+(?:[.,]\d+)?)"
    r"(?:\s*[x×]\s*(\d+(?:[.,]\d+)?))?"
    r"\s*(mm|cm|m)?\b",
    re.IGNORECASE,
)

# Notas de detalle: la marca y el Ø están escritos, no se infieren de la sección.
_LONG_NOTE_RE = re.compile(
    r"(\d+)\s+barras?\s+longitudinales?\s+(M\d+)\s+Ø\s*(\d{1,2})\b",
    re.IGNORECASE,
)
_STIRRUP_NOTE_RE = re.compile(
    r"\bestribos?\s+(M\d+)\s+Ø\s*(\d{1,2})\s*(?:@|c\/)\s*"
    r"(\d+(?:[.,]\d+)?)\s*(mm|cm|m)?",
    re.IGNORECASE,
)
_GRID_NOTE_RE = re.compile(
    r"\bparrilla\s+(inferior|superior)?\s*(M\d+)\s+Ø\s*(\d{1,2})\s*[-–]\s*"
    r"(\d+)\s+barras?\s+por\s+direcci[oó]n",
    re.IGNORECASE,
)

# L=5.80 / H=2.80 / longitud / luz / altura
_LENGTH_RE = re.compile(
    r"(?:L\s*=\s*|H\s*=\s*|LONG(?:ITUD)?\s*=?\s*|ALTURA\s*=?\s*|LUZ\s*=?\s*)"
    r"(\d+(?:[.,]\d+)?)\s*(m|cm|mm)?",
    re.IGNORECASE,
)

_BAR_GROUP_RE = re.compile(
    rf"(?:{_EXPLICIT_QTY})?(?:Ø\s*)?({_DIAMETER_TOKEN})",
    re.IGNORECASE,
)

_STIRRUP_RE = re.compile(
    rf"(?:ESTRIBOS?|EST\.?|ESTR\.?)\s*(?:Ø\s*)?({_DIAMETER_TOKEN})"
    rf"(?:\s*(?:@|c\/|cada|e\s*=\s*)\s*(\d+(?:[.,]\d+)?)\s*(cm|mm|m)?)?",
    re.IGNORECASE,
)

_SPACING_ONLY_RE = re.compile(
    r"(?:@|c\/|cada)\s*(\d+(?:[.,]\d+)?)\s*(cm|mm|m)?",
    re.IGNORECASE,
)

_INF_RE = re.compile(r"\b(INF(?:ERIOR(?:ES)?)?|BOTTOM|BOT)\b", re.IGNORECASE)
_SUP_RE = re.compile(r"\b(SUP(?:ERIOR(?:ES)?)?|TOP)\b", re.IGNORECASE)


@dataclass
class ParsedBars:
    diameter_code: str
    quantity: int | None = None
    role: str = ""  # inferior | superior | lateral | longitudinal | unknown
    spacing_m: float | None = None  # para mallas #4 @20
    raw: str = ""
    mark: str = ""
    per_direction: bool = False


@dataclass
class ParsedStirrups:
    diameter_code: str
    spacing_m: float | None = None
    raw: str = ""
    mark: str = ""


@dataclass
class ParsedAnnotation:
    raw: str
    element_id: str | None = None
    element_type: str = "viga"
    width_m: float | None = None
    height_m: float | None = None
    length_m: float | None = None
    thickness_m: float | None = None
    both_ways: bool = False
    bottom_bars: list[ParsedBars] = field(default_factory=list)
    top_bars: list[ParsedBars] = field(default_factory=list)
    other_bars: list[ParsedBars] = field(default_factory=list)
    stirrups: ParsedStirrups | None = None
    confidence_hints: list[str] = field(default_factory=list)

    @property
    def is_structural_like(self) -> bool:
        return bool(self.element_id) or bool(
            self.bottom_bars or self.top_bars or self.other_bars or self.stirrups
        )

    @property
    def is_beam_like(self) -> bool:
        return self.is_structural_like and self.element_type == "viga"

    @property
    def is_column_like(self) -> bool:
        return self.element_type == "columna" and self.is_structural_like


def parse_annotation(text: str) -> ParsedAnnotation:
    """
    Interpreta un texto típico de plano estructural.

    Ejemplos soportados:
    - V-101 30x40 #5 inf / #4 sup Estribos #3 @20
    - C-101 40x40 8#5 Estribos #3 @20 H=2.80
    - LOSA L-1 5.00x4.00 e=15 #4 @20 inf / #3 @25 sup
    - Z-1 2.50x2.50 #6 @15 ambos sentidos
    """
    raw = _normalize(text)
    result = ParsedAnnotation(raw=text.strip())
    result.both_ways = bool(_BOTH_WAYS_RE.search(raw))

    _assign_element_id(raw, result)

    masked = raw
    section = _SECTION_RE.search(raw)
    if section:
        a = _to_float(section.group(1))
        b = _to_float(section.group(2))
        unit = section.group(4)
        result.width_m = _section_to_m(a, unit, result.element_type, result.confidence_hints)
        result.height_m = _section_to_m(b, unit, result.element_type, result.confidence_hints)
        if section.group(3):
            result.thickness_m = _section_to_m(
                _to_float(section.group(3)),
                unit,
                result.element_type,
                result.confidence_hints,
            )
        masked = _blank(masked, section.span())

    thickness = _THICKNESS_RE.search(raw)
    if thickness:
        # e=15 sin unidad → cm; e=0.15 → m
        val = _to_float(thickness.group(1))
        unit = thickness.group(2)
        if unit:
            result.thickness_m = _to_meters(val, unit)
        elif val < 1:
            result.thickness_m = val
        else:
            result.thickness_m = val / 100.0
        masked = _blank(masked, thickness.span())

    length = _LENGTH_RE.search(raw)
    if length:
        # Evitar que L-1 de losa se confunda: el regex exige L= / H= / LONG...
        result.length_m = _to_meters(
            _to_float(length.group(1)),
            length.group(2),
            default_unit="m",
        )

    masked = _read_explicit_notes(masked, result)

    stirrup_match = _STIRRUP_RE.search(masked)
    stirrup_span: tuple[int, int] | None = None
    if stirrup_match:
        dia = _clean_diameter(stirrup_match.group(1))
        spacing = None
        if stirrup_match.group(2):
            spacing = _to_meters(_to_float(stirrup_match.group(2)), stirrup_match.group(3) or "cm")
        result.stirrups = ParsedStirrups(
            diameter_code=dia,
            spacing_m=spacing,
            raw=stirrup_match.group(0),
        )
        stirrup_span = stirrup_match.span()

    work = masked
    if stirrup_span:
        work = _blank(work, stirrup_span)

    # Primero mallas con separación (#4 @20); luego barras sueltas.
    consumed: list[tuple[int, int]] = []
    for match in _MESH_RE.finditer(work):
        qty = int(match.group(1)) if match.group(1) else None
        dia = _clean_diameter(match.group(2))
        spacing = _to_meters(_to_float(match.group(3)), match.group(4) or "cm")
        role = _nearest_role(work, match.start(), match.end())
        if result.both_ways and role == "unknown":
            role = "ambos"
        parsed = ParsedBars(
            diameter_code=dia,
            quantity=qty,
            role=role,
            spacing_m=spacing,
            raw=match.group(0),
        )
        _append_bar(result, parsed)
        consumed.append(match.span())

    def _overlaps(span: tuple[int, int]) -> bool:
        for a, b in consumed:
            if not (span[1] <= a or span[0] >= b):
                return True
        return False

    for match in _BAR_GROUP_RE.finditer(work):
        if _overlaps(match.span()):
            continue
        qty = int(match.group(1)) if match.group(1) else None
        dia = _clean_diameter(match.group(2))
        role = _nearest_role(work, match.start(), match.end())
        parsed = ParsedBars(diameter_code=dia, quantity=qty, role=role, raw=match.group(0))
        _append_bar(result, parsed)

    return result


def _assign_element_id(raw: str, result: ParsedAnnotation) -> None:
    footing = _FOOTING_RE.search(raw)
    slab = _SLAB_RE.search(raw)
    col = _COLUMN_RE.search(raw)
    beam = _BEAM_RE.search(raw)

    # Prioridad: zapata → losa → columna → viga
    if footing and not _looks_like_false_footing(footing.group(0), raw, footing.start()):
        result.element_type = "zapata"
        result.element_id = f"Z-{footing.group(1).upper()}"
        return

    if slab and not _looks_like_false_slab(slab.group(0), raw, slab.start()):
        result.element_type = "losa"
        prefix = "L"
        token = slab.group(0).upper().replace(" ", "")
        if token.startswith("LS"):
            prefix = "LS"
        elif token.startswith("LOSA"):
            prefix = "L"
        result.element_id = f"{prefix}-{slab.group(1).upper()}"
        return

    if col and (not beam or col.start() <= beam.start() or _is_column_token(col.group(0))):
        if not _looks_like_spacing_c(col.group(0), raw, col.start()):
            result.element_type = "columna"
            result.element_id = f"C-{col.group(1).upper()}"
            return

    if beam:
        prefix_match = re.match(r"[A-Z]+", beam.group(0).upper().replace(" ", ""))
        tag = "V"
        if prefix_match:
            token = prefix_match.group(0)
            if token.startswith("VG") or token.startswith("VIG"):
                tag = "V"
            elif token.startswith("B"):
                tag = "B"
            else:
                tag = token[0]
        result.element_type = "viga"
        result.element_id = f"{tag}-{beam.group(1).upper()}"


def _append_bar(result: ParsedAnnotation, parsed: ParsedBars) -> None:
    if parsed.role == "inferior":
        result.bottom_bars.append(parsed)
    elif parsed.role == "superior":
        result.top_bars.append(parsed)
    else:
        result.other_bars.append(parsed)


def _looks_like_false_footing(token: str, full: str, start: int) -> bool:
    # Evitar que una "Z" suelta sin número de zapata real... el regex ya exige dígitos.
    return False


def _looks_like_false_slab(token: str, full: str, start: int) -> bool:
    """Evita que L=5.80 o LONG se lean como losa."""
    t = token.upper().replace(" ", "")
    if t.startswith("LOSA") or t.startswith("LS"):
        return False
    # Token tipo L-1 / L 1: mirar el caracter tras L
    after_l = full[start + 1 : start + 2] if start + 1 < len(full) else ""
    if after_l in {"=", ":"}:
        return True
    # Si es solo "L" + número pero el contexto es LONGITUD
    window = full[max(0, start - 4) : start + 8].upper()
    if "LONG" in window or "LUZ" in window:
        return True
    return False

def _nearest_role(text: str, start: int, end: int) -> str:
    """Asigna inf/sup según la etiqueta de rol más cercana al grupo de barras."""
    inf_positions = [m.start() for m in _INF_RE.finditer(text)]
    sup_positions = [m.start() for m in _SUP_RE.finditer(text)]
    if not inf_positions and not sup_positions:
        return "unknown"

    mid = (start + end) / 2
    best_role = "unknown"
    best_dist = 40.0  # caracteres; más lejos = no asignar

    for pos in inf_positions:
        dist = abs(pos - mid)
        if dist < best_dist:
            best_dist = dist
            best_role = "inferior"
    for pos in sup_positions:
        dist = abs(pos - mid)
        if dist < best_dist:
            best_dist = dist
            best_role = "superior"
    return best_role


def _normalize(text: str) -> str:
    t = text.replace("×", "x").replace("–", "-").replace("—", "-")
    t = re.sub(r"\s+", " ", t).strip()
    return t


def _to_float(value: str) -> float:
    return float(value.replace(",", "."))


def _to_meters(value: float, unit: str | None, *, default_unit: str = "cm") -> float:
    u = (unit or default_unit).lower()
    if u == "m":
        return value
    if u == "mm":
        return value / 1000.0
    # cm (muy común en separaciones: @20, c/15)
    return value / 100.0


def _clean_diameter(token: str) -> str:
    raw = token.upper().replace(" ", "")
    had_diameter_sign = "Ø" in raw or "∅" in raw
    t = raw.replace("Ø", "").replace("∅", "").replace('"', "")
    if t.startswith("#"):
        return f"#{t.lstrip('#').lstrip()}"
    # 5/8 -> 5/8"
    if re.fullmatch(r"\d+/\d+", t):
        code = f'{t}"'
        resolve_diameter(code)
        return code
    if t.endswith("MM"):
        return t.lower()
    # Ø12 es diámetro en milímetros. No se reescribe como barra #12.
    if t.isdigit() and had_diameter_sign:
        return f"{int(t)}mm"
    if t.isdigit():
        return f"#{t}"
    return t


def _section_to_m(
    value: float,
    unit: str | None,
    element_type: str,
    hints: list[str],
) -> float:
    """Pasa una dimensión de sección a metros.

    Con unidad escrita se usa esa unidad. Sin unidad se conserva la lectura
    anterior: 30x40 como centímetros y 2.50x2.50 o 5.00x4.00 como metros.
    """
    if unit:
        return _to_meters(value, unit, default_unit="m")
    if element_type in {"losa", "zapata"}:
        if value > 30:
            hints.append("plan_dims_assumed_cm")
            return value / 100.0
        return value
    if value > 3:
        hints.append("section_assumed_cm")
        return value / 100.0
    return value


def _blank(text: str, span: tuple[int, int]) -> str:
    start, end = span
    return text[:start] + (" " * (end - start)) + text[end:]


def _read_explicit_notes(text: str, result: ParsedAnnotation) -> str:
    """Lee notas que ya dicen cantidad, marca y diámetro, y las tapa."""
    masked = text
    for match in _LONG_NOTE_RE.finditer(text):
        parsed = ParsedBars(
            diameter_code=_clean_diameter(f"Ø{match.group(3)}"),
            quantity=int(match.group(1)),
            role="longitudinal",
            raw=match.group(0),
            mark=match.group(2).upper(),
        )
        _append_bar(result, parsed)
        masked = _blank(masked, match.span())
    for match in _STIRRUP_NOTE_RE.finditer(text):
        spacing = _to_meters(_to_float(match.group(3)), match.group(4) or "cm")
        result.stirrups = ParsedStirrups(
            diameter_code=_clean_diameter(f"Ø{match.group(2)}"),
            spacing_m=spacing,
            raw=match.group(0),
            mark=match.group(1).upper(),
        )
        masked = _blank(masked, match.span())
    for match in _GRID_NOTE_RE.finditer(text):
        role = (match.group(1) or "inferior").lower()
        parsed = ParsedBars(
            diameter_code=_clean_diameter(f"Ø{match.group(3)}"),
            quantity=int(match.group(4)),
            role=role,
            raw=match.group(0),
            mark=match.group(2).upper(),
            per_direction=True,
        )
        _append_bar(result, parsed)
        result.both_ways = True
        result.confidence_hints.append("per_direction_from_text")
        masked = _blank(masked, match.span())
    return masked


def reinforcement_records(parsed: ParsedAnnotation) -> list[dict[str, object]]:
    """Lo que el texto dice del acero, sin convertir una sugerencia en barra."""
    records: list[dict[str, object]] = []
    groups = [
        ("longitudinal", parsed.other_bars),
        ("inferior", parsed.bottom_bars),
        ("superior", parsed.top_bars),
    ]
    for fallback, items in groups:
        for item in items:
            role = item.role if item.role not in {"", "unknown"} else fallback
            records.append(
                {
                    "mark": item.mark,
                    "quantity": item.quantity,
                    "diameter_code": item.diameter_code,
                    "role": role,
                    "spacing_m": item.spacing_m,
                    "per_direction": item.per_direction,
                    "source_text": item.raw,
                }
            )
    if parsed.stirrups is not None:
        records.append(
            {
                "mark": parsed.stirrups.mark,
                "quantity": None,
                "diameter_code": parsed.stirrups.diameter_code,
                "role": "estribo",
                "spacing_m": parsed.stirrups.spacing_m,
                "per_direction": False,
                "source_text": parsed.stirrups.raw,
            }
        )
    return records


def _is_column_token(token: str) -> bool:
    t = token.upper().replace(" ", "")
    return t.startswith("COL") or t.startswith("C-") or t.startswith("C")


def _looks_like_spacing_c(token: str, full: str, start: int) -> bool:
    """Evita confusiones tipo c/15 (separación) vs C-15 (columna)."""
    after = full[start + len(token) : start + len(token) + 2]
    if "/" in token or after.startswith("/"):
        return True
    return False
