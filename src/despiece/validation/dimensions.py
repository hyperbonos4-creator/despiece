"""Validación de dimensiones y figuras."""

from __future__ import annotations

from despiece.bbs.rows import BbsRow
from despiece.validation.types import CheckResult, CheckSeverity, ValidationProfile

_LEG_KEYS = ("A", "B", "C", "D", "E", "F", "G", "H", "J", "K")
_SHAPED = {"11", "21", "23", "31", "32", "41", "42", "47", "51", "98", "9944"}


def check_dimensions(rows: list[BbsRow], profile: ValidationProfile) -> list[CheckResult]:
    results: list[CheckResult] = []
    missing_cut: list[str] = []
    negative: list[dict] = []
    shaped_no_legs: list[dict] = []

    for row in rows:
        if profile.require_positive_cut and row.cut_mm <= 0:
            missing_cut.append(row.mark)

        for key in _LEG_KEYS:
            value = getattr(row, key)
            if value is not None and value < 0:
                negative.append({"mark": row.mark, "leg": key, "value": value})

        shape = (row.shape or "").strip()
        if profile.require_figure_legs_when_shaped and shape in _SHAPED:
            legs = [getattr(row, k) for k in _LEG_KEYS if getattr(row, k)]
            if not legs:
                shaped_no_legs.append({"mark": row.mark, "shape": shape})

    if missing_cut:
        results.append(
            CheckResult(
                code="dim.cut_length",
                title="Longitud de corte",
                severity=CheckSeverity.BLOCKED,
                message=f"{len(missing_cut)} marca(s) sin longitud de corte válida.",
                details={"marks": missing_cut[:50]},
            )
        )
    else:
        results.append(
            CheckResult(
                code="dim.cut_length",
                title="Longitud de corte",
                severity=CheckSeverity.PASS,
                message="Todas las marcas tienen longitud de corte > 0.",
            )
        )

    if negative:
        results.append(
            CheckResult(
                code="dim.negative_legs",
                title="Dimensiones negativas",
                severity=CheckSeverity.BLOCKED,
                message=f"{len(negative)} tramo(s) con valor negativo.",
                details={"rows": negative[:50]},
            )
        )
    else:
        results.append(
            CheckResult(
                code="dim.negative_legs",
                title="Dimensiones negativas",
                severity=CheckSeverity.PASS,
                message="No hay tramos con valor negativo.",
            )
        )

    if shaped_no_legs:
        results.append(
            CheckResult(
                code="dim.shaped_without_legs",
                title="Figura sin tramos",
                severity=CheckSeverity.WARNING,
                message=(
                    f"{len(shaped_no_legs)} figura(s) no rectas sin dimensiones A–K. "
                    "Revisar geometría de fabricación."
                ),
                details={"rows": shaped_no_legs[:50]},
            )
        )
    else:
        results.append(
            CheckResult(
                code="dim.shaped_without_legs",
                title="Figura sin tramos",
                severity=CheckSeverity.PASS,
                message="Figuras no rectas traen al menos un tramo nominado.",
            )
        )

    return results
