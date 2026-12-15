"""
Sello criptográfico de aprobación (HMAC-SHA256).

SHA-256 del contenido detecta cambios si se conserva la huella.
El sello HMAC demuestra que la evidencia de aprobación fue emitida con
la clave del entorno (`DESPIECE_APPROVAL_SECRET`) y no puede falsificarse
recalculando hashes públicos.

Limitación documentada: la clave debe protegerse en el servidor/operación.
Identidad de plataforma y firma asimétrica quedan para Fase 4.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
from datetime import datetime
from typing import Any

from despiece.models.schedule import Schedule

APPROVAL_SECRET_ENV = "DESPIECE_APPROVAL_SECRET"
SEAL_V2 = "despiece.approval_seal.v2"
SEAL_V3 = "despiece.approval_seal.v3"
_MIN_SECRET_LEN = 16


def require_approval_secret() -> str:
    """Clave HMAC obligatoria para aprobar o exportar como APPROVED."""
    from despiece.models.review import ReviewValidationError

    secret = (os.environ.get(APPROVAL_SECRET_ENV) or "").strip()
    if len(secret) < _MIN_SECRET_LEN:
        raise ReviewValidationError(
            f"Falta {APPROVAL_SECRET_ENV} (mín. {_MIN_SECRET_LEN} caracteres). "
            "Sin clave no se puede emitir ni verificar un sello de aprobación."
        )
    return secret


def _approval_base(schedule: Schedule) -> dict[str, Any]:
    approved_at = schedule.approved_at
    if isinstance(approved_at, datetime):
        approved_at_s = approved_at.isoformat()
    else:
        approved_at_s = str(approved_at or "")
    artifacts = {
        str(k): str(v).strip().lower()
        for k, v in sorted((schedule.approval_artifact_hashes or {}).items())
        if str(k).strip() and str(v).strip()
    }
    return {
        "status": (schedule.status or "").strip().lower(),
        "project_name": schedule.project_name or "",
        "project_code": schedule.project_code or "",
        "reviewed_by": schedule.reviewed_by or "",
        "approved_at": approved_at_s,
        "approval_engine_version": schedule.approval_engine_version or "",
        "approval_content_hash": (schedule.approval_content_hash or "").strip().lower(),
        "approval_verification_hash": (
            schedule.approval_verification_hash or ""
        ).strip().lower(),
        "approval_verification_status": schedule.approval_verification_status or "",
        "artifact_hashes": artifacts,
    }


def approval_evidence_payload(schedule: Schedule) -> dict[str, Any]:
    """Registro canónico firmado al aprobar (y revalidado al exportar).

    Las cartillas ya selladas siguen en v2. Una aprobación con manifiesto
    de conciliación usa v3 y no reescribe esos sellos históricos.
    """
    payload = _approval_base(schedule)
    if (schedule.approval_seal_schema or "").strip() == SEAL_V3:
        from despiece.validation.reconciliation import manifest_hash

        payload["schema"] = SEAL_V3
        payload["reconciliation_manifest_hash"] = manifest_hash(
            schedule.reconciliation_manifest or {}
        )
        return payload
    payload["schema"] = SEAL_V2
    return payload


def sign_approval_evidence(schedule: Schedule, *, secret: str | None = None) -> str:
    """HMAC-SHA256 hex del registro de aprobación."""
    key = (secret if secret is not None else require_approval_secret()).encode("utf-8")
    raw = json.dumps(
        approval_evidence_payload(schedule),
        sort_keys=True,
        ensure_ascii=False,
        separators=(",", ":"),
    )
    return hmac.new(key, raw.encode("utf-8"), hashlib.sha256).hexdigest()


def _is_sha256_hex(value: str) -> bool:
    v = (value or "").strip().lower()
    return len(v) == 64 and all(c in "0123456789abcdef" for c in v)


def assert_approval_seal_valid(schedule: Schedule, *, secret: str | None = None) -> str:
    """
    Verifica el sello contra la evidencia actual de la cartilla.

    Bloquea:
    - sello ausente
    - digest de verificación inventado (aunque sea hex de 64)
    - revisor cambiado + content_hash recalculado sin clave
    """
    from despiece.models.review import ReviewValidationError

    # Exige clave también al verificar (no solo al firmar).
    if secret is None:
        require_approval_secret()

    from despiece.validation.origin import assert_provenance

    assert_provenance(schedule)

    stored = (schedule.approval_seal or "").strip().lower()
    if not stored:
        raise ReviewValidationError(
            "Cartilla approved sin approval_seal. No se exporta como fabricable."
        )
    if len(stored) != 64 or any(c not in "0123456789abcdef" for c in stored):
        raise ReviewValidationError("approval_seal inválido (se espera HMAC-SHA256 hex).")

    expected = sign_approval_evidence(schedule, secret=secret)
    if not hmac.compare_digest(stored, expected):
        raise ReviewValidationError(
            "Sello de aprobación inválido o evidencia alterada. "
            "Re-apruebe la cartilla con verificación vigente."
        )
    return expected


def assert_approved_export_integrity(schedule: Schedule) -> str:
    """
    Control central para **cualquier** salida que presente la cartilla como APPROVED.

    - Si `status != approved`: no-op (borradores siguen exportables).
    - Si `approved`: exige hashes, coincidencia de contenido y sello HMAC vigentes.
    Devuelve el content_hash actual (o "" si no está aprobada).
    """
    from despiece.models.review import ReviewValidationError
    from despiece.validation.engine import schedule_content_hash

    status = (schedule.status or "").strip().lower()
    if status != "approved":
        return ""

    approval_content = (schedule.approval_content_hash or "").strip().lower()
    approval_report = (schedule.approval_verification_hash or "").strip().lower()
    reviewer = (schedule.reviewed_by or "").strip()
    if (
        not approval_content
        or not approval_report
        or not reviewer
        or schedule.approved_at is None
    ):
        raise ReviewValidationError(
            "Cartilla marcada approved sin datos de aprobación completos "
            "(approval_content_hash, approval_verification_hash, "
            "reviewed_by, approved_at). No se exporta."
        )

    if not _is_sha256_hex(approval_content) or not _is_sha256_hex(approval_report):
        raise ReviewValidationError(
            "Evidencia de aprobación inválida: approval_content_hash y "
            "approval_verification_hash deben ser SHA-256 hex (64)."
        )

    from despiece.validation.origin import assert_provenance

    assert_provenance(schedule)
    content_hash = schedule_content_hash(schedule)
    if content_hash != approval_content:
        raise ReviewValidationError(
            "La cartilla cambió después de su aprobación. "
            "No se permite exportar como aprobada."
        )

    assert_approval_seal_valid(schedule)
    return content_hash
