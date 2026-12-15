"""Validación de pesos: calculado, declarado por marca y peso de archivo."""

from __future__ import annotations

from despiece.models.schedule import Schedule
from despiece.validation.types import CheckResult, CheckSeverity, ValidationProfile


def check_weights(schedule: Schedule, profile: ValidationProfile) -> list[CheckResult]:
    """
    Distingue siempre tres conceptos:
    1. calculated — tabla interna × longitudes
    2. declared — suma Weight_-_CUT por marca (si existe)
    3. source_file — peso global del archivo (comentario SDI, etc.)
    """
    results: list[CheckResult] = []
    recon = schedule.weight_reconciliation()
    calculated = float(recon["calculated_kg"] or 0)
    declared = recon.get("declared_kg")
    file_w = recon.get("source_file_kg")
    marks_with_decl = [m for m in schedule.marks if m.declared_weight_kg is not None]
    by_mark = recon.get("by_mark") or []
    by_diameter = recon.get("by_diameter") or []

    # --- Cobertura de pesos ---
    if marks_with_decl:
        results.append(
            CheckResult(
                code="weight.per_mark",
                title="Peso declarado por marca",
                severity=CheckSeverity.PASS,
                message=(
                    f"{len(marks_with_decl)}/{len(schedule.marks)} marca(s) con "
                    f"Weight_-_CUT. Suma declarado={float(declared):.2f} kg."
                ),
                details={
                    "marks_with_declared": len(marks_with_decl),
                    "marks_total": len(schedule.marks),
                    "declared_kg": declared,
                    "by_mark": by_mark,
                    "by_diameter": by_diameter,
                },
            )
        )
    elif file_w is not None and profile.warn_file_weight_without_per_mark:
        results.append(
            CheckResult(
                code="weight.per_mark",
                title="Peso declarado por marca",
                severity=CheckSeverity.WARNING,
                message=(
                    f"Solo hay peso global de archivo ({float(file_w):.2f} kg). "
                    "No hay Weight_-_CUT por marca en la cartilla. "
                    "Fusionar DXF/DWG con atributos BBS o no confundir archivo con declarado."
                ),
                details={
                    "calculated_kg": calculated,
                    "declared_kg": None,
                    "source_file_kg": file_w,
                    "by_mark": [],
                    "by_diameter": by_diameter,
                },
            )
        )
    else:
        results.append(
            CheckResult(
                code="weight.per_mark",
                title="Peso declarado por marca",
                severity=CheckSeverity.WARNING,
                message=(
                    f"Solo peso calculado ({calculated:.2f} kg). "
                    "Sin Weight_-_CUT por marca ni peso de archivo."
                ),
                details={"calculated_kg": calculated, "declared_kg": None, "source_file_kg": None},
            )
        )

    # --- Conciliación vs mejor referencia disponible ---
    # Preferir declarado por marca; si no, peso de archivo (explícitamente etiquetado).
    if declared is not None:
        results.append(
            _delta_check(
                code="weight.declared_vs_calculated",
                title="Peso declarado (marcas) vs calculado",
                reference=float(declared),
                calculated=calculated,
                profile=profile,
                ref_label="declarado por marcas",
                extra={
                    "declared_kg": declared,
                    "source_file_kg": file_w,
                    "by_diameter": by_diameter,
                    "by_mark": by_mark,
                },
            )
        )
        if file_w is not None:
            file_delta = abs(float(file_w) - float(declared))
            if file_delta > 0.05:
                results.append(
                    CheckResult(
                        code="weight.declared_vs_file",
                        title="Peso declarado vs archivo",
                        severity=CheckSeverity.WARNING,
                        message=(
                            f"Suma por marcas ({float(declared):.2f}) ≠ peso archivo "
                            f"({float(file_w):.2f}); Δ={file_delta:.2f} kg."
                        ),
                        details={
                            "declared_kg": declared,
                            "source_file_kg": file_w,
                            "delta_kg": round(float(file_w) - float(declared), 2),
                        },
                    )
                )
            else:
                results.append(
                    CheckResult(
                        code="weight.declared_vs_file",
                        title="Peso declarado vs archivo",
                        severity=CheckSeverity.PASS,
                        message=(
                            f"Suma por marcas ({float(declared):.2f} kg) coincide con "
                            f"peso de archivo ({float(file_w):.2f} kg)."
                        ),
                        details={"declared_kg": declared, "source_file_kg": file_w},
                    )
                )
    elif file_w is not None:
        results.append(
            _delta_check(
                code="weight.file_vs_calculated",
                title="Peso archivo vs calculado",
                reference=float(file_w),
                calculated=calculated,
                profile=profile,
                ref_label="archivo origen",
                extra={
                    "declared_kg": None,
                    "source_file_kg": file_w,
                    "by_diameter": by_diameter,
                },
            )
        )

    return results


def _delta_check(
    *,
    code: str,
    title: str,
    reference: float,
    calculated: float,
    profile: ValidationProfile,
    ref_label: str,
    extra: dict,
) -> CheckResult:
    delta = abs(reference - calculated)
    pct = (delta / reference * 100.0) if reference else 0.0

    if delta >= profile.weight_block_kg or pct >= profile.weight_block_pct:
        severity = CheckSeverity.BLOCKED
        message = (
            f"Delta de peso {delta:.2f} kg ({pct:.3f}%) supera umbral de bloqueo "
            f"({profile.weight_block_kg} kg / {profile.weight_block_pct}%). "
            f"{ref_label}={reference:.2f} vs calculado={calculated:.2f}."
        )
    elif delta >= profile.weight_warning_kg or pct >= profile.weight_warning_pct:
        severity = CheckSeverity.WARNING
        message = (
            f"Delta de peso {delta:.2f} kg ({pct:.3f}%) requiere atención. "
            f"{ref_label}={reference:.2f} vs calculado={calculated:.2f}. "
            "No equivale a aprobación: el ingeniero debe decidir."
        )
    else:
        severity = CheckSeverity.PASS
        message = (
            f"Pesos coherentes: {ref_label}={reference:.2f} kg, "
            f"calculado={calculated:.2f} kg (Δ {delta:.2f} kg)."
        )

    return CheckResult(
        code=code,
        title=title,
        severity=severity,
        message=message,
        details={
            "calculated_kg": calculated,
            "reference_kg": reference,
            "delta_kg": round(reference - calculated, 2),
            "delta_pct": round(pct, 4),
            **extra,
        },
    )
