"""SVG 2D: líneas, polilíneas, círculos, arcos, cotas y geometría de bloques."""

from __future__ import annotations

import html
import math
from typing import Any
from xml.sax.saxutils import quoteattr

from despiece.models.drawing import DrawingEntity, DrawingSnapshot
from despiece.visualization.cad_viewer.camera import Camera, fit_bbox
from despiece.visualization.cad_viewer.layers import layer_visibility


def _esc(text: str) -> str:
    return html.escape(text, quote=True)


def _entity_handle(ent: DrawingEntity) -> str:
    return str((ent.attributes or {}).get("handle") or "").strip()


def _points_attr(points: list[tuple[float, float, float]]) -> str:
    return " ".join(f"{p[0]:.4f},{-p[1]:.4f}" for p in points)


def _arc_path(
    cx: float,
    cy: float,
    radius: float,
    start_angle: float,
    end_angle: float,
) -> str:
    """Arco DXF (grados, antihorario) en el SVG con Y invertida."""
    sweep = (end_angle - start_angle) % 360.0
    if sweep == 0:
        sweep = 360.0
    large = 1 if sweep > 180.0 else 0
    start = math.radians(start_angle)
    end = math.radians(end_angle)
    x1 = cx + radius * math.cos(start)
    y1 = -(cy + radius * math.sin(start))
    x2 = cx + radius * math.cos(end)
    y2 = -(cy + radius * math.sin(end))
    return f"M {x1:.4f} {y1:.4f} A {radius:.4f} {radius:.4f} 0 {large} 0 {x2:.4f} {y2:.4f}"


def _primitive_svg(primitive: dict[str, Any]) -> str | None:
    kind = primitive.get("kind")
    if kind == "line":
        points = primitive.get("points") or []
        if len(points) < 2:
            return None
        a, b = points[0], points[1]
        return (
            f'<line class="geom" x1="{float(a[0]):.4f}" y1="{-float(a[1]):.4f}" '
            f'x2="{float(b[0]):.4f}" y2="{-float(b[1]):.4f}" />'
        )
    if kind == "polyline":
        points = primitive.get("points") or []
        if len(points) < 2:
            return None
        tag = "polygon" if primitive.get("closed") else "polyline"
        return f'<{tag} class="geom" points="{_points_attr(points)}" fill="none" />'
    if kind == "circle":
        center = primitive.get("center") or [0, 0, 0]
        radius = float(primitive.get("radius") or 0)
        if radius <= 0:
            return None
        return (
            f'<circle class="geom" cx="{float(center[0]):.4f}" cy="{-float(center[1]):.4f}" '
            f'r="{radius:.4f}" />'
        )
    if kind == "arc":
        center = primitive.get("center") or [0, 0, 0]
        radius = float(primitive.get("radius") or 0)
        if radius <= 0:
            return None
        path = _arc_path(
            float(center[0]),
            float(center[1]),
            radius,
            float(primitive.get("start_angle") or 0),
            float(primitive.get("end_angle") or 0),
        )
        return f'<path class="geom" d="{path}" fill="none" />'
    return None


def _known_text_heights(drawing: DrawingSnapshot) -> list[float]:
    heights: list[float] = []
    for ent in drawing.entities:
        if ent.kind not in {"text", "mtext", "dimension"}:
            continue
        attrs = ent.attributes or {}
        for key in ("height", "char_height", "text_height"):
            value = float(attrs.get(key) or 0)
            if value > 0:
                heights.append(value)
                break
    return heights


def fallback_text_height(drawing: DrawingSnapshot, camera: Camera) -> float:
    """Altura de rótulo cuando el CAD no trae una. Nunca un número fijo de unidades."""
    heights = _known_text_heights(drawing)
    if heights:
        heights.sort()
        return heights[len(heights) // 2]
    span = min(camera.width, camera.height)
    return max(span * 0.012, 1e-6)


def _label_height(ent: DrawingEntity, fallback: float) -> float:
    attrs = ent.attributes or {}
    for key in ("height", "char_height", "text_height"):
        value = float(attrs.get(key) or 0)
        if value > 0:
            return value
    return fallback


def _text_transform(x: float, y: float, rotation: float) -> str:
    if abs(rotation) < 0.05:
        return ""
    # El SVG invierte Y, así que el giro horario del CAD se niega.
    return f' transform="rotate({-rotation:.2f} {x:.4f} {-y:.4f})"'


def _render_entity(
    ent: DrawingEntity,
    *,
    highlighted: bool,
    text_height: float,
) -> str | None:
    handle = _entity_handle(ent)
    cls = "ent highlight" if highlighted else "ent"
    data_h = f" data-handle={quoteattr(handle)}" if handle else ""
    data_id = f" data-id={quoteattr(ent.id)}"
    data_layer = f" data-layer={quoteattr(ent.layer)}"
    common = f'class="{cls}"{data_h}{data_id}{data_layer}'

    if ent.kind == "line" and len(ent.points) >= 2:
        a, b = ent.points[0], ent.points[1]
        return (
            f'<line {common} x1="{a[0]:.4f}" y1="{-a[1]:.4f}" '
            f'x2="{b[0]:.4f}" y2="{-b[1]:.4f}" />'
        )
    if ent.kind == "polyline" and len(ent.points) >= 2:
        closed = bool((ent.attributes or {}).get("closed"))
        pts = _points_attr(ent.points)
        tag = "polygon" if closed else "polyline"
        return f'<{tag} {common} points="{pts}" fill="none" />'
    if ent.kind == "circle" and ent.points:
        radius = float((ent.attributes or {}).get("radius") or 0)
        if radius <= 0:
            return None
        center = ent.points[0]
        return (
            f'<circle {common} cx="{center[0]:.4f}" cy="{-center[1]:.4f}" '
            f'r="{radius:.4f}" />'
        )
    if ent.kind == "arc" and ent.points:
        attrs = ent.attributes or {}
        radius = float(attrs.get("radius") or 0)
        if radius <= 0:
            return None
        center = ent.points[0]
        path = _arc_path(
            float(center[0]),
            float(center[1]),
            radius,
            float(attrs.get("start_angle") or 0),
            float(attrs.get("end_angle") or 0),
        )
        return f'<path {common} d="{path}" fill="none" />'
    if ent.kind == "dimension":
        parts = [
            _primitive_svg(item)
            for item in (ent.attributes or {}).get("primitives") or []
        ]
        body = "".join(part for part in parts if part)
        label = ""
        midpoint = (ent.attributes or {}).get("text_midpoint") or (
            list(ent.points[0]) if ent.points else None
        )
        if ent.text and midpoint:
            height = _dimension_label_height(ent)
            label = (
                f'<text class="dim-text" x="{float(midpoint[0]):.4f}" '
                f'y="{-float(midpoint[1]):.4f}" font-size="{height:.4f}" '
                f'text-anchor="middle">{_esc(ent.text[:24])}</text>'
            )
        if not body and not label:
            return None
        dim_common = common.replace('class="ent', 'class="ent dim', 1)
        return f"<g {dim_common}>{body}{label}</g>"
    if ent.kind == "solid" and len(ent.points) >= 3:
        solid_common = common.replace('class="ent', 'class="ent solid', 1)
        return f'<polygon {solid_common} points="{_points_attr(ent.points)}" />'
    if ent.kind == "hatch":
        rings = (ent.attributes or {}).get("paths") or []
        d = " ".join(
            "M " + " L ".join(f"{float(p[0]):.4f} {-float(p[1]):.4f}" for p in ring) + " Z"
            for ring in rings
            if len(ring) >= 3
        )
        if not d:
            return None
        hatch_common = common.replace('class="ent', 'class="ent hatch', 1)
        return f'<path {hatch_common} d="{d}" fill-rule="evenodd" />'
    if ent.kind == "block_ref" and ent.points:
        return _render_block(ent, highlighted=highlighted, text_height=text_height)
    if ent.kind in {"text", "mtext"} and ent.points and ent.text:
        p = ent.points[0]
        x, y = float(p[0]), float(p[1])
        label = _esc((ent.text or "").replace("\n", " ")[:80])
        height = _label_height(ent, text_height)
        rotation = float((ent.attributes or {}).get("rotation") or 0)
        return (
            f'<text {common} x="{x:.4f}" y="{-y:.4f}" '
            f'font-size="{height:.4f}"{_text_transform(x, y, rotation)}>{label}</text>'
        )
    return None


def _dimension_label_height(ent: DrawingEntity) -> float:
    """Usa la altura del estilo. Si no viene, una fracción de la propia cota."""
    explicit = float((ent.attributes or {}).get("text_height") or 0)
    if explicit > 0:
        return explicit
    xs: list[float] = []
    ys: list[float] = []
    for item in (ent.attributes or {}).get("primitives") or []:
        for point in item.get("points") or []:
            xs.append(float(point[0]))
            ys.append(float(point[1]))
        center = item.get("center")
        if center:
            xs.append(float(center[0]))
            ys.append(float(center[1]))
    if len(xs) < 2:
        return 0.25
    span = max(max(xs) - min(xs), max(ys) - min(ys), 0.0)
    return max(0.08, min(1.5, span * 0.08))


def _render_block(
    ent: DrawingEntity,
    *,
    highlighted: bool,
    text_height: float,
) -> str | None:
    """Dibuja la geometría del bloque. Si no hay, deja un punto a escala del texto."""
    if not ent.points:
        return None
    handle = _entity_handle(ent)
    cls = "ent block highlight" if highlighted else "ent block"
    data_h = f" data-handle={quoteattr(handle)}" if handle else ""
    data_id = f" data-id={quoteattr(ent.id)}"
    data_layer = f" data-layer={quoteattr(ent.layer)}"
    primitives = (ent.attributes or {}).get("primitives") or []
    body = "".join(
        piece for piece in (_primitive_svg(item) for item in primitives) if piece
    )
    if not body:
        point = ent.points[0]
        radius = text_height * (0.7 if highlighted else 0.35)
        marker = "block-marker xref-marker" if (ent.attributes or {}).get("xref") else "block-marker"  # noqa: E501  # el enunciado no cabe en 100 sin cortar una palabra
        body = (
            f'<circle class="{marker}" cx="{point[0]:.4f}" cy="{-point[1]:.4f}" '
            f'r="{radius:.4f}" />'
        )
    return f'<g class="{cls}"{data_h}{data_id}{data_layer}>{body}</g>'


def render_svg(
    drawing: DrawingSnapshot,
    *,
    highlight: dict[str, Any] | None = None,
    layer_overrides: dict[str, bool] | None = None,
    camera: Camera | None = None,
    max_text: int | None = None,
) -> str:
    """
    Renderiza un SVG del modelspace (MVP).

    Unidades: respeta coordenadas del snapshot; Y invertida para pantalla.
    """
    visibility = layer_visibility(drawing, layer_overrides)
    cam = camera or fit_bbox(drawing, layers_on=visibility)
    label_height = fallback_text_height(drawing, cam)
    highlight = highlight or {}
    hi_handles = {str(h) for h in highlight.get("handles") or []}
    hi_points = highlight.get("points") or []
    orphan_kind = highlight.get("orphan_kind")

    stroke = "#1a1a1a"
    hi_stroke = "#c45c26" if orphan_kind != "cad" else "#a33"
    if orphan_kind == "schedule":
        hi_stroke = "#b58900"

    parts: list[str] = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{cam.view_box()}" '
        f'class="cad-svg" data-units="{_esc(drawing.units_hint)}">',
        "<style>"
        f".ent{{stroke:{stroke};stroke-width:1;fill:none;vector-effect:non-scaling-stroke}}"
        ".ent.geom,.ent.block .geom,.ent.dim .geom{fill:none;stroke:#1a1a1a;stroke-width:1px;vector-effect:non-scaling-stroke}"  # noqa: E501  # el enunciado no cabe en 100 sin cortar una palabra
        ".ent.block{fill:none;stroke:#1a1a1a}"
        ".ent.block-marker,.ent.block .block-marker{fill:#4a6fa5;stroke:#2c3e50;fill-opacity:0.7}"
        ".ent.block.highlight .geom{stroke:#c45c26;stroke-width:2px;vector-effect:non-scaling-stroke}"  # noqa: E501  # el enunciado no cabe en 100 sin cortar una palabra
        ".ent.dim,.ent.dim .geom{stroke:#8a6a32;fill:none}"
        ".dim-text{stroke:none;fill:#8a6a32;font-family:IBM Plex Mono,monospace}"
        f".ent.highlight{{stroke:{hi_stroke};stroke-width:3;fill:{hi_stroke};fill-opacity:0.85}}"
        "text.ent{stroke:none;fill:#333;font-family:IBM Plex Mono,monospace}"
        ".xy-marker{fill:#c45c26;stroke:#fff;stroke-width:1}"
        ".ent.solid{fill:#5b6b7a;fill-opacity:0.55;stroke:none}"
        ".ent.hatch{fill:#7a8794;fill-opacity:0.28;stroke:none}"
        ".ent.solid.highlight,.ent.hatch.highlight{fill-opacity:0.85}"
        ".xref-marker{fill:none;stroke:#a33;stroke-dasharray:3 2}"
        "</style>",
        f'<g class="modelspace" data-source="{_esc(drawing.source_path)}">',
    ]

    # Rellenos primero: la geometría y los textos quedan encima.
    for ent in drawing.entities:
        if ent.kind not in {"solid", "hatch"} or not visibility.get(ent.layer, True):
            continue
        fill = _render_entity(ent, highlighted=False, text_height=label_height)
        if fill:
            parts.append(fill)

    text_count = 0
    for ent in drawing.entities:
        if not visibility.get(ent.layer, True):
            continue
        if ent.kind in {"solid", "hatch"}:
            continue
        if ent.kind in {"text", "mtext"}:
            if max_text is not None and text_count >= max_text:
                continue
            text_count += 1
        handle = _entity_handle(ent)
        highlighted = bool(handle and handle in hi_handles)
        if ent.kind == "block_ref":
            snippet = _render_block(ent, highlighted=highlighted, text_height=label_height)
            if snippet:
                parts.append(snippet)
            continue
        snippet = _render_entity(ent, highlighted=highlighted, text_height=label_height)
        if snippet:
            parts.append(snippet)

    for pt in hi_points:
        if len(pt) < 2:
            continue
        x, y = float(pt[0]), float(pt[1])
        marker = max(label_height * 0.7, 1e-4)
        parts.append(
            f'<circle class="xy-marker" cx="{x:.4f}" cy="{-y:.4f}" r="{marker:.4f}" />'
        )

    parts.append("</g></svg>")
    return "\n".join(parts)
