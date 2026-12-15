"""Construcción de cartillas a partir de barras o JSON de entrada."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from despiece.geometry.figures_factory import make_figure
from despiece.models.bar import BarInstance
from despiece.models.figures import RebarFigure
from despiece.models.schedule import Schedule
from despiece.schedule.grouper import group_bars


def build_schedule(
    bars: list[BarInstance],
    *,
    project_name: str,
    project_code: str = "",
    building: str = "",
    level_or_zone: str = "",
    supplier: str = "",
    prepared_by: str = "",
    mark_prefix: str = "N",
) -> Schedule:
    marks = group_bars(bars, mark_prefix=mark_prefix)
    return Schedule(
        project_name=project_name,
        project_code=project_code,
        building=building,
        level_or_zone=level_or_zone,
        supplier=supplier,
        prepared_by=prepared_by,
        marks=marks,
    )


def bars_from_dict(payload: dict[str, Any]) -> tuple[dict[str, Any], list[BarInstance]]:
    """Carga barras desde un diccionario/JSON de cartilla asistida."""
    meta = {
        "project_name": payload.get("project_name", "Sin nombre"),
        "project_code": payload.get("project_code", ""),
        "building": payload.get("building", ""),
        "level_or_zone": payload.get("level_or_zone", ""),
        "supplier": payload.get("supplier", ""),
        "prepared_by": payload.get("prepared_by", ""),
    }
    bars: list[BarInstance] = []
    for raw in payload.get("bars", []):
        figure = _figure_from_raw(raw)
        bars.append(
            BarInstance(
                diameter_code=str(raw["diameter"]),
                figure=figure,
                quantity=int(raw.get("quantity", 1)),
                element_id=str(raw.get("element_id", raw.get("element", ""))),
                element_type=str(raw.get("element_type", "")),
                level=str(raw.get("level", "")),
                source_ref=str(raw.get("source_ref", "")),
                notes=str(raw.get("notes", "")),
                cut_length_m=raw.get("cut_length_m"),
            )
        )
    return meta, bars


def load_bars_json(path: str | Path) -> tuple[dict[str, Any], list[BarInstance]]:
    import json

    data = json.loads(Path(path).read_text(encoding="utf-8"))
    return bars_from_dict(data)


def _figure_from_raw(raw: dict[str, Any]) -> RebarFigure:
    if "figure" in raw and isinstance(raw["figure"], dict):
        fig = raw["figure"]
        return make_figure(
            fig.get("code", "01"),
            A=fig.get("A"),
            B=fig.get("B"),
            C=fig.get("C"),
            D=fig.get("D"),
            E=fig.get("E"),
            F=fig.get("F"),
            G=fig.get("G"),
            H=fig.get("H"),
            J=fig.get("J"),
            K=fig.get("K"),
            hook_start_deg=fig.get("hook_start_deg"),
            hook_end_deg=fig.get("hook_end_deg"),
            description=fig.get("description", ""),
        )

    code = str(raw.get("figure_code", raw.get("figure", "01")))
    return make_figure(
        code,
        A=raw.get("A"),
        B=raw.get("B"),
        C=raw.get("C"),
        D=raw.get("D"),
        E=raw.get("E"),
        F=raw.get("F"),
        G=raw.get("G"),
        H=raw.get("H"),
        J=raw.get("J"),
        K=raw.get("K"),
        hook_start_deg=raw.get("hook_start_deg"),
        hook_end_deg=raw.get("hook_end_deg"),
    )
