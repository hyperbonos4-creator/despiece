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
_MISSING = object()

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


def _binding_digest(document: dict[str, Any]) -> str:
    raw = json.dumps(document, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def schedule_content_binding(schedule: Any) -> str:
    """Huella de la cartilla viva.

    Cubre identidad, traza y geometría completa. No cubre las notas.
    La foto importada no se recalcula: vive en el registro firmado.
    """
    from despiece.models.reconciliation import canonical_schedule_document

    return _binding_digest(canonical_schedule_document(schedule))


def geometry_baseline(schedule: Any) -> list[dict[str, Any]]:
    """Foto geométrica de cada fila al crear la cartilla. Todas las figuras."""
    from despiece.models.reconciliation import canonical_schedule_document

    return [
        {
            "row_id": row["row_id"],
            "mark": row["mark"],
            "cut_length_m": row["cut_length_m"],
            "geometry": row["geometry"],
        }
        for row in canonical_schedule_document(schedule)["marks"]
    ]


def _baseline(items: Any) -> list[dict[str, Any]]:
    """Conserva la foto vieja (tramos de la 51) y la foto canónica nueva."""
    from despiece.models.reconciliation import normalize_geometry

    rows = []
    for item in items or []:
        if not isinstance(item, dict):
            continue
        if "geometry" in item:
            rows.append(
                {
                    "row_id": str(item.get("row_id") or ""),
                    "mark": str(item.get("mark") or ""),
                    "cut_length_m": round(float(item.get("cut_length_m") or 0), 6),
                    "geometry": normalize_geometry(item.get("geometry") or {}),
                }
            )
            continue
        rows.append(
            {
                "mark": str(item.get("mark") or ""),
                "figure": str(item.get("figure") or ""),
                "legs_mm": _norm_legs_mm(item.get("legs_mm") or {}),
                "cut_length_m": round(float(item.get("cut_length_m") or 0), 6),
            }
        )
    rows.sort(key=lambda row: (str(row.get("row_id") or ""), str(row.get("mark") or "")))
    return rows


def _canonical(record: dict[str, Any]) -> dict[str, Any]:
    from despiece.models.reconciliation import normalize_schedule_document

    payload: dict[str, Any] = {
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
    if "imported_document" in record and isinstance(record.get("imported_document"), dict):
        payload["imported_document"] = normalize_schedule_document(record["imported_document"])
    if "source_file_sha256" in record:
        payload["source_file_sha256"] = str(record.get("source_file_sha256") or "")
    if "source_file_name" in record:
        payload["source_file_name"] = str(record.get("source_file_name") or "")
    return payload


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
    imported_document: Any = _MISSING,
    source_file_sha256: Any = _MISSING,
    source_file_name: Any = _MISSING,
) -> None:
    """Graba el origen en la cartilla. Las notas no participan.

    La foto importada y el SHA-256 del archivo, si se conocen, quedan dentro
    del HMAC. Conservarlos (como hace la sesión) no reescribe el origen.
    """
    from despiece.models.reconciliation import canonical_schedule_document

    fields: dict[str, Any] = {
        "origin_type": origin_type,
        "source_interpretation_id": source_interpretation_id,
        "source_session_id": source_session_id,
        "project_id": project_id,
        "cad_refs": list(cad_refs or []),
        "created_at": created_at or datetime.now(UTC).isoformat(),
        "original_schedule_id": original_schedule_id or uuid.uuid4().hex,
        "reconciliation_required": reconciliation_required,
        "geometry_baseline": geometry_baseline_rows
        if geometry_baseline_rows is not None
        else geometry_baseline(schedule),
    }
    if imported_document is _MISSING:
        document = canonical_schedule_document(schedule)
        fields["imported_document"] = document
        fields["content_binding"] = (
            content_binding if content_binding is not None else _binding_digest(document)
        )
    elif isinstance(imported_document, dict):
        fields["imported_document"] = imported_document
        fields["content_binding"] = (
            content_binding if content_binding is not None else _binding_digest(imported_document)
        )
    else:
        fields["content_binding"] = content_binding or ""
    if source_file_sha256 is _MISSING:
        fields["source_file_sha256"] = ""
    elif source_file_sha256 is not None:
        fields["source_file_sha256"] = str(source_file_sha256)
    if source_file_name is _MISSING:
        fields["source_file_name"] = ""
    elif source_file_name is not None:
        fields["source_file_name"] = str(source_file_name)
    record = _canonical(fields)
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
        imported_document=current["imported_document"]
        if "imported_document" in current
        else None,
        source_file_sha256=current["source_file_sha256"]
        if "source_file_sha256" in current
        else None,
        source_file_name=current["source_file_name"] if "source_file_name" in current else None,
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
    from despiece.models.reconciliation import (
        canonical_schedule_document,
        identity_part,
        normalize_schedule_document,
    )
    from despiece.models.review import ReviewValidationError

    current = canonical_schedule_document(schedule)
    if str(stored.get("content_binding") or "") == _binding_digest(current):
        return True
    imported = stored.get("imported_document")
    if not isinstance(imported, dict):
        raise ReviewValidationError(
            "PROVENANCE_TAMPERED: el registro de procedencia no corresponde a esta cartilla. "
            "No se puede trasladar de un archivo a otro."
        )
    imported_norm = normalize_schedule_document(imported)
    if identity_part(imported_norm) != identity_part(current):
        raise ReviewValidationError(
            "PROVENANCE_TAMPERED: el registro de procedencia no corresponde a esta cartilla. "
            "No se puede trasladar de un archivo a otro."
        )
    from despiece.validation.geometry_review import geometry_corrections_cover

    if geometry_corrections_cover(schedule, imported_norm):
        return True
    raise ReviewValidationError(
        "GEOMETRY_CORRECTION_REQUIRED: la geometría no es la importada. "
        "Reconocer un WARNING no la acepta. Hace falta una corrección con "
        "responsable, motivo y evidencia, sin reescribir la foto original."
    )


def is_derived(schedule: Any) -> bool:
    origin = str(getattr(schedule, "origin_type", "") or "").strip()
    stored = dict(getattr(schedule, "provenance", None) or {})
    if origin == ORIGIN_DERIVED or stored.get("origin_type") == ORIGIN_DERIVED:
        return True
    return bool(stored.get("reconciliation_required"))
