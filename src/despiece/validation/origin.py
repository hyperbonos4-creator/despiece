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

_FIELDS = (
    "origin_type",
    "source_interpretation_id",
    "source_session_id",
    "project_id",
    "cad_refs",
    "created_at",
    "original_schedule_id",
    "reconciliation_required",
)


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
) -> None:
    """Graba el origen en la cartilla. Las notas no participan."""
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
        }
    )
    record["seal"] = _sign(record)
    schedule.origin_type = origin_type
    schedule.provenance = record


def stamp_session(schedule: Any, session_id: str) -> None:
    """Completa la sesión web y vuelve a firmar. No cambia el origen."""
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
    return True


def is_derived(schedule: Any) -> bool:
    origin = str(getattr(schedule, "origin_type", "") or "").strip()
    stored = dict(getattr(schedule, "provenance", None) or {})
    if origin == ORIGIN_DERIVED or stored.get("origin_type") == ORIGIN_DERIVED:
        return True
    return bool(stored.get("reconciliation_required"))
