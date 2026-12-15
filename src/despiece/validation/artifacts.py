"""Huellas SHA-256 de artefactos de aprobación (Excel/CSV/JSON)."""

from __future__ import annotations

import hashlib
from pathlib import Path

from despiece.models.schedule import Schedule

# Claves de sesión / download ↔ huella en approval_artifact_hashes
APPROVED_DOWNLOAD_KEYS = frozenset(
    {
        "aprobada_xlsx",
        "aprobada_json",
        "proveedor_xlsx",
        "proveedor_csv",
        "proveedor_json",
        "plan_corte_excel",
        "plan_corte_pdf",
        "plan_corte_csv",
        "plan_corte_json",
    }
)


def sha256_file(path: str | Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def bind_approval_artifacts(
    schedule: Schedule,
    artifacts: dict[str, str | Path],
    *,
    merge: bool = False,
) -> Schedule:
    """
    Registra SHA-256 de cada artefacto y re-firma el sello HMAC
    (las huellas quedan dentro de la evidencia de aprobación).

    merge=True conserva huellas ya registradas (p. ej. el plan de corte
    se añade después de la cartilla aprobada, sin borrar sus digest).
    """
    from despiece.validation.approval_seal import sign_approval_evidence

    hashes: dict[str, str] = dict(schedule.approval_artifact_hashes) if merge else {}
    for key, path in artifacts.items():
        key_s = str(key).strip()
        if not key_s:
            continue
        hashes[key_s] = sha256_file(path)
    schedule.approval_artifact_hashes = hashes
    schedule.approval_seal = sign_approval_evidence(schedule)
    return schedule


def assert_approval_artifact_file(
    schedule: Schedule,
    *,
    file_key: str,
    path: str | Path,
) -> str:
    """
    Exige cartilla approved íntegra + coincidencia SHA-256 del archivo.
    Devuelve el digest verificado.
    """
    from despiece.models.review import ReviewValidationError
    from despiece.validation.approval_seal import assert_approved_export_integrity

    status = (schedule.status or "").strip().lower()
    if status != "approved":
        raise ReviewValidationError(
            "La cartilla ya no está aprobada. "
            "No se permite descargar el plan de corte."
        )

    assert_approved_export_integrity(schedule)

    key = (file_key or "").strip()
    expected = (schedule.approval_artifact_hashes or {}).get(key, "").strip().lower()
    if not expected:
        raise ReviewValidationError(
            f"Sin huella de artefacto para '{key}'. "
            "Re-apruebe y regenere los archivos de salida."
        )
    if len(expected) != 64 or any(c not in "0123456789abcdef" for c in expected):
        raise ReviewValidationError(f"Huella de artefacto inválida para '{key}'.")

    actual = sha256_file(path)
    if actual != expected:
        raise ReviewValidationError(
            f"El archivo '{key}' no coincide con la huella de aprobación "
            "(posible alteración posterior). No se sirve la descarga."
        )
    return actual
