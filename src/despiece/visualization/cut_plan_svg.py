"""Gráfico de un plan de corte ya calculado. No ejecuta el optimizador."""

from __future__ import annotations

import html
from pathlib import Path

from despiece.optimization.types import CutPlan

_PALETTE = (
    "#1f4e79",
    "#0f5c4a",
    "#9a4a08",
    "#3d4c7a",
    "#6e5608",
    "#5c4a6e",
    "#2f4f6f",
    "#8f2f2f",
)


def plan_file_for_session(session_dir: Path, files: dict[str, str]) -> Path | None:
    """JSON de plan-corte guardado dentro de la sesión. No acepta otra carpeta."""
    raw = (files or {}).get("plan_corte_json") or ""
    if not raw.strip():
        return None
    path = Path(raw).resolve()
    root = session_dir.resolve()
    if not path.is_file() or not path.is_relative_to(root):
        return None
    return path


def render_plan_svg(plan: CutPlan) -> str:
    """Una franja por patrón: piezas, kerf, remanente reutilizable y scrap."""
    marks = sorted({piece.mark for diam in plan.per_diameter for pat in diam.patterns for piece in pat.cuts})  # noqa: E501  # el enunciado no cabe en 100 sin cortar una palabra
    color = {mark: _PALETTE[i % len(_PALETTE)] for i, mark in enumerate(marks)}
    width = 960
    row_h = 28
    label_w = 108
    bar_w = width - label_w - 16
    rows: list[str] = []
    y = 28
    rows.append(
        f'<text x="8" y="18" class="plan-title">{_esc(plan.project_name or "Plan de corte")}</text>'
    )
    for diam in plan.per_diameter:
        y += 8
        rows.append(
            f'<text x="8" y="{y + 12}" class="plan-diam">{_esc(diam.diameter_code)}'
            f" · {diam.bars_used} varillas · {diam.utilization_pct:.1f} %"
            f" · {_esc(diam.solver)}</text>"
        )
        y += 18
        for index, pattern in enumerate(diam.patterns, start=1):
            rows.append(
                _pattern_row(
                    pattern,
                    color,
                    x=label_w,
                    y=y,
                    bar_w=bar_w,
                    row_h=row_h,
                    label=f"×{pattern.bar_count}",
                    index=index,
                )
            )
            y += row_h + 6
    height = max(y + 8, 48)
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" '
        f'class="plan-svg" role="img" aria-label="Patrones de corte">'
        "<style>"
        ".plan-title{font:600 13px sans-serif;fill:#14171c}"
        ".plan-diam{font:600 12px sans-serif;fill:#1f4e79}"
        ".plan-label{font:11px monospace;fill:#14171c}"
        ".plan-piece{stroke:#fff;stroke-width:0.6}"
        ".plan-kerf{fill:#8f2f2f}"
        ".plan-remnant{fill:#0f5c4a}"
        ".plan-scrap{fill:#8f2f2f}"
        ".plan-caption{font:10px sans-serif;fill:#4a5260}"
        ".plan-mark{font:600 10px sans-serif;fill:#fff;pointer-events:none}"
        "</style>"
        + "".join(rows)
        + "</svg>"
    )


def _pattern_row(pattern, color, *, x, y, bar_w, row_h, label, index) -> str:
    pieces: list[tuple[str, float]] = []
    for cut in pattern.cuts:
        pieces.extend((cut.mark, float(cut.length_m)) for _ in range(int(cut.count)))
    stock = float(pattern.stock_length_m) or 1.0
    kerf = max(float(pattern.kerf_total_m), 0.0)
    remnant = max(float(pattern.remnant_m), 0.0)
    scrap = max(float(pattern.scrap_m), 0.0)
    kerf_each = kerf / (len(pieces) - 1) if len(pieces) > 1 else 0.0
    spans: list[tuple[str, float, str]] = []
    for index, (mark, length) in enumerate(pieces):
        spans.append(("piece", length, mark))
        if index < len(pieces) - 1 and kerf_each > 0:
            spans.append(("kerf", kerf_each, ""))
    if kerf > 0 and len(pieces) <= 1:
        spans.append(("kerf", kerf, ""))
    if remnant > 0:
        spans.append(("remnant", remnant, ""))
    if scrap > 0:
        spans.append(("scrap", scrap, ""))
    total = sum(span[1] for span in spans) or stock
    scale = bar_w / total
    cursor = x
    body: list[str] = [
        f'<text class="plan-label" x="8" y="{y + 16}">#{index} { _esc(label) }</text>'
    ]
    for kind, length, mark in spans:
        w = max(length * scale, 1.2 if kind == "kerf" else 0.0)
        if kind == "piece":
            fill = color.get(mark, "#1f4e79")
            body.append(
                f'<rect class="plan-piece" data-mark="{_esc(mark)}" x="{cursor:.2f}" y="{y}" '
                f'width="{w:.2f}" height="{row_h - 10}" fill="{fill}">'
                f"<title>{_esc(mark)} · {length:.3f} m</title></rect>"
            )
            if w > 36:
                body.append(
                    f'<text class="plan-mark" x="{cursor + 3:.2f}" y="{y + 12}">'
                    f"{_esc(mark)}</text>"
                )
        elif kind == "kerf":
            body.append(
                f'<rect class="plan-kerf" data-kerf="1" x="{cursor:.2f}" y="{y}" '
                f'width="{w:.2f}" height="{row_h - 10}">'
                f"<title>kerf {length:.3f} m</title></rect>"
            )
        else:
            css = "plan-remnant" if kind == "remnant" else "plan-scrap"
            name = "remanente" if kind == "remnant" else "scrap"
            body.append(
                f'<rect class="{css}" data-{name}="1" x="{cursor:.2f}" y="{y}" '
                f'width="{w:.2f}" height="{row_h - 10}">'
                f"<title>{name} {length:.3f} m</title></rect>"
            )
        cursor += w
    caption = (
        f"stock {stock:.3f} m · kerf {kerf:.3f} m · "
        f"remanente {remnant:.3f} m · scrap {scrap:.3f} m"
    )
    body.append(f'<text class="plan-caption" x="{x}" y="{y + row_h - 1}">{caption}</text>')
    return "".join(body)


def _esc(value: str) -> str:
    return html.escape(str(value), quote=True)
