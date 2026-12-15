"""Validación de marcas y asociación a elementos."""

from __future__ import annotations

from collections import Counter

from despiece.bbs.rows import BbsRow
from despiece.validation.types import CheckResult, CheckSeverity, ValidationProfile


def check_marks_and_elements(
    rows: list[BbsRow], profile: ValidationProfile
) -> list[CheckResult]:
    results: list[CheckResult] = []
    marks = [r.mark for r in rows]
    counts = Counter(marks)
    duplicates = sorted([m for m, n in counts.items() if n > 1])

    if duplicates:
        severity = (
            CheckSeverity.BLOCKED
            if profile.block_duplicate_marks
            else CheckSeverity.WARNING
        )
        results.append(
            CheckResult(
                code="marks.duplicates",
                title="Marcas duplicadas",
                severity=severity,
                message=f"{len(duplicates)} marca(s) repetida(s): {', '.join(duplicates[:20])}",
                details={"marks": duplicates},
            )
        )
    else:
        results.append(
            CheckResult(
                code="marks.duplicates",
                title="Marcas duplicadas",
                severity=CheckSeverity.PASS,
                message="No hay marcas duplicadas.",
            )
        )

    missing_element = [r.mark for r in rows if not (r.element or "").strip()]
    if missing_element:
        if profile.block_missing_element:
            severity = CheckSeverity.BLOCKED
        elif profile.warn_missing_element:
            severity = CheckSeverity.WARNING
        else:
            severity = CheckSeverity.PASS
        if severity != CheckSeverity.PASS:
            results.append(
                CheckResult(
                    code="marks.missing_element",
                    title="Elemento estructural",
                    severity=severity,
                    message=(
                        f"{len(missing_element)} marca(s) sin elemento asociado "
                        "(FOUND/Pilar/etc.)."
                    ),
                    details={"marks": missing_element[:50]},
                )
            )
        else:
            results.append(
                CheckResult(
                    code="marks.missing_element",
                    title="Elemento estructural",
                    severity=CheckSeverity.PASS,
                    message="Asociación a elemento no exigida por el perfil.",
                )
            )
    else:
        results.append(
            CheckResult(
                code="marks.missing_element",
                title="Elemento estructural",
                severity=CheckSeverity.PASS,
                message="Todas las marcas tienen elemento asociado.",
            )
        )

    empty_shape = [r.mark for r in rows if not (r.shape or "").strip()]
    if empty_shape:
        results.append(
            CheckResult(
                code="marks.missing_shape",
                title="Código de figura",
                severity=CheckSeverity.WARNING,
                message=f"{len(empty_shape)} marca(s) sin Bend_Type/shape.",
                details={"marks": empty_shape[:50]},
            )
        )
    else:
        results.append(
            CheckResult(
                code="marks.missing_shape",
                title="Código de figura",
                severity=CheckSeverity.PASS,
                message="Todas las marcas conservan código de figura original.",
            )
        )

    return results
