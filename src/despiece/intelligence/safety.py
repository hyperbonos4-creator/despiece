"""Reglas de seguridad: nada se inventa en silencio."""

from __future__ import annotations

from despiece.models.proposal import Confidence, ProposalWarning, WarningCode

# Cualquiera de estos obliga a revisión del ingeniero.
REVIEW_TRIGGER_CODES: set[WarningCode | str] = {
    WarningCode.MISSING_LENGTH,
    WarningCode.MISSING_SECTION,
    WarningCode.ASSUMED_COVER,
    WarningCode.ASSUMED_HOOKS,
    WarningCode.ASSUMED_BAR_COUNT,
    WarningCode.ASSUMED_SPACING,
    WarningCode.ASSUMED_BOTH_WAYS,
    WarningCode.ASSUMED_DIMENSION,
    WarningCode.ASSUMED_HEIGHT,
    WarningCode.AMBIGUOUS_TEXT,
    WarningCode.AMBIGUOUS_GEOMETRY,
    WarningCode.UNRELIABLE_UNITS,
    WarningCode.PROXIMITY_ONLY,
    WarningCode.NEEDS_REVIEW,
    # valores string por si llegan serializados
    "assumed_spacing",
    "assumed_dimension",
    "assumed_both_ways",
    "assumed_height",
    "missing_length",
    "missing_section",
    "assumed_cover",
    "assumed_hooks",
    "assumed_bar_count",
    "ambiguous_text",
    "ambiguous_geometry",
    "unreliable_units",
    "proximity_only",
    "needs_review",
}


def warning_triggers_review(code: WarningCode | str) -> bool:
    if isinstance(code, WarningCode):
        return code in REVIEW_TRIGGER_CODES or code.value in REVIEW_TRIGGER_CODES
    return str(code) in REVIEW_TRIGGER_CODES


def proposal_needs_review(
    *,
    confidence: Confidence,
    assumptions: list[str],
    warnings: list[ProposalWarning],
) -> bool:
    """
    Regla de oro: si hubo supuesto, dato faltante o ambigüedad → revisión obligatoria.
    """
    if assumptions:
        return True
    if confidence in {Confidence.LOW, Confidence.MANUAL}:
        return True
    return any(warning_triggers_review(w.code) for w in warnings)


def resolve_confidence(
    *,
    assumptions: list[str],
    warnings: list[ProposalWarning],
    data_complete: bool,
) -> Confidence:
    """
    HIGH solo si no hay supuestos ni advertencias de revisión y los datos están completos.
    """
    if assumptions or any(warning_triggers_review(w.code) for w in warnings):
        if any(
            w.code
            in {
                WarningCode.MISSING_LENGTH,
                WarningCode.MISSING_SECTION,
                "missing_length",
                "missing_section",
            }
            for w in warnings
        ):
            return Confidence.LOW
        return Confidence.MEDIUM
    if data_complete:
        return Confidence.HIGH
    return Confidence.MEDIUM


def record_warning(
    warnings: list[ProposalWarning],
    *,
    code: WarningCode | str,
    message: str,
    field: str | None = None,
    evidence: str = "",
    condition: str = "",
    resolution: str = "open",
) -> None:
    """Una advertencia sale del estado medido: código, campo, evidencia y condición."""
    warnings.append(
        ProposalWarning(
            code=code,
            message=message,
            field=field,
            evidence=evidence,
            condition=condition,
            resolution=resolution,
        )
    )


def assumed(
    code: WarningCode | str,
    message: str,
    *,
    field: str | None = None,
    assumptions: list[str],
    warnings: list[ProposalWarning],
    assumption_key: str,
    evidence: str = "",
) -> None:
    """Registra un supuesto explícito (sugerencia + revisión obligatoria)."""
    assumptions.append(assumption_key)
    record_warning(
        warnings,
        code=code,
        message=message,
        field=field,
        evidence=evidence,
        condition=assumption_key,
    )
