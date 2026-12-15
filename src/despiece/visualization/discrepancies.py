"""Comparación CAD ↔ cartilla. No propone vínculos ni inventa cantidades."""

from __future__ import annotations

from typing import Any

from despiece.bbs.cad_attrs import extract_bbs_from_snapshot_attribs
from despiece.bbs.rows import BbsRow
from despiece.models.diameters import resolve_diameter
from despiece.models.drawing import DrawingSnapshot
from despiece.models.review import DecisionStatus, ReviewSession
from despiece.models.schedule import Schedule
from despiece.visualization.linking.index import LinkIndex

CODES = (
    "unlinked_mark",
    "cad_unassociated",
    "quantity",
    "diameter",
    "duplicate_link",
    "pending_review",
    "element_mismatch",
    "handle_missing",
)


def build_discrepancies(
    schedule: Schedule,
    drawing: DrawingSnapshot | None,
    link_index: LinkIndex,
    review: ReviewSession | None = None,
) -> dict[str, Any]:
    """Informe de diferencias comprobables. Un campo CAD vacío no es un conflicto."""
    items: list[dict[str, str]] = []
    rows = {
        row.cad_handle: row
        for row in extract_bbs_from_snapshot_attribs(
            drawing.entities if drawing is not None else []
        )
        if row.cad_handle
    }

    for link_id in link_index.orphans_schedule:
        entry = link_index.by_mark[link_id]
        items.append(
            _item(
                "unlinked_mark",
                entry.mark,
                "La marca no tiene handle ni coordenada en el plano.",
                link_id,
            )
        )
    for handle in link_index.orphans_cad:
        row = rows.get(handle)
        label = row.mark if row else handle
        items.append(
            _item(
                "cad_unassociated",
                label,
                f"La fila CAD {handle} no tiene marca en la cartilla.",
                "",
            )
        )

    # Handles que la cartilla conserva pero el plano ya no tiene. Solo se
    # comprueba si el plano trae handles: sin ellos no es verificable.
    drawing_handles = {
        str((entity.attributes or {}).get("handle") or "").strip()
        for entity in (drawing.entities if drawing is not None else [])
    } - {""}
    for link_id, entry in link_index.by_mark.items():
        if not drawing_handles:
            break
        for handle in entry.handles:
            if handle not in drawing_handles:
                items.append(
                    _item(
                        "handle_missing",
                        entry.mark,
                        f"La cartilla apunta al handle {handle}, que no existe en el plano.",
                        link_id,
                    )
                )

    for link_id, entry in link_index.by_mark.items():
        for handle in entry.handles:
            row = rows.get(handle)
            if row is None:
                continue
            items.extend(_compare_row(link_id, entry.mark, entry.element, entry.row, row))

    for handle, link_ids in link_index.by_handle.items():
        if len(link_ids) < 2:
            continue
        marks = ", ".join(link_index.by_mark[lid].mark for lid in link_ids if lid in link_index.by_mark)  # noqa: E501  # el enunciado no cabe en 100 sin cortar una palabra
        items.append(
            _item(
                "duplicate_link",
                handle,
                f"El mismo handle está asociado a más de una fila: {marks}.",
                link_ids[0],
            )
        )

    review_note = "Esta sesión no tiene decisiones de revisión por marca."
    if review is not None:
        review_note = ""
        pending_decisions = [
            decision
            for decision in review.decisions
            if decision.status == DecisionStatus.PENDING
        ]
        bare = [decision.element_id for decision in pending_decisions if not decision.proposal_id]
        ambiguous = {element_id for element_id in bare if bare.count(element_id) > 1}
        if ambiguous:
            review_note = (
                "Identidad sin resolver para "
                + ", ".join(sorted(ambiguous))
                + ". No se migran por element_id."
            )
        pending = {
            decision.element_id
            for decision in pending_decisions
            if decision.element_id not in ambiguous
        }
        seen: set[str] = set()
        for link_id, entry in link_index.by_mark.items():
            if not entry.element or entry.element not in pending or entry.element in seen:
                continue
            seen.add(entry.element)
            items.append(
                _item(
                    "pending_review",
                    entry.element,
                    "El elemento sigue en decisión pendiente.",
                    link_id,
                )
            )

    counts = {code: sum(1 for item in items if item["code"] == code) for code in CODES}
    conflicts = sum(1 for item in items if item["severity"] == "conflict")
    return {
        "counts": counts,
        "conflicts": conflicts,
        "to_review": len(items) - conflicts,
        "review_note": review_note,
        "items": items,
    }


def _compare_row(
    link_id: str,
    mark: str,
    element: str,
    row_data: dict[str, Any],
    cad: BbsRow,
) -> list[dict[str, str]]:
    found: list[dict[str, str]] = []
    schedule_qty = _schedule_quantity(row_data)
    cad_qty = _cad_quantity(cad)
    if schedule_qty is not None and cad_qty is not None and schedule_qty != cad_qty:
        found.append(
            _item(
                "quantity",
                mark,
                f"Cartilla {schedule_qty} barras; el plano dice {cad_qty}.",
                link_id,
            )
        )
    schedule_size = str(row_data.get("diameter") or "")
    if schedule_size and _diameters_conflict(schedule_size, cad.size):
        found.append(
            _item(
                "diameter",
                mark,
                f"Cartilla {schedule_size}; el plano dice {cad.size}.",
                link_id,
            )
        )
    if _element_conflict(element, cad.element):
        found.append(
            _item(
                "element_mismatch",
                mark,
                f"Cartilla {element}; el plano dice {cad.element}.",
                link_id,
            )
        )
    return found


def _schedule_quantity(row_data: dict[str, Any]) -> int | None:
    raw = row_data.get("quantity")
    if raw is None:
        return None
    try:
        return int(raw)
    except (TypeError, ValueError):
        return None


def _cad_quantity(row: BbsRow) -> int | None:
    if row.total > 0:
        return int(row.total)
    if row.members and row.qty_each:
        return int(row.members * row.qty_each)
    if row.qty_each:
        return int(row.qty_each)
    return None


def _diameters_conflict(schedule_code: str, cad_size: str) -> bool:
    if not cad_size.strip():
        return False
    try:
        left = resolve_diameter(schedule_code).nominal_mm
        right = resolve_diameter(cad_size).nominal_mm
    except ValueError:
        return schedule_code.strip().lower() != cad_size.strip().lower()
    return abs(left - right) > 0.01


def _element_conflict(schedule_element: str, cad_element: str) -> bool:
    if not schedule_element.strip() or not cad_element.strip():
        return False
    return schedule_element.strip().lower() != cad_element.strip().lower()


# "conflict": el CAD y la cartilla dicen cosas distintas (hay que resolver).
# "review": falta información o decisión; no hay contradicción comprobada.
SEVERITY = {
    "quantity": "conflict",
    "diameter": "conflict",
    "duplicate_link": "conflict",
    "element_mismatch": "conflict",
    "handle_missing": "conflict",
    "unlinked_mark": "review",
    "cad_unassociated": "review",
    "pending_review": "review",
}


def _item(code: str, subject: str, detail: str, link_id: str) -> dict[str, str]:
    return {
        "code": code,
        "severity": SEVERITY[code],
        "subject": subject,
        "detail": detail,
        "link_id": link_id,
    }
