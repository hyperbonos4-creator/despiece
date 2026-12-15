"""Validación geométrica: compatibilidad figura ↔ dimensiones ↔ longitud de corte."""

from __future__ import annotations

from despiece.bbs.rows import BbsRow
from despiece.validation.types import CheckResult, CheckSeverity, ValidationProfile

_LEG_KEYS = ("A", "B", "C", "D", "E", "F", "G", "H", "J", "K")

# Mínimo de tramos nominados esperados por código de figura (BS8666 / BBS UK).
SHAPE_MIN_LEGS: dict[str, int] = {
    "00": 1,
    "01": 1,
    "11": 2,
    "15": 3,  # UK form (A,B,C típico)
    "21": 3,
    "23": 3,
    "29": 4,  # UK form (A–D típico)
    "31": 3,
    "32": 4,
    "41": 2,
    "42": 3,
    "47": 4,
    "51": 4,
    "98": 4,
    "9944": 6,
}


def check_geometry(rows: list[BbsRow], profile: ValidationProfile) -> list[CheckResult]:
    if not profile.validate_figure_geometry:
        return [
            CheckResult(
                code="geom.figure_compat",
                title="Geometría figura↔dims",
                severity=CheckSeverity.PASS,
                message="Validación geométrica desactivada en el perfil.",
            )
        ]

    incompat: list[dict] = []
    length_warn: list[dict] = []
    length_block: list[dict] = []
    shape51_review: list[dict] = []

    for row in rows:
        shape = (row.shape or "").strip() or "00"
        legs = _positive_legs(row)
        present = {key for key in _LEG_KEYS if getattr(row, key) not in (None, 0)}
        if shape == "51" and row.cut_mm > 0 and present == {"A", "B"}:
            shape51_review.append(
                {
                    "mark": row.mark,
                    "shape": shape,
                    "legs_present": ["A", "B"],
                    "cut_mm": row.cut_mm,
                    "note": (
                        "Longitud de corte de la cartilla. "
                        "No se inventan los tramos C y D. Requiere resolución del ingeniero."
                    ),
                }
            )
            continue
        min_legs = SHAPE_MIN_LEGS.get(shape)

        if min_legs is not None and len(legs) < min_legs:
            incompat.append(
                {
                    "mark": row.mark,
                    "shape": shape,
                    "legs_present": len(legs),
                    "legs_required": min_legs,
                    "leg_values_mm": legs,
                }
            )

        if row.cut_mm > 0 and legs:
            leg_sum = sum(legs)
            ratio = abs(leg_sum - row.cut_mm) / row.cut_mm
            detail = {
                "mark": row.mark,
                "shape": shape,
                "cut_mm": row.cut_mm,
                "legs_sum_mm": leg_sum,
                "rel_error": round(ratio, 4),
            }
            if ratio >= profile.geometry_length_block_tolerance:
                length_block.append(detail)
            elif ratio >= profile.geometry_length_tolerance:
                length_warn.append(detail)

    results: list[CheckResult] = []

    if shape51_review:
        results.append(
            CheckResult(
                code="geom.shape51_review",
                title="Figura 51 con tramos incompletos",
                severity=CheckSeverity.WARNING,
                message=(
                    f"{len(shape51_review)} estribo(s) figura 51 con solo A y B. "
                    "Se conserva la longitud de corte de la cartilla y no se inventan C ni D. "
                    "Quedan en REVIEW_REQUIRED hasta una resolución explícita del ingeniero."
                ),
                details={"rows": shape51_review[:50]},
            )
        )

    if incompat:
        results.append(
            CheckResult(
                code="geom.figure_compat",
                title="Figura incompatible con dimensiones",
                severity=CheckSeverity.BLOCKED,
                message=(
                    f"{len(incompat)} marca(s) con menos tramos de los requeridos "
                    "por su código de figura."
                ),
                details={"rows": incompat[:50]},
            )
        )
    else:
        results.append(
            CheckResult(
                code="geom.figure_compat",
                title="Figura incompatible con dimensiones",
                severity=CheckSeverity.PASS,
                message="Las dimensiones nominadas son compatibles con cada figura.",
            )
        )

    if length_block:
        results.append(
            CheckResult(
                code="geom.cut_vs_legs",
                title="Longitud vs suma de tramos",
                severity=CheckSeverity.BLOCKED,
                message=(
                    f"{len(length_block)} marca(s) con |suma tramos − corte| "
                    f"≥ {profile.geometry_length_block_tolerance:.0%} (geométrica inválida)."
                ),
                details={"rows": length_block[:50]},
            )
        )
    elif length_warn:
        results.append(
            CheckResult(
                code="geom.cut_vs_legs",
                title="Longitud vs suma de tramos",
                severity=CheckSeverity.WARNING,
                message=(
                    f"{len(length_warn)} marca(s) con diferencia notable entre "
                    "suma de tramos y longitud de corte (ganchos/radios o error)."
                ),
                details={"rows": length_warn[:50]},
            )
        )
    else:
        results.append(
            CheckResult(
                code="geom.cut_vs_legs",
                title="Longitud vs suma de tramos",
                severity=CheckSeverity.PASS,
                message="Suma de tramos coherente con longitud de corte (tolerancia del perfil).",
            )
        )

    return results


def _positive_legs(row: BbsRow) -> list[float]:
    values: list[float] = []
    for key in _LEG_KEYS:
        value = getattr(row, key)
        if value is not None and float(value) > 0:
            values.append(float(value))
    return values
