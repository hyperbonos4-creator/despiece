"""Validación de procedencia / trazabilidad de filas."""

from __future__ import annotations

from despiece.bbs.rows import BbsRow
from despiece.validation.types import CheckResult, CheckSeverity, ValidationProfile


def check_provenance(rows: list[BbsRow], profile: ValidationProfile) -> list[CheckResult]:
    results: list[CheckResult] = []
    if not profile.require_source:
        return [
            CheckResult(
                code="prov.source",
                title="Procedencia",
                severity=CheckSeverity.PASS,
                message="Comprobación de procedencia desactivada en el perfil.",
            )
        ]

    missing = [r.mark for r in rows if not (r.source or "").strip()]
    sources: dict[str, int] = {}
    for row in rows:
        key = row.source or "unknown"
        sources[key] = sources.get(key, 0) + 1

    if missing:
        results.append(
            CheckResult(
                code="prov.source",
                title="Procedencia",
                severity=CheckSeverity.WARNING,
                message=f"{len(missing)} fila(s) sin origen (cad|sdi|merged).",
                details={"marks": missing[:50], "sources": sources},
            )
        )
    else:
        results.append(
            CheckResult(
                code="prov.source",
                title="Procedencia",
                severity=CheckSeverity.PASS,
                message=f"Origen verificable en todas las filas: {sources}",
                details={"sources": sources},
            )
        )

    return results
