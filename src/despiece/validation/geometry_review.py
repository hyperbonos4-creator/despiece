"""Figuras importadas con longitud de corte y tramos incompletos.

La longitud sale de la cartilla. No se inventan los tramos que faltan.
La aprobación exige una resolución explícita del ingeniero; reconocer
un WARNING no basta.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

REVIEW_TOKEN = "GEOMETRY_REVIEW_REQUIRED"
ACCEPT_CUT = "accept_cut_length"


def mark_needs_geometry_review(notes: str, detail: str) -> str:
    text = (notes or "").strip()
    flag = f"{REVIEW_TOKEN}: {detail}"
    if REVIEW_TOKEN in text:
        return text
    return f"{text}; {flag}" if text else flag


def _resolutions(schedule: Any) -> dict[str, dict[str, Any]]:
    found: dict[str, dict[str, Any]] = {}
    for item in schedule.geometry_resolutions or []:
        if not isinstance(item, dict):
            continue
        mark = str(item.get("mark") or "").strip()
        if mark:
            found[mark] = item
    return found


def _accepted(item: dict[str, Any]) -> bool:
    return (
        str(item.get("action") or "") == ACCEPT_CUT
        and bool(str(item.get("reviewer") or "").strip())
        and bool(str(item.get("reason") or "").strip())
    )


def pending_geometry_marks(schedule: Any) -> list[str]:
    resolved = _resolutions(schedule)
    pending: list[str] = []
    for mark in schedule.marks:
        if REVIEW_TOKEN not in (mark.notes or ""):
            continue
        item = resolved.get(mark.mark)
        if item is None or not _accepted(item):
            pending.append(mark.mark)
    return pending


def assert_geometry_resolved(schedule: Any) -> None:
    from despiece.models.review import ReviewValidationError

    pending = pending_geometry_marks(schedule)
    if pending:
        raise ReviewValidationError(
            "GEOMETRY_REVIEW_REQUIRED: hay figuras con longitud de corte de la cartilla "
            "y tramos sin declarar. No se inventan. Falta la resolución del ingeniero "
            f"en: {', '.join(pending)}."
        )


def accept_cut_length(
    schedule: Any,
    mark: str,
    *,
    reviewer: str,
    reason: str,
) -> None:
    """Registra que el ingeniero acepta la longitud de corte ya escrita.

    No añade tramos C/D ni cambia la figura.
    """
    from despiece.models.review import ReviewValidationError

    target = mark.strip()
    if not target:
        raise ReviewValidationError("Indique la marca a resolver.")
    if not reviewer.strip() or not reason.strip():
        raise ReviewValidationError(
            "La resolución exige revisor y motivo. No se inventan tramos."
        )
    known = {item.mark for item in schedule.marks}
    if target not in known:
        raise ReviewValidationError(f"La marca {target} no está en la cartilla.")
    flagged = [
        item.mark
        for item in schedule.marks
        if item.mark == target and REVIEW_TOKEN in (item.notes or "")
    ]
    if not flagged:
        raise ReviewValidationError(
            f"La marca {target} no está marcada como geometría por resolver."
        )
    kept = [
        item
        for item in (schedule.geometry_resolutions or [])
        if str(item.get("mark") or "") != target
    ]
    kept.append(
        {
            "mark": target,
            "action": ACCEPT_CUT,
            "reviewer": reviewer.strip(),
            "reason": reason.strip(),
            "timestamp": datetime.now(UTC).isoformat(),
        }
    )
    schedule.geometry_resolutions = kept
