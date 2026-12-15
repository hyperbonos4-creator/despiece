"""Importación de planos CAD (DXF; DWG vía conversión o ezdxf odafc)."""

from __future__ import annotations

from collections import Counter
from pathlib import Path
from typing import Any

import ezdxf
from ezdxf.document import Drawing
from ezdxf.entities import DXFEntity

from despiece.cad.units import attach_normalized_lengths, scale_from_insunits, units_hint_for
from despiece.models.drawing import DrawingEntity, DrawingLayer, DrawingSnapshot, EntityKind

SUPPORTED = {".dxf", ".dwg"}
# Tope por bloque o cota. Evita que un bloque enorme hinche el SVG.
_MAX_PRIMITIVES = 64
_MAX_BLOCK_DEPTH = 3


def import_drawing(path: str | Path) -> DrawingSnapshot:
    """
    Lee un DXF (o DWG si hay soporte odafc) y produce un snapshot estructurado.

    Este módulo NO interpreta refuerzo: solo extrae geometría, textos y cotas
    para que el motor de inteligencia / el ingeniero trabajen encima.
    """
    file_path = Path(path)
    if not file_path.exists():
        raise FileNotFoundError(f"No existe el archivo: {file_path}")

    suffix = file_path.suffix.lower()
    if suffix not in SUPPORTED:
        raise ValueError(f"Formato no soportado: {suffix}. Use DXF (recomendado) o DWG.")

    doc = _load_document(file_path)
    msp = doc.modelspace()

    layer_counts: Counter[str] = Counter()
    entities: list[DrawingEntity] = []
    texts: list[DrawingEntity] = []
    dimensions: list[DrawingEntity] = []
    kind_stats: Counter[str] = Counter()

    for index, entity in enumerate(msp):
        parsed = _parse_entity(entity, index)
        if parsed is None:
            continue
        layer_counts[parsed.layer] += 1
        kind_stats[parsed.kind] += 1
        entities.append(parsed)
        if parsed.kind in {"text", "mtext"}:
            texts.append(parsed)
        elif parsed.kind == "dimension":
            dimensions.append(parsed)

    layers_meta: list[DrawingLayer] = []
    for layer in doc.layers:
        name = layer.dxf.name
        layers_meta.append(
            DrawingLayer(
                name=name,
                on=layer.is_on(),
                color=int(layer.color) if layer.color is not None else None,
                entity_count=layer_counts.get(name, 0),
            )
        )

    xrefs = _collect_xrefs(doc, entities)

    units_hint = "unknown"
    unit_scale = scale_from_insunits(None)
    try:
        insunits = int(doc.header.get("$INSUNITS", 0))
        units_hint = units_hint_for(insunits)
        unit_scale = scale_from_insunits(insunits)
    except Exception:
        units_hint = "unknown"
        unit_scale = scale_from_insunits(None)

    attach_normalized_lengths(entities, unit_scale)

    return DrawingSnapshot(
        source_path=str(file_path.resolve()),
        source_format=suffix.lstrip("."),
        units_hint=units_hint,
        unit_scale=unit_scale,
        layers=layers_meta,
        entities=entities,
        texts=texts,
        dimensions=dimensions,
        stats=dict(kind_stats),
        xrefs=xrefs,
    )


def _collect_xrefs(doc: Drawing, entities: list[DrawingEntity]) -> list[dict[str, Any]]:
    """Declara las xrefs del plano. No las abre: el archivo externo no viaja con el DWG."""
    found: dict[str, dict[str, Any]] = {}
    try:
        for block in doc.blocks:
            head = block.block
            is_xref = bool(getattr(head, "is_xref", False)) or bool(
                int(getattr(head.dxf, "flags", 0) or 0) & 4
            )
            if not is_xref:
                continue
            found[block.name] = {
                "name": block.name,
                "path": str(getattr(head.dxf, "xref_path", "") or ""),
                "inserts": 0,
                "resolved": False,
            }
    except Exception:  # noqa: BLE001
        return []
    if not found:
        return []
    for entity in entities:
        if entity.kind != "block_ref":
            continue
        name = str((entity.attributes or {}).get("name") or "")
        if name in found:
            found[name]["inserts"] += 1
            entity.attributes["xref"] = True
    return list(found.values())


def _configure_odafc() -> None:
    """Apunta ezdxf al ODA File Converter (Program Files o instalación por usuario)."""
    import os

    from ezdxf import options

    candidates = [
        os.environ.get("ODAFC_PATH"),
        r"C:\Program Files\ODA\ODAFileConverter\ODAFileConverter.exe",
        str(Path.home() / "AppData/Local/ODA/ODAFileConverter/ODAFileConverter.exe"),
    ]
    for candidate in candidates:
        if candidate and Path(candidate).exists():
            options.set("odafc-addon", "win_exec_path", candidate)
            return


def _load_document(path: Path) -> Drawing:
    if path.suffix.lower() == ".dxf":
        return ezdxf.readfile(str(path))

    # DWG: intenta odafc si está disponible en el entorno.
    try:
        from ezdxf.addons import odafc

        _configure_odafc()
        if not odafc.is_installed():
            raise RuntimeError("ODA File Converter no está instalado o no es detectable")
        return odafc.readfile(str(path))
    except Exception as exc:  # noqa: BLE001
        raise RuntimeError(
            "No se pudo leer el DWG directamente. Exporte a DXF desde AutoCAD "
            "o instale ODA File Converter para usar ezdxf.addons.odafc. "
            f"Detalle: {exc}"
        ) from exc


def _parse_entity(entity: DXFEntity, index: int) -> DrawingEntity | None:
    dxftype = entity.dxftype()
    entity_id = f"{dxftype}-{index}"
    layer = getattr(entity.dxf, "layer", "0") or "0"

    kind: EntityKind
    points: list[tuple[float, float, float]] = []
    text: str | None = None
    attributes: dict[str, Any] = {"dxftype": dxftype}
    handle = getattr(getattr(entity, "dxf", None), "handle", None)
    if handle:
        attributes["handle"] = str(handle)

    try:
        if dxftype == "LINE":
            kind = "line"
            s, e = entity.dxf.start, entity.dxf.end
            points = [_vec3(s), _vec3(e)]
            attributes["length"] = float(s.distance(e))
        elif dxftype in {"LWPOLYLINE", "POLYLINE"}:
            kind = "polyline"
            if dxftype == "LWPOLYLINE":
                points = [(float(x), float(y), 0.0) for x, y, *_ in entity.get_points("xy")]
                attributes["closed"] = bool(entity.closed)
            else:
                points = [_vec3(v.dxf.location) for v in entity.vertices]  # type: ignore[attr-defined]
        elif dxftype == "CIRCLE":
            kind = "circle"
            c = entity.dxf.center
            points = [_vec3(c)]
            attributes["radius"] = float(entity.dxf.radius)
        elif dxftype == "ARC":
            kind = "arc"
            c = entity.dxf.center
            points = [_vec3(c)]
            attributes["radius"] = float(entity.dxf.radius)
            attributes["start_angle"] = float(entity.dxf.start_angle)
            attributes["end_angle"] = float(entity.dxf.end_angle)
        elif dxftype == "TEXT":
            kind = "text"
            points = [_vec3(entity.dxf.insert)]
            text = str(entity.dxf.text)
            attributes["height"] = float(getattr(entity.dxf, "height", 0) or 0)
            attributes["rotation"] = float(getattr(entity.dxf, "rotation", 0) or 0)
        elif dxftype == "MTEXT":
            kind = "mtext"
            points = [_vec3(entity.dxf.insert)]
            text = entity.plain_text() if hasattr(entity, "plain_text") else str(entity.text)
            attributes["height"] = float(getattr(entity.dxf, "char_height", 0) or 0)
            attributes["rotation"] = float(getattr(entity.dxf, "rotation", 0) or 0)
        elif dxftype.startswith("DIMENSION") or dxftype == "DIMENSION":
            kind = "dimension"
            text = None
            try:
                measurement = float(entity.get_measurement())  # type: ignore[attr-defined]
                attributes["measurement"] = measurement
                text = str(round(measurement, 4))
            except Exception:
                pass
            if hasattr(entity.dxf, "text") and entity.dxf.text and entity.dxf.text != "<>":
                text = str(entity.dxf.text)
            if hasattr(entity.dxf, "defpoint"):
                points = [_vec3(entity.dxf.defpoint)]
            if hasattr(entity.dxf, "text_midpoint"):
                attributes["text_midpoint"] = list(_vec3(entity.dxf.text_midpoint))
            attributes["primitives"] = _flatten_primitives(entity, _MAX_PRIMITIVES)
            height = _dimension_text_height(entity)
            if height > 0:
                attributes["text_height"] = height
        elif dxftype == "INSERT":
            kind = "block_ref"
            points = [_vec3(entity.dxf.insert)]
            attributes["name"] = str(entity.dxf.name)
            attributes["xscale"] = float(getattr(entity.dxf, "xscale", 1) or 1)
            attributes["yscale"] = float(getattr(entity.dxf, "yscale", 1) or 1)
            attributes["rotation"] = float(getattr(entity.dxf, "rotation", 0) or 0)
            handle = getattr(entity.dxf, "handle", None)
            if handle is not None:
                attributes["handle"] = str(handle)
            try:
                attribs = {
                    str(a.dxf.tag): str(a.dxf.text).strip()
                    for a in entity.attribs  # type: ignore[attr-defined]
                }
                if attribs:
                    attributes["attribs"] = attribs
            except Exception:
                pass
            attributes["primitives"] = _flatten_primitives(entity, _MAX_PRIMITIVES)
            members, block_texts = _association_from_insert(
                entity, entity_id, str(entity.dxf.name)
            )
            if members:
                attributes["members"] = members
            if block_texts:
                attributes["block_texts"] = block_texts
        elif dxftype == "LEADER":
            kind = "leader"
            points = [_vec3(vertex) for vertex in entity.vertices]  # type: ignore[attr-defined]
            if points:
                attributes["arrow"] = list(points[0])
                attributes["landing"] = list(points[-1])
        elif dxftype in {"SOLID", "TRACE"}:
            kind = "solid"
            points = _solid_outline(entity)
        elif dxftype == "HATCH":
            kind = "hatch"
            paths = _hatch_paths(entity)
            attributes["paths"] = paths
            attributes["solid_fill"] = bool(getattr(entity.dxf, "solid_fill", 0))
            attributes["pattern_name"] = str(getattr(entity.dxf, "pattern_name", "") or "")
            if paths:
                points = [(paths[0][0][0], paths[0][0][1], 0.0)]
        else:
            kind = "other"
    except Exception as exc:  # noqa: BLE001
        kind = "other"
        attributes["parse_error"] = str(exc)

    return DrawingEntity(
        id=entity_id,
        kind=kind,
        layer=layer,
        points=points,
        text=text,
        attributes=attributes,
    )


_MAX_HATCH_PATHS = 32
_MAX_HATCH_POINTS = 600


def _solid_outline(entity: DXFEntity) -> list[tuple[float, float, float]]:
    """Contorno de un SOLID/TRACE. ezdxf ya devuelve los vértices en orden de dibujo."""
    raw = [_vec3(v) for v in entity.wcs_vertices()]  # type: ignore[attr-defined]
    if len(raw) == 4 and raw[2] == raw[3]:
        raw = raw[:3]
    return raw


def _hatch_paths(entity: DXFEntity) -> list[list[list[float]]]:
    """Contornos de un HATCH ya aplanados a polígonos. Limita rutas y puntos."""
    from ezdxf import path as ezpath

    out: list[list[list[float]]] = []
    budget = _MAX_HATCH_POINTS
    for boundary in ezpath.from_hatch(entity):  # type: ignore[arg-type]
        if len(out) >= _MAX_HATCH_PATHS or budget <= 0:
            break
        control = list(boundary.control_vertices())
        if len(control) < 2:
            continue
        xs = [float(v.x) for v in control]
        ys = [float(v.y) for v in control]
        span = max(max(xs) - min(xs), max(ys) - min(ys), 1e-9)
        ring = [[float(v.x), float(v.y)] for v in boundary.flattening(span / 64.0, segments=8)]
        if len(ring) < 3:
            continue
        ring = ring[:budget]
        budget -= len(ring)
        out.append(ring)
    return out


def _dimension_text_height(entity: DXFEntity) -> float:
    """Altura real del texto de cota, en unidades del dibujo."""
    try:
        for child in entity.virtual_entities():
            if child.dxftype() not in {"TEXT", "MTEXT"}:
                continue
            height = float(
                getattr(child.dxf, "height", 0) or getattr(child.dxf, "char_height", 0) or 0
            )
            if height > 0:
                return height
    except Exception:
        return 0.0
    return 0.0


def _association_from_insert(
    entity: DXFEntity, entity_id: str, block_name: str
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Geometría y textos del bloque, en coordenadas de mundo, para asociar.

    No se añaden al dibujo: el visor ya pinta las primitivas del INSERT.
    Sirven para saber qué trazo y qué texto comparten bloque.
    """
    members: list[dict[str, Any]] = []
    texts: list[dict[str, Any]] = []

    def walk(source: DXFEntity, depth: int) -> None:
        if depth > _MAX_BLOCK_DEPTH or len(members) + len(texts) >= _MAX_PRIMITIVES:
            return
        try:
            children = source.virtual_entities()
        except Exception:
            return
        for index, child in enumerate(children):
            if len(members) + len(texts) >= _MAX_PRIMITIVES:
                return
            kind = child.dxftype()
            layer = getattr(child.dxf, "layer", "0") or "0"
            try:
                if kind == "LINE":
                    start, end = child.dxf.start, child.dxf.end
                    members.append(
                        {
                            "id": f"{entity_id}:m{depth}:{index}",
                            "kind": "line",
                            "layer": layer,
                            "points": [_vec3(start), _vec3(end)],
                            "length": float(start.distance(end)),
                            "block": block_name,
                        }
                    )
                elif kind == "LWPOLYLINE":
                    pts = [(float(x), float(y), 0.0) for x, y, *_ in child.get_points("xy")]
                    if len(pts) >= 2:
                        xs = [p[0] for p in pts]
                        ys = [p[1] for p in pts]
                        members.append(
                            {
                                "id": f"{entity_id}:m{depth}:{index}",
                                "kind": "polyline",
                                "layer": layer,
                                "points": pts,
                                "length": max(max(xs) - min(xs), max(ys) - min(ys)),
                                "block": block_name,
                            }
                        )
                elif kind in {"TEXT", "MTEXT"}:
                    if kind == "MTEXT" and hasattr(child, "plain_text"):
                        text = child.plain_text()
                    else:
                        text = str(getattr(child.dxf, "text", "") or "")
                    height = float(
                        getattr(child.dxf, "height", 0)
                        or getattr(child.dxf, "char_height", 0)
                        or 0
                    )
                    texts.append(
                        {
                            "id": f"{entity_id}:t{depth}:{index}",
                            "text": text,
                            "layer": layer,
                            "points": [_vec3(child.dxf.insert)],
                            "block": block_name,
                            "height": height,
                            "rotation": float(getattr(child.dxf, "rotation", 0) or 0),
                        }
                    )
                elif kind == "INSERT":
                    walk(child, depth + 1)
            except Exception:
                continue

    walk(entity, 0)
    return members, texts


def _flatten_primitives(entity: DXFEntity, limit: int, depth: int = 0) -> list[dict[str, Any]]:
    """Geometría ya transformada al mundo (bloque o cota). No sustituye a la entidad."""
    if limit <= 0 or depth > _MAX_BLOCK_DEPTH:
        return []
    found: list[dict[str, Any]] = []
    try:
        children = entity.virtual_entities()
    except Exception:
        return found
    for child in children:
        if len(found) >= limit:
            break
        kind = child.dxftype()
        try:
            if kind == "LINE":
                start, end = child.dxf.start, child.dxf.end
                found.append({"kind": "line", "points": [_vec3(start), _vec3(end)]})
            elif kind == "LWPOLYLINE":
                pts = [(float(x), float(y), 0.0) for x, y, *_ in child.get_points("xy")]
                if len(pts) >= 2:
                    found.append(
                        {"kind": "polyline", "points": pts, "closed": bool(child.closed)}
                    )
            elif kind == "CIRCLE":
                found.append(
                    {
                        "kind": "circle",
                        "center": _vec3(child.dxf.center),
                        "radius": float(child.dxf.radius),
                    }
                )
            elif kind == "ARC":
                found.append(
                    {
                        "kind": "arc",
                        "center": _vec3(child.dxf.center),
                        "radius": float(child.dxf.radius),
                        "start_angle": float(child.dxf.start_angle),
                        "end_angle": float(child.dxf.end_angle),
                    }
                )
            elif kind == "INSERT":
                found.extend(_flatten_primitives(child, limit - len(found), depth + 1))
        except Exception:
            continue
    return found[:limit]


def _vec3(point: Any) -> tuple[float, float, float]:
    return (float(point[0]), float(point[1]), float(point[2]) if len(point) > 2 else 0.0)
