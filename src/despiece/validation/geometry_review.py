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
        row_id = str(item.get("row_id") or "").strip()
        mark = str(item.get("mark") or "").strip()
        key = row_id or mark
        if key:
            found[key] = item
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


def figure_snapshot(mark: Any, index: int) -> dict[str, Any]:
    """Geometría canónica de la fila. No usa las notas."""
    from despiece.models.reconciliation import canonical_mark_record, geometry_part

    row = canonical_mark_record(mark, index)
    part = geometry_part(row)
    return {
        "row_id": row["row_id"],
        "mark": row["mark"],
        "figure": part["geometry"]["figure"],
        "cut_length_m": part["cut_length_m"],
        "geometry": part["geometry"],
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


def _schedule_identity(schedule: Any) -> dict[str, str]:
    """Identidad tomada de la cartilla, no del JSON de la resolución."""
    provenance = schedule.provenance or {}
    return {
        "original_schedule_id": str(provenance.get("original_schedule_id") or ""),
        "content_binding": str(provenance.get("content_binding") or ""),
    }


def _geometry_from_item(item: dict[str, Any]) -> dict[str, Any]:
    from despiece.models.reconciliation import geometry_part

    return geometry_part(
        {
            "cut_length_m": item.get("cut_length_m"),
            "geometry": item.get("geometry") or {},
        }
    )


def _resolution_payload(item: dict[str, Any], schedule: Any) -> dict[str, Any]:
    part = _geometry_from_item(item)
    payload = {
        "row_id": str(item.get("row_id") or ""),
        "mark": str(item.get("mark") or ""),
        "action": str(item.get("action") or ""),
        "reviewer": str(item.get("reviewer") or ""),
        "reason": str(item.get("reason") or ""),
        "timestamp": str(item.get("timestamp") or ""),
        "figure": str(item.get("figure") or part["geometry"].get("figure") or ""),
        "cut_length_m": part["cut_length_m"],
        "geometry": part["geometry"],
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
    if str(recorded.get("row_id") or "") != str(current.get("row_id") or ""):
        return False
    if str(recorded.get("figure") or "") != str(current.get("figure") or ""):
        return False
    return _geometry_from_item(recorded) == _geometry_from_item(current)


def _imported_row(schedule: Any, row_id: str) -> dict[str, Any] | None:
    from despiece.models.reconciliation import normalize_schedule_document

    document = (schedule.provenance or {}).get("imported_document")
    if not isinstance(document, dict):
        return None
    for row in normalize_schedule_document(document)["marks"]:
        if row["row_id"] == row_id:
            return row
    return None


def _positive_leg_count(mark: Any) -> int:
    return len(_positive_legs(mark))


def mark_requires_resolution(schedule: Any, mark: Any) -> bool:
    """Hace falta resolución si la figura 51 nació incompleta o su geometría cambió.

    El criterio es la geometría canónica, no un texto de las notas.
    Añadir tramos o cambiar un gancho no convierte la figura en aprobable por sí solo.
    """
    if _figure_code(mark) != "51":
        return False
    try:
        if float(mark.cut_length_m) <= 0:
            return False
    except (TypeError, ValueError):
        return False
    index = next(
        (position for position, item in enumerate(schedule.marks) if item is mark),
        None,
    )
    if index is None:
        index = next(
            (position for position, item in enumerate(schedule.marks) if item.mark == mark.mark),
            0,
        )
    current = figure_snapshot(mark, index)
    imported = _imported_row(schedule, current["row_id"])
    if imported is None or _geometry_from_item(imported) != _geometry_from_item(current):
        return True
    return _positive_leg_count(mark) < 4


def _resolution_matches(item: dict[str, Any], mark: Any, schedule: Any, index: int) -> bool:
    if not _accepted(item) or not _resolution_seal_ok(item, schedule):
        return False
    return _same_snapshot(item, figure_snapshot(mark, index))


def pending_geometry_marks(schedule: Any) -> list[str]:
    resolved = _resolutions(schedule)
    pending: list[str] = []
    for index, mark in enumerate(schedule.marks):
        if not mark_requires_resolution(schedule, mark):
            continue
        current = figure_snapshot(mark, index)
        item = resolved.get(current["row_id"]) or resolved.get(mark.mark)
        if item is None or not _resolution_matches(item, mark, schedule, index):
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


def _row_index(schedule: Any, mark: str, row_id: str = "") -> tuple[int, Any]:
    from despiece.models.review import ReviewValidationError
    from despiece.models.schedule import effective_link_id

    wanted_row = row_id.strip()
    wanted_mark = mark.strip()
    matches: list[tuple[int, Any]] = []
    for index, item in enumerate(schedule.marks):
        identity = effective_link_id(item, index)
        if wanted_row and identity != wanted_row:
            continue
        if wanted_mark and item.mark != wanted_mark and not wanted_row:
            continue
        if wanted_row or item.mark == wanted_mark:
            matches.append((index, item))
    if wanted_row and wanted_mark:
        matches = [
            pair
            for pair in matches
            if pair[1].mark == wanted_mark
            and effective_link_id(pair[1], pair[0]) == wanted_row
        ]
    if not matches:
        label = wanted_row or wanted_mark or "(sin fila)"
        raise ReviewValidationError(f"La fila {label} no está en la cartilla.")
    if len(matches) > 1:
        raise ReviewValidationError(
            "Hay varias filas con esa marca. Indique el row_id. "
            "La resolución de una fila no autoriza la otra."
        )
    return matches[0]


def accept_cut_length(
    schedule: Any,
    mark: str,
    *,
    reviewer: str,
    reason: str,
    row_id: str = "",
) -> None:
    """Registra que el ingeniero acepta la geometría ya escrita.

    No añade tramos ni cambia ganchos, ángulos o longitud.
    """
    from despiece.models.review import ReviewValidationError

    if not mark.strip() and not row_id.strip():
        raise ReviewValidationError("Indique la marca o la fila a resolver.")
    if not reviewer.strip() or not reason.strip():
        raise ReviewValidationError(
            "La resolución exige revisor y motivo. No se inventan tramos."
        )
    index, mark_row = _row_index(schedule, mark, row_id)
    if not mark_requires_resolution(schedule, mark_row):
        raise ReviewValidationError(
            f"La marca {mark_row.mark} no tiene una figura 51 pendiente de resolución."
        )
    snapshot = figure_snapshot(mark_row, index)
    record = {
        "row_id": snapshot["row_id"],
        "mark": mark_row.mark,
        "action": ACCEPT_CUT,
        "reviewer": reviewer.strip(),
        "reason": reason.strip(),
        "timestamp": datetime.now(UTC).isoformat(),
        "figure": snapshot["figure"],
        "cut_length_m": snapshot["cut_length_m"],
        "geometry": snapshot["geometry"],
    }
    record["seal"] = sign_resolution(record, schedule)
    kept = [
        item
        for item in (schedule.geometry_resolutions or [])
        if str(item.get("row_id") or item.get("mark") or "") != snapshot["row_id"]
    ]
    kept.append(record)
    schedule.geometry_resolutions = kept


def _correction_payload(item: dict[str, Any], schedule: Any) -> dict[str, Any]:
    payload = {
        "row_id": str(item.get("row_id") or ""),
        "mark": str(item.get("mark") or ""),
        "reviewer": str(item.get("reviewer") or ""),
        "reason": str(item.get("reason") or ""),
        "evidence": str(item.get("evidence") or ""),
        "timestamp": str(item.get("timestamp") or ""),
        "previous": _geometry_from_item(
            {"cut_length_m": (item.get("previous") or {}).get("cut_length_m"),
             "geometry": (item.get("previous") or {}).get("geometry") or {}}
        ),
        "accepted": _geometry_from_item(
            {"cut_length_m": (item.get("accepted") or {}).get("cut_length_m"),
             "geometry": (item.get("accepted") or {}).get("geometry") or {}}
        ),
    }
    payload.update(_schedule_identity(schedule))
    return payload


def sign_correction(item: dict[str, Any], schedule: Any) -> str:
    """HMAC de la corrección para esta cartilla y esta geometría."""
    from despiece.validation.approval_seal import require_approval_secret

    secret = require_approval_secret().encode("utf-8")
    raw = json.dumps(
        _correction_payload(item, schedule),
        sort_keys=True,
        ensure_ascii=False,
        separators=(",", ":"),
    )
    return hmac.new(secret, raw.encode("utf-8"), hashlib.sha256).hexdigest()


def _correction_seal_ok(item: dict[str, Any], schedule: Any) -> bool:
    seal = str(item.get("seal") or "").strip().lower()
    if len(seal) != 64:
        return False
    try:
        expected = sign_correction(item, schedule)
    except Exception:  # noqa: BLE001
        return False
    return hmac.compare_digest(seal, expected)


def correct_geometry(
    schedule: Any,
    mark: str,
    *,
    reviewer: str,
    reason: str,
    evidence: str,
    row_id: str = "",
) -> None:
    """Acepta la geometría actual de una fila. No reescribe la foto importada."""
    from despiece.models.reconciliation import canonical_schedule_document, identity_part
    from despiece.models.review import ReviewValidationError

    if not reviewer.strip() or not reason.strip() or not evidence.strip():
        raise ReviewValidationError(
            "La corrección exige responsable, motivo y evidencia. "
            "Reconocer un WARNING no cambia la geometría importada."
        )
    imported = (schedule.provenance or {}).get("imported_document")
    if not isinstance(imported, dict):
        raise ReviewValidationError(
            "GEOMETRY_CORRECTION_REQUIRED: esta cartilla no tiene foto geométrica "
            "de origen. Vuelva a importar el archivo."
        )
    index, mark_row = _row_index(schedule, mark, row_id)
    current = figure_snapshot(mark_row, index)
    original = _imported_row(schedule, current["row_id"])
    if original is None:
        raise ReviewValidationError(
            f"La fila {current['row_id']} no está en la geometría importada."
        )
    current_doc = canonical_schedule_document(schedule)
    if identity_part(imported) != identity_part(current_doc):
        raise ReviewValidationError(
            "PROVENANCE_TAMPERED: cambió la identidad o la traza de la cartilla. "
            "Una corrección geométrica no lo cubre."
        )
    previous = _geometry_from_item(original)
    accepted = _geometry_from_item(current)
    if previous == accepted:
        raise ReviewValidationError(
            f"La fila {mark_row.mark} sigue con la geometría importada. No hay nada que corregir."
        )
    record = {
        "row_id": current["row_id"],
        "mark": mark_row.mark,
        "reviewer": reviewer.strip(),
        "reason": reason.strip(),
        "evidence": evidence.strip(),
        "timestamp": datetime.now(UTC).isoformat(),
        "previous": previous,
        "accepted": accepted,
    }
    record["seal"] = sign_correction(record, schedule)
    history = list(schedule.geometry_corrections or [])
    history.append(record)
    schedule.geometry_corrections = history


def geometry_corrections_cover(schedule: Any, imported: dict[str, Any]) -> bool:
    """Cada fila cuya geometría cambió tiene una corrección firmada de esa geometría."""
    from despiece.models.reconciliation import canonical_schedule_document

    current = canonical_schedule_document(schedule)
    imported_rows = {row["row_id"]: row for row in imported.get("marks") or []}
    if set(imported_rows) != {row["row_id"] for row in current["marks"]}:
        return False
    for row in current["marks"]:
        original = imported_rows[row["row_id"]]
        if _geometry_from_item(original) == _geometry_from_item(row):
            continue
        if not _correction_covers(schedule, row, original):
            return False
    return True


def _correction_covers(schedule: Any, current: dict[str, Any], original: dict[str, Any]) -> bool:
    accepted = _geometry_from_item(current)
    previous = _geometry_from_item(original)
    for item in schedule.geometry_corrections or []:
        if not isinstance(item, dict):
            continue
        if str(item.get("row_id") or "") != str(current.get("row_id") or ""):
            continue
        if not _correction_seal_ok(item, schedule):
            continue
        if _geometry_from_item(item.get("previous") or {}) != previous:
            continue
        if _geometry_from_item(item.get("accepted") or {}) != accepted:
            continue
        if not str(item.get("reviewer") or "").strip():
            continue
        if not str(item.get("reason") or "").strip():
            continue
        if not str(item.get("evidence") or "").strip():
            continue
        return True
    return False
