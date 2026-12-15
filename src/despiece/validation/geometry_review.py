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


def _figure_code(mark: Any) -> str:
    code = mark.figure.code
    return str(code.value if hasattr(code, "value") else code).strip()


def _positive_legs(mark: Any) -> dict[str, float]:
    found: dict[str, float] = {}
    for key, value in (mark.figure.legs or {}).items():
        try:
            number = float(value)
        except (TypeError, ValueError):
            continue
        if number > 0:
            found[str(key)] = number
    return found


def figure_snapshot(mark: Any) -> dict[str, Any]:
    """Huella de la figura real. No usa las notas."""
    legs = {key: round(value * 1000.0, 3) for key, value in sorted(_positive_legs(mark).items())}
    return {
        "figure": _figure_code(mark),
        "legs_mm": legs,
        "cut_length_m": round(float(mark.cut_length_m), 6),
    }


def mark_geometry_incomplete(mark: Any) -> bool:
    """Figura 51 con longitud de corte y menos de cuatro tramos.

    El criterio es la geometría guardada. Borrar un texto de las notas no la completa.
    """
    if _figure_code(mark) != "51":
        return False
    try:
        cut = float(mark.cut_length_m)
    except (TypeError, ValueError):
        return False
    if cut <= 0:
        return False
    return len(_positive_legs(mark)) < 4


def _resolution_matches(item: dict[str, Any], mark: Any) -> bool:
    if not _accepted(item):
        return False
    current = figure_snapshot(mark)
    recorded_legs = item.get("legs_mm") or {}
    if str(item.get("figure") or "") != current["figure"]:
        return False
    if dict(recorded_legs) != current["legs_mm"]:
        return False
    try:
        recorded_cut = float(item.get("cut_length_m"))
    except (TypeError, ValueError):
        return False
    return abs(recorded_cut - current["cut_length_m"]) <= 1e-6


def pending_geometry_marks(schedule: Any) -> list[str]:
    resolved = _resolutions(schedule)
    pending: list[str] = []
    for mark in schedule.marks:
        if not mark_geometry_incomplete(mark):
            continue
        item = resolved.get(mark.mark)
        if item is None or not _resolution_matches(item, mark):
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
    known = {item.mark: item for item in schedule.marks}
    mark_row = known.get(target)
    if mark_row is None:
        raise ReviewValidationError(f"La marca {target} no está en la cartilla.")
    if not mark_geometry_incomplete(mark_row):
        raise ReviewValidationError(
            f"La marca {target} no tiene una figura 51 incompleta en sus tramos."
        )
    snapshot = figure_snapshot(mark_row)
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
            "figure": snapshot["figure"],
            "legs_mm": snapshot["legs_mm"],
            "cut_length_m": snapshot["cut_length_m"],
        }
    )
    schedule.geometry_resolutions = kept
