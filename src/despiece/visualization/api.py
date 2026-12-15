"""Fachada del view-model usada por web/CLI."""

from __future__ import annotations

import re
from typing import Any

from despiece.models.drawing import DrawingSnapshot
from despiece.models.schedule import Schedule
from despiece.models.review import ReviewSession
from despiece.visualization.cad_viewer.zones import build_fit
from despiece.visualization.cad_viewer.layers import layer_payload, layer_visibility
from despiece.visualization.cad_viewer.renderer import render_svg
from despiece.visualization.discrepancies import build_discrepancies
from despiece.visualization.linking.index import build_link_index
from despiece.visualization.overlays.highlight import highlight_payload
from despiece.visualization.read_only_guard.policy import is_read_only
from despiece.visualization.schedule_viewer.detail_panel import mark_detail
from despiece.visualization.schedule_viewer.table import schedule_table_rows
from despiece.visualization.selection.sync import SelectionState, apply_selection
from despiece.visualization.session_plan import PlanLoad
from despiece.visualization.traceability import build_trace

_SYNTHETIC = re.compile(
    r"\bDEMO\b|NO\s+TORRE|NO\s+V[AÁ]LIDO|NO\s+FABRIC",
    re.IGNORECASE,
)


def fabrication_notice(schedule: Schedule) -> dict[str, str] | None:
    """Aviso de cartilla de prueba. Un borrador de obra no entra aquí."""
    blob = " ".join(
        part
        for part in (schedule.project_name, schedule.project_code, schedule.notes)
        if part
    )
    if not _SYNTHETIC.search(blob):
        return None
    detail = "Cartilla de prueba. No autoriza corte ni sustituye un despiece de obra."
    if re.search(r"TORRE", blob, re.IGNORECASE):
        detail = "Cartilla de prueba. No es el acero de TORRE PARQUE ni autoriza corte."
    return {
        "code": "not_for_fabrication",
        "title": "NO VÁLIDO PARA FABRICACIÓN",
        "detail": detail,
    }


def build_view_model(
    drawing: DrawingSnapshot | None,
    schedule: Schedule,
    *,
    verification: dict[str, Any] | None = None,
    review: ReviewSession | None = None,
    selection: SelectionState | None = None,
    mark: str | None = None,
    handle: str | None = None,
    xy: tuple[float, float] | None = None,
    layer_overrides: dict[str, bool] | None = None,
    include_svg: bool = True,
    plan_load: PlanLoad | None = None,
    versions: list[dict] | None = None,
) -> dict[str, Any]:
    """schema_version: 1"""
    link_index = build_link_index(schedule, drawing)
    if selection is None and (mark or handle or xy is not None):
        selection = apply_selection(
            link_index, mark=mark, handle=handle, xy=xy
        )
    if selection is None:
        selection = SelectionState()

    highlight = highlight_payload(link_index, selection)
    table = schedule_table_rows(schedule, link_index)
    detail_key = selection.link_id or selection.mark
    detail = mark_detail(schedule, detail_key, link_index)

    discrepancies = build_discrepancies(schedule, drawing, link_index, review)

    drawing_payload: dict[str, Any] | None = None
    svg = None
    layers: list[dict] = []
    camera_box = None
    if drawing is not None:
        visibility = layer_visibility(drawing, layer_overrides)
        layers = layer_payload(drawing, visibility)
        cam, fit = build_fit(drawing, layers_on=visibility)
        camera_box = cam.view_box()
        drawing_payload = {
            "source_path": drawing.source_path,
            "source_format": drawing.source_format,
            "units_hint": drawing.units_hint,
            "unit_scale": (
                drawing.unit_scale.model_dump(mode="json")
                if drawing.unit_scale is not None
                else None
            ),
            "stats": dict(drawing.stats),
            "summary": drawing.summary(),
            "xrefs": list(drawing.xrefs),
            "entity_count": len(drawing.entities),
            "view_box": camera_box,
            "fit": fit,
        }
        if include_svg:
            svg = render_svg(
                drawing,
                highlight=highlight,
                layer_overrides=layer_overrides,
                camera=cam,
            )

    return {
        "schema_version": 1,
        "drawing": drawing_payload,
        "schedule": {
            "project_name": schedule.project_name,
            "project_code": schedule.project_code,
            "status": schedule.status,
            "total_bars": schedule.total_bars,
            "total_weight_kg": schedule.total_weight_kg,
            "total_declared_weight_kg": schedule.total_declared_weight_kg,
            "source_file_weight_kg": schedule.source_file_weight_kg,
            "marks_count": len(schedule.marks),
        },
        "link_index": link_index.to_dict(),
        "verification": verification,
        "table": table,
        "detail": detail,
        "selection": selection.to_dict(),
        "highlight": highlight,
        "layers": layers,
        "svg": svg,
        "view_box": camera_box,
        "read_only": is_read_only(schedule),
        "association": {
            "unlinked_marks": len(link_index.orphans_schedule),
            "cad_unassociated": len(link_index.orphans_cad),
        },
        "notice": fabrication_notice(schedule),
        "discrepancies": discrepancies,
        "trace": build_trace(
            schedule,
            link_index,
            (detail or {}).get("link_id"),
            drawing=drawing,
            discrepancies=discrepancies,
            verification=verification,
            review=review,
            plan_load=plan_load,
            versions=versions,
        ),
        "orphans": {
            "cad": list(link_index.orphans_cad),
            "schedule": list(link_index.orphans_schedule),
        },
    }
