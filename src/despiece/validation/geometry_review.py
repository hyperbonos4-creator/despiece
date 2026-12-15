"""Figuras importadas con longitud de corte y tramos incompletos.

La longitud sale de la cartilla. No se inventan los tramos que faltan.
La aprobación exige una resolución explícita del ingeniero; reconocer
un WARNING no basta.
"""

from __future__ import annotations

import hashlib
import hmac
import json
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


def _norm_legs(legs: dict[str, Any] | None) -> dict[str, float]:
    found: dict[str, float] = {}
    for key, value in (legs or {}).items():
        try:
            number = float(value)
        except (TypeError, ValueError):
            continue
        found[str(key)] = round(number, 3)
    return dict(sorted(found.items()))


def _schedule_identity(schedule: Any) -> dict[str, str]:
    """Identidad tomada de la cartilla, no del JSON de la resolución."""
    provenance = schedule.provenance or {}
    return {
        "original_schedule_id": str(provenance.get("original_schedule_id") or ""),
        "content_binding": str(provenance.get("content_binding") or ""),
    }


def _resolution_payload(item: dict[str, Any], schedule: Any) -> dict[str, Any]:
    try:
        cut = round(float(item.get("cut_length_m") or 0), 6)
    except (TypeError, ValueError):
        cut = 0.0
    payload = {
        "mark": str(item.get("mark") or ""),
        "action": str(item.get("action") or ""),
        "reviewer": str(item.get("reviewer") or ""),
        "reason": str(item.get("reason") or ""),
        "timestamp": str(item.get("timestamp") or ""),
        "figure": str(item.get("figure") or ""),
        "legs_mm": _norm_legs(item.get("legs_mm") or {}),
        "cut_length_m": cut,
    }
    payload.update(_schedule_identity(schedule))
    return payload


def sign_resolution(item: dict[str, Any], schedule: Any) -> str:
    """HMAC de la resolución para esta cartilla. No vale en otra."""
    from despiece.validation.approval_seal import require_approval_secret

    secret = require_approval_secret().encode("utf-8")
    raw = json.dumps(
        _resolution_payload(item, schedule),
        sort_keys=True,
        ensure_ascii=False,
        separators=(",", ":"),
    )
    return hmac.new(secret, raw.encode("utf-8"), hashlib.sha256).hexdigest()


def _resolution_seal_ok(item: dict[str, Any], schedule: Any) -> bool:
    seal = str(item.get("seal") or "").strip().lower()
    if len(seal) != 64:
        return False
    try:
        expected = sign_resolution(item, schedule)
    except Exception:  # noqa: BLE001
        return False
    return hmac.compare_digest(seal, expected)


def _same_snapshot(recorded: dict[str, Any], current: dict[str, Any]) -> bool:
    if str(recorded.get("figure") or "") != current["figure"]:
        return False
    if _norm_legs(recorded.get("legs_mm") or {}) != current["legs_mm"]:
        return False
    try:
        cut = float(recorded.get("cut_length_m"))
    except (TypeError, ValueError):
        return False
    return abs(cut - current["cut_length_m"]) <= 1e-6


def _baseline_for(schedule: Any, mark_name: str) -> dict[str, Any] | None:
    rows = (schedule.provenance or {}).get("geometry_baseline") or []
    for item in rows:
        if isinstance(item, dict) and str(item.get("mark") or "") == mark_name:
            return item
    return None


def mark_requires_resolution(schedule: Any, mark: Any) -> bool:
    """Hace falta resolución si la figura 51 nació incompleta o los tramos cambiaron.

    Los tramos que ya traía la cartilla al importarla no se piden de nuevo.
    Añadir C o D después no convierte la figura en aprobable por sí solo.
    """
    if _figure_code(mark) != "51":
        return False
    try:
        if float(mark.cut_length_m) <= 0:
            return False
    except (TypeError, ValueError):
        return False
    current = figure_snapshot(mark)
    baseline = _baseline_for(schedule, mark.mark)
    if baseline is None or not _same_snapshot(baseline, current):
        return True
    return len(current["legs_mm"]) < 4


def _resolution_matches(item: dict[str, Any], mark: Any, schedule: Any) -> bool:
    if not _accepted(item) or not _resolution_seal_ok(item, schedule):
        return False
    return _same_snapshot(item, figure_snapshot(mark))


def pending_geometry_marks(schedule: Any) -> list[str]:
    resolved = _resolutions(schedule)
    pending: list[str] = []
    for mark in schedule.marks:
        if not mark_requires_resolution(schedule, mark):
            continue
        item = resolved.get(mark.mark)
        if item is None or not _resolution_matches(item, mark, schedule):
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
    if not mark_requires_resolution(schedule, mark_row):
        raise ReviewValidationError(
            f"La marca {target} no tiene una figura 51 pendiente de resolución."
        )
    snapshot = figure_snapshot(mark_row)
    record = {
        "mark": target,
        "action": ACCEPT_CUT,
        "reviewer": reviewer.strip(),
        "reason": reason.strip(),
        "timestamp": datetime.now(UTC).isoformat(),
        "figure": snapshot["figure"],
        "legs_mm": snapshot["legs_mm"],
        "cut_length_m": snapshot["cut_length_m"],
    }
    record["seal"] = sign_resolution(record, schedule)
    kept = [
        item
        for item in (schedule.geometry_resolutions or [])
        if str(item.get("mark") or "") != target
    ]
    kept.append(record)
    schedule.geometry_resolutions = kept
