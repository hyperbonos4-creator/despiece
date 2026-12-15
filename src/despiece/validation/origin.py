"""Procedencia de la cartilla, fuera de las notas y del texto descriptivo.

El tipo de origen se asigna al crear la cartilla y queda en un registro
firmado con HMAC. Editar el JSON no lo invierte: la firma deja de coincidir.
No se infiere leyendo marcas, notas ni el contenido de las barras.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import uuid
from datetime import UTC, datetime
from typing import Any

ORIGIN_DERIVED = "INTERPRETATION_DERIVED"
ORIGIN_BBS = "IMPORTED_BBS"

def _figure_code(mark: Any) -> str:
    code = mark.figure.code
    return str(code.value if hasattr(code, "value") else code)


def _norm_legs_mm(legs: dict[str, Any] | None) -> dict[str, float]:
    found: dict[str, float] = {}
    for key, value in (legs or {}).items():
        try:
            number = float(value)
        except (TypeError, ValueError):
            continue
        if number > 0:
            found[str(key)] = round(number, 3)
    return dict(sorted(found.items()))


def _opt_kg(value: Any) -> float | None:
    if value is None:
        return None
    return round(float(value), 6)


def _locations(points: Any) -> list[list[float]]:
    found = []
    for pair in points or []:
        found.append([round(float(pair[0]), 6), round(float(pair[1]), 6)])
    return found


def schedule_content_binding(schedule: Any) -> str:
    """Huella de la cartilla a la que pertenece el registro.

    Incluye el peso de origen y la traza (handles, referencias, edificio).
    No incluye notas ni tramos: resolver una figura 51 no reescribe el origen.
    """
    rows = []
    for mark in schedule.marks:
        rows.append(
            {
                "mark": mark.mark,
                "diameter": mark.diameter_code,
                "figure": _figure_code(mark),
                "cut_length_m": round(float(mark.cut_length_m), 6),
                "quantity": int(mark.quantity),
                "elements": sorted(mark.element_ids or []),
                "declared_weight_kg": _opt_kg(mark.declared_weight_kg),
                "cad_handles": list(mark.cad_handles or []),
                "source_refs": list(mark.source_refs or []),
                "locations_xy": _locations(mark.locations_xy),
            }
        )
    rows.sort(
        key=lambda row: (
            row["mark"],
            row["diameter"],
            row["cut_length_m"],
            row["quantity"],
        )
    )
    raw = json.dumps(
        {
            "project_name": schedule.project_name or "",
            "project_code": schedule.project_code or "",
            "building": schedule.building or "",
            "source_file_weight_kg": _opt_kg(schedule.source_file_weight_kg),
            "marks": rows,
        },
        sort_keys=True,
        ensure_ascii=False,
        separators=(",", ":"),
    )
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def geometry_baseline(schedule: Any) -> list[dict[str, Any]]:
    """Foto de los tramos de cada figura 51 en el momento de crear la cartilla."""
    rows = []
    for mark in schedule.marks:
        if _figure_code(mark) != "51":
            continue
        legs = {
            key: round(float(value) * 1000.0, 3)
            for key, value in (mark.figure.legs or {}).items()
            if value is not None and float(value) > 0
        }
        rows.append(
            {
                "mark": mark.mark,
                "figure": "51",
                "legs_mm": dict(sorted(legs.items())),
                "cut_length_m": round(float(mark.cut_length_m), 6),
            }
        )
    rows.sort(key=lambda row: row["mark"])
    return rows


def _baseline(items: Any) -> list[dict[str, Any]]:
    rows = []
    for item in items or []:
        if not isinstance(item, dict):
            continue
        rows.append(
            {
                "mark": str(item.get("mark") or ""),
                "figure": str(item.get("figure") or ""),
                "legs_mm": _norm_legs_mm(item.get("legs_mm") or {}),
                "cut_length_m": round(float(item.get("cut_length_m") or 0), 6),
            }
        )
    rows.sort(key=lambda row: row["mark"])
    return rows


def _canonical(record: dict[str, Any]) -> dict[str, Any]:
    return {
        "origin_type": str(record.get("origin_type") or ""),
        "source_interpretation_id": str(record.get("source_interpretation_id") or ""),
        "source_session_id": str(record.get("source_session_id") or ""),
        "project_id": str(record.get("project_id") or ""),
        "cad_refs": [str(item) for item in (record.get("cad_refs") or [])],
        "created_at": str(record.get("created_at") or ""),
        "original_schedule_id": str(record.get("original_schedule_id") or ""),
        "reconciliation_required": bool(record.get("reconciliation_required")),
        "content_binding": str(record.get("content_binding") or ""),
        "geometry_baseline": _baseline(record.get("geometry_baseline")),
    }


def _sign(record: dict[str, Any]) -> str:
    from despiece.models.review import ReviewValidationError
    from despiece.validation.approval_seal import require_approval_secret

    try:
        secret = require_approval_secret()
    except ReviewValidationError:
        return ""
    raw = json.dumps(
        _canonical(record),
        sort_keys=True,
        ensure_ascii=False,
        separators=(",", ":"),
    )
    return hmac.new(secret.encode("utf-8"), raw.encode("utf-8"), hashlib.sha256).hexdigest()


def attach_provenance(
    schedule: Any,
    *,
    origin_type: str,
    source_interpretation_id: str = "",
    source_session_id: str = "",
    project_id: str = "",
    cad_refs: list[str] | None = None,
    reconciliation_required: bool = False,
    original_schedule_id: str = "",
    created_at: str = "",
    content_binding: str | None = None,
    geometry_baseline_rows: list[dict[str, Any]] | None = None,
) -> None:
    """Graba el origen en la cartilla. Las notas no participan.

    `content_binding` y la foto de tramos quedan dentro del HMAC.
    Conservarlos (como hace la sesión) no cambia el origen.
    """
    record = _canonical(
        {
            "origin_type": origin_type,
            "source_interpretation_id": source_interpretation_id,
            "source_session_id": source_session_id,
            "project_id": project_id,
            "cad_refs": list(cad_refs or []),
            "created_at": created_at or datetime.now(UTC).isoformat(),
            "original_schedule_id": original_schedule_id or uuid.uuid4().hex,
            "reconciliation_required": reconciliation_required,
            "content_binding": content_binding
            if content_binding is not None
            else schedule_content_binding(schedule),
            "geometry_baseline": geometry_baseline_rows
            if geometry_baseline_rows is not None
            else geometry_baseline(schedule),
        }
    )
    record["seal"] = _sign(record)
    schedule.origin_type = origin_type
    schedule.provenance = record


def stamp_session(schedule: Any, session_id: str) -> None:
    """Completa la sesión web y vuelve a firmar. No cambia el origen ni la foto."""
    current = dict(schedule.provenance or {})
    if not current and not (schedule.origin_type or "").strip():
        return
    attach_provenance(
        schedule,
        origin_type=str(current.get("origin_type") or schedule.origin_type or ""),
        source_interpretation_id=str(current.get("source_interpretation_id") or ""),
        source_session_id=session_id,
        project_id=str(current.get("project_id") or ""),
        cad_refs=list(current.get("cad_refs") or []),
        reconciliation_required=bool(current.get("reconciliation_required")),
        original_schedule_id=str(current.get("original_schedule_id") or ""),
        created_at=str(current.get("created_at") or ""),
        content_binding=str(current.get("content_binding") or "") or None,
        geometry_baseline_rows=_baseline(current.get("geometry_baseline"))
        if "geometry_baseline" in current
        else None,
    )


def assert_provenance(schedule: Any) -> None:
    """La firma tiene que coincidir. Un origen reescrito no se acepta."""
    from despiece.models.review import ReviewValidationError

    origin = str(getattr(schedule, "origin_type", "") or "").strip()
    stored = dict(getattr(schedule, "provenance", None) or {})
    if not origin and not stored:
        return
    if origin not in {"", ORIGIN_DERIVED, ORIGIN_BBS}:
        raise ReviewValidationError(
            "PROVENANCE_TAMPERED: origin_type no es un origen conocido."
        )
    if not stored:
        raise ReviewValidationError(
            "PROVENANCE_TAMPERED: la cartilla declara origen sin registro de procedencia."
        )
    recorded = str(stored.get("origin_type") or "")
    if origin and recorded and origin != recorded:
        raise ReviewValidationError(
            "PROVENANCE_TAMPERED: origin_type no coincide con el registro firmado."
        )
    from despiece.validation.approval_seal import require_approval_secret

    require_approval_secret()
    seal = str(stored.get("seal") or "").strip().lower()
    if len(seal) != 64:
        raise ReviewValidationError(
            "PROVENANCE_TAMPERED: la procedencia no está sellada. "
            "No se infiere el origen desde las notas ni desde las barras."
        )
    expected = _sign(stored)
    if not expected or not hmac.compare_digest(seal, expected):
        raise ReviewValidationError(
            "PROVENANCE_TAMPERED: el registro de procedencia fue alterado."
        )


def provenance_authorizes_approval(schedule: Any) -> bool:
    """Solo un registro firmado, grabado al crear la cartilla, autoriza un sello nuevo.

    Un documento sin ese registro no se aprueba. No se rellena solo y no se
    deduce del contenido. Las cartillas ya selladas antes de este registro
    siguen verificándose: esta función no interviene en esa verificación.
    """
    origin = str(getattr(schedule, "origin_type", "") or "").strip()
    stored = dict(getattr(schedule, "provenance", None) or {})
    if origin not in {ORIGIN_DERIVED, ORIGIN_BBS} or not stored:
        return False
    assert_provenance(schedule)
    if str(stored.get("content_binding") or "") != schedule_content_binding(schedule):
        from despiece.models.review import ReviewValidationError

        raise ReviewValidationError(
            "PROVENANCE_TAMPERED: el registro de procedencia no corresponde a esta cartilla. "
            "No se puede trasladar de un archivo a otro."
        )
    return True


def is_derived(schedule: Any) -> bool:
    origin = str(getattr(schedule, "origin_type", "") or "").strip()
    stored = dict(getattr(schedule, "provenance", None) or {})
    if origin == ORIGIN_DERIVED or stored.get("origin_type") == ORIGIN_DERIVED:
        return True
    return bool(stored.get("reconciliation_required"))
