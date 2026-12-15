"""Validación de cantidades BBS."""

from __future__ import annotations

from despiece.bbs.rows import BbsRow
from despiece.validation.types import CheckResult, CheckSeverity, ValidationProfile


def check_quantities(rows: list[BbsRow], profile: ValidationProfile) -> list[CheckResult]:
    results: list[CheckResult] = []
    incoherent: list[dict] = []
    zero_total: list[str] = []

    for row in rows:
        if row.total <= 0:
            zero_total.append(row.mark)
        if (
            profile.require_members_qty_coherent
            and row.members is not None
            and row.qty_each is not None
            and row.members > 0
            and row.qty_each > 0
        ):
            expected = row.members * row.qty_each
            if expected != row.total:
                incoherent.append(
                    {
                        "mark": row.mark,
                        "members": row.members,
                        "qty_each": row.qty_each,
                        "expected": expected,
                        "total": row.total,
                    }
                )

    if zero_total:
        results.append(
            CheckResult(
                code="qty.zero_total",
                title="Cantidad total",
                severity=CheckSeverity.BLOCKED,
                message=f"{len(zero_total)} marca(s) con total ≤ 0.",
                details={"marks": zero_total[:50]},
            )
        )
    else:
        results.append(
            CheckResult(
                code="qty.zero_total",
                title="Cantidad total",
                severity=CheckSeverity.PASS,
                message="Todas las marcas tienen cantidad total > 0.",
            )
        )

    if incoherent:
        results.append(
            CheckResult(
                code="qty.members_x_each",
                title="Coherencia members × qty",
                severity=CheckSeverity.BLOCKED,
                message=(
                    f"{len(incoherent)} marca(s) con members×qty ≠ total. "
                    "No se puede aprobar sin corrección."
                ),
                details={"rows": incoherent[:50]},
            )
        )
    elif profile.require_members_qty_coherent:
        results.append(
            CheckResult(
                code="qty.members_x_each",
                title="Coherencia members × qty",
                severity=CheckSeverity.PASS,
                message="members × cantidad por miembro coincide con el total.",
            )
        )

    return results
