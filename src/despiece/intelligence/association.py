"""Asociación de una nota de refuerzo con el título de su detalle.

La proximidad no prueba pertenencia. El orden de evidencia es:

1. Líder o bloque que une la nota con un único título.
2. Identificador estructural escrito en la nota y único en el plano.
3. La nota cae dentro del límite del detalle, o en la columna de texto
   medida en milímetros a partir de la altura del título.
4. Un texto cercano queda como candidato. No se asigna.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass

from despiece.cad.units import ASSOCIATION_RADIUS_MM, LEADER_LANDING_TOLERANCE_MM
from despiece.intelligence.annotations import ParsedAnnotation
from despiece.models.drawing import DrawingEntity, DrawingSnapshot, UnitScale

# La columna de un detalle se mide con la altura del título, ya en milímetros.
# 32 alturas cubren la nota de la zapata de la casa (1,50 m bajo un título de 55 mm)
# y dejan fuera una nota a varios metros.
DETAIL_HALF_WIDTH_TEXT_HEIGHTS = 3.0
DETAIL_DEPTH_TEXT_HEIGHTS = 32.0
DETAIL_UP_TEXT_HEIGHTS = 2.0

_ID_RE = re.compile(r"(?i)(?<![A-Za-z0-9])([CVZL])\s*-?\s*0*(\d{1,3})(?!\d)")


@dataclass
class _Host:
    entity: DrawingEntity
    parsed: ParsedAnnotation


def attach_detail_notes(
    notes: list[tuple[object, ParsedAnnotation]],
    drawing: DrawingSnapshot,
    record: UnitScale,
) -> tuple[
    set[str],
    dict[str, list[object]],
    dict[str, list[dict[str, str]]],
    list[dict[str, object]],
]:
    """Une notas huérfanas y devuelve lo absorbido, la evidencia y lo pendiente."""
    hosts = [_Host(item.entity, parsed) for item, parsed in notes if parsed.element_id]
    absorbed: set[str] = set()
    extras: dict[str, list[object]] = {}
    evidence: dict[str, list[dict[str, str]]] = {}
    pending: list[dict[str, object]] = []
    hosts = _fold_named_notes(notes, hosts, absorbed, extras, evidence)
    orphans = [
        (item, parsed)
        for item, parsed in notes
        if not parsed.element_id and _has_reinforcement(parsed)
    ]
    frames = _closed_frames(drawing)
    leaders = [
        entity
        for entity in drawing.entities
        if entity.kind == "leader" and len(entity.points) >= 2
    ]
    for item, parsed in orphans:
        entity = item.entity
        if not entity.points:
            pending.append(_pending(entity, "sin punto de inserción", [], "no_insert"))
            continue
        choice = _choose(entity, hosts, frames, leaders, record)
        if choice is None:
            pending.append(_pending(entity, *_fallback(entity, hosts, frames, record)))
            continue
        host, level, reason = choice
        _merge(host.parsed, parsed)
        extras.setdefault(host.entity.id, []).append(item)
        evidence.setdefault(host.entity.id, []).append(
            {
                "level": level,
                "reason": reason,
                "note_handle": str(entity.attributes.get("handle") or ""),
                "note_text": entity.text or "",
                "layer": entity.layer or "",
            }
        )
        absorbed.add(entity.id)
    return absorbed, extras, evidence, pending


def _fold_named_notes(notes, hosts, absorbed, extras, evidence):
    """Una nota que nombra un único título pasa a ese título y no crea otro elemento."""
    titles = [
        _Host(item.entity, parsed)
        for item, parsed in notes
        if parsed.element_id and not _has_reinforcement(parsed)
    ]
    named = [
        (item, parsed)
        for item, parsed in notes
        if parsed.element_id and _has_reinforcement(parsed)
    ]
    for item, parsed in named:
        key = _element_key(parsed.element_id)
        matches = [host for host in titles if _element_key(host.parsed.element_id) == key]
        if len(matches) != 1:
            continue
        target = matches[0]
        _merge(target.parsed, parsed)
        extras.setdefault(target.entity.id, []).append(item)
        evidence.setdefault(target.entity.id, []).append(
            {
                "level": "identifier",
                "reason": "La nota nombra ese identificador y no hay otro título igual.",
                "note_handle": str(item.entity.attributes.get("handle") or ""),
                "note_text": item.entity.text or "",
                "layer": item.entity.layer or "",
            }
        )
        absorbed.add(item.entity.id)
    return [host for host in hosts if host.entity.id not in absorbed]


def _choose(note, hosts, frames, leaders, record):
    leader_hit = _by_leader(note, hosts, leaders, record)
    if leader_hit == "ambiguous":
        return None
    if leader_hit is not None:
        return leader_hit, "leader", "El líder toca la nota y un único título."

    block_hit = _by_block(note, hosts)
    if block_hit == "ambiguous":
        return None
    if block_hit is not None:
        return block_hit, "block", "La nota y un único título comparten bloque."

    identified = _by_identifier(note, hosts)
    if identified == "ambiguous":
        return None
    if identified is not None:
        return identified, "identifier", "La nota nombra un único identificador del plano."

    spatial = _by_space(note, hosts, frames, record)
    if len(spatial) == 1:
        host, level = spatial[0]
        if level == "detail_bounds":
            return host, level, "La nota cae dentro del contorno que encierra solo ese título."
        return host, level, "La nota cae en la columna del título, medida en milímetros."
    return None


def _by_leader(note, hosts, leaders, record):
    hits = []
    for leader in leaders:
        if not _touches(leader.points[-1], note, record):
            continue
        for host in hosts:
            if _touches(leader.points[0], host.entity, record):
                hits.append(host)
    unique = {host.entity.id: host for host in hits}
    if len(unique) > 1:
        return "ambiguous"
    if len(unique) == 1:
        return next(iter(unique.values()))
    return None


def _by_block(note, hosts):
    block = str(note.attributes.get("block") or "")
    if not block:
        return None
    same = [
        host
        for host in hosts
        if str(host.entity.attributes.get("block") or "") == block
    ]
    if len(same) == 1:
        return same[0]
    if len(same) > 1:
        return "ambiguous"
    return None


def _by_identifier(note, hosts):
    keys = _keys(note.text or "")
    if len(keys) != 1:
        return None
    matches = [host for host in hosts if _element_key(host.parsed.element_id) == keys[0]]
    if len(matches) == 1:
        return matches[0]
    if len(matches) > 1:
        return "ambiguous"
    return None


def _by_space(note, hosts, frames, record):
    hits = []
    for host in hosts:
        frame = _smallest_frame(host.entity.points[0], frames) if host.entity.points else None
        if frame is not None:
            inside = [
                other
                for other in hosts
                if other.entity.points and _contains(frame, other.entity.points[0])
            ]
            if len(inside) == 1 and note.points and _contains(frame, note.points[0]):
                hits.append((host, "detail_bounds"))
        elif _in_text_column(host.entity, note, record):
            hits.append((host, "spatial"))
    return hits


def _fallback(note, hosts, frames, record) -> tuple[str, list[str], str]:
    names = []
    if record.reliable and record.factor_to_mm and note.points:
        for host in hosts:
            if not host.entity.points:
                continue
            distance = _distance_mm(note.points[0], host.entity.points[0], record)
            if distance is not None and distance <= ASSOCIATION_RADIUS_MM:
                names.append(host.parsed.element_id)
    framed = [
        host
        for host in hosts
        if host.entity.points and _smallest_frame(host.entity.points[0], frames) is not None
    ]
    if framed and note.points:
        outside = all(
            not _contains(_smallest_frame(host.entity.points[0], frames), note.points[0])
            for host in framed
            if _smallest_frame(host.entity.points[0], frames) is not None
        )
        if outside and not names:
            return "La nota queda fuera del contorno del detalle.", [], "outside_detail"
        if outside:
            return (
                "La nota está cerca, pero fuera del contorno del detalle.",
                names,
                "outside_detail",
            )
    if not record.reliable:
        return (
            "Sin unidad fiable no hay asociación espacial.",
            [],
            "unreliable_units",
        )
    if len(names) > 1:
        return (
            "Hay más de un título candidato. La proximidad no asigna la nota.",
            names,
            "ambiguous_spatial",
        )
    if names:
        return (
            "Hay un título dentro del radio de búsqueda. La proximidad no asigna la nota.",
            names,
            "proximity_only",
        )
    return "No hay título con evidencia suficiente.", [], "no_host"


def _pending(entity, message, candidates, code) -> dict[str, object]:
    return {
        "text": entity.text or "",
        "handle": str(entity.attributes.get("handle") or ""),
        "message": message,
        "candidates": candidates,
        "code": code,
    }


def _merge(host: ParsedAnnotation, parsed: ParsedAnnotation) -> None:
    host.bottom_bars.extend(parsed.bottom_bars)
    host.top_bars.extend(parsed.top_bars)
    host.other_bars.extend(parsed.other_bars)
    if parsed.stirrups is not None and host.stirrups is None:
        host.stirrups = parsed.stirrups
    if parsed.both_ways:
        host.both_ways = True
    host.confidence_hints.extend(parsed.confidence_hints)


def _has_reinforcement(parsed: ParsedAnnotation) -> bool:
    return bool(parsed.bottom_bars or parsed.top_bars or parsed.other_bars or parsed.stirrups)


def _touches(point, entity: DrawingEntity, record: UnitScale) -> bool:
    if not entity.points:
        return False
    if record.reliable and record.factor_to_mm:
        distance = _distance_mm(point, entity.points[0], record)
        return distance is not None and distance <= LEADER_LANDING_TOLERANCE_MM
    height = float(entity.attributes.get("height") or 0)
    if height <= 0:
        return False
    return math.hypot(point[0] - entity.points[0][0], point[1] - entity.points[0][1]) <= 4 * height


def _in_text_column(title: DrawingEntity, note: DrawingEntity, record: UnitScale) -> bool:
    if not record.reliable or not record.factor_to_mm or not title.points or not note.points:
        return False
    height = float(title.attributes.get("height") or 0) * record.factor_to_mm
    if height <= 0:
        return False
    dx = (note.points[0][0] - title.points[0][0]) * record.factor_to_mm
    dy = (note.points[0][1] - title.points[0][1]) * record.factor_to_mm
    theta = math.radians(float(title.attributes.get("rotation") or 0))
    along = dx * math.cos(theta) + dy * math.sin(theta)
    down = dx * math.sin(theta) - dy * math.cos(theta)
    return (
        abs(along) <= DETAIL_HALF_WIDTH_TEXT_HEIGHTS * height
        and -DETAIL_UP_TEXT_HEIGHTS * height <= down <= DETAIL_DEPTH_TEXT_HEIGHTS * height
    )


def _distance_mm(a, b, record: UnitScale) -> float | None:
    if not record.reliable or not record.factor_to_mm:
        return None
    return math.hypot(a[0] - b[0], a[1] - b[1]) * record.factor_to_mm


def _closed_frames(drawing: DrawingSnapshot) -> list[list[tuple[float, float, float]]]:
    frames = []
    for entity in drawing.entities:
        if entity.kind != "polyline" or not entity.attributes.get("closed"):
            continue
        if len(entity.points) >= 3:
            frames.append(entity.points)
    return frames


def _smallest_frame(point, frames):
    found = [frame for frame in frames if _contains(frame, point)]
    if not found:
        return None
    return min(found, key=_area)


def _contains(frame, point) -> bool:
    x, y = point[0], point[1]
    inside = False
    count = len(frame)
    j = count - 1
    for i in range(count):
        xi, yi = frame[i][0], frame[i][1]
        xj, yj = frame[j][0], frame[j][1]
        if (yi > y) != (yj > y):
            cross = (xj - xi) * (y - yi) / (yj - yi) + xi
            if x < cross:
                inside = not inside
        j = i
    return inside


def _area(frame) -> float:
    total = 0.0
    count = len(frame)
    for i in range(count):
        x1, y1 = frame[i][0], frame[i][1]
        x2, y2 = frame[(i + 1) % count][0], frame[(i + 1) % count][1]
        total += x1 * y2 - x2 * y1
    return abs(total) / 2


def _keys(text: str) -> set[tuple[str, str]]:
    return {(match.group(1).upper(), str(int(match.group(2)))) for match in _ID_RE.finditer(text)}


def _element_key(element_id: str) -> tuple[str, str] | None:
    match = re.fullmatch(r"(?i)([CVZL])-0*(\d+)", element_id.strip())
    if not match:
        return None
    return match.group(1).upper(), str(int(match.group(2)))
