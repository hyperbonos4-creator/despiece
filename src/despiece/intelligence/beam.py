"""Propuesta de despiece para vigas a partir de anotaciones + geometría."""

from __future__ import annotations

import math
from dataclasses import dataclass

from despiece.geometry.figures_factory import closed_stirrup, straight
from despiece.intelligence.annotations import ParsedAnnotation, ParsedBars
from despiece.intelligence.safety import (
    assumed,
    proposal_needs_review,
    record_warning,
    resolve_confidence,
)
from despiece.models.bar import BarInstance
from despiece.models.proposal import (
    ElementProposal,
    ProposalWarning,
    WarningCode,
)


@dataclass
class BeamDefaults:
    """Parámetros por defecto (calibrables por proyecto / NSR)."""

    clear_cover_m: float = 0.04
    stirrup_diameter_fallback: str = "#3"
    bottom_qty_fallback: int = 4
    top_qty_fallback: int = 2
    longitudinal_hooks: str = "both"
    end_offset_m: float = 0.0  # resta a la luz libre si se conoce empotramiento


def propose_beam_despiece(
    parsed: ParsedAnnotation,
    *,
    length_m: float | None = None,
    source_refs: list[str] | None = None,
    defaults: BeamDefaults | None = None,
) -> ElementProposal:
    """
    Genera barras propuestas para una viga.

    Reglas MVP (explícitas y advertidas):
    - Longitud de longitudinales ≈ luz del elemento (o L del texto).
    - Estribos: cantidad ≈ floor(L / spacing) + 1.
    - Dimensión de estribo = (b - 2*recubrimiento) x (h - 2*recubrimiento).
    - Si falta cantidad de barras, se asume un default y se marca warning.
    """
    cfg = defaults or BeamDefaults()
    warnings: list[ProposalWarning] = []
    assumptions: list[str] = []
    bars: list[BarInstance] = []

    element_id = parsed.element_id or "V-?"
    span = length_m if length_m is not None else parsed.length_m

    if span is None:
        warnings.append(
            ProposalWarning(
                code=WarningCode.MISSING_LENGTH,
                message="No se encontró longitud de la viga; no se generaron longitudinales con medida confiable.",  # noqa: E501  # el enunciado no cabe en 100 sin cortar una palabra
                field="length_m",
            )
        )
    else:
        span = max(span - cfg.end_offset_m, 0.1)

    width = parsed.width_m
    height = parsed.height_m
    section_from_text = width is not None and height is not None
    suggested_width = None
    suggested_height = None
    if not section_from_text:
        suggested_width = 0.30
        suggested_height = 0.40
        assumed(
            WarningCode.MISSING_SECTION,
            "Falta sección (b x h) en el texto. Se sugiere 0.30x0.40 m solo como borrador; "
            "confirmar antes de aprobar.",
            field="section",
            assumptions=assumptions,
            warnings=warnings,
            assumption_key="section_suggested_0.30x0.40",
        )

    # Longitudinales inferiores / superiores
    for role, groups in (
        ("inferior", parsed.bottom_bars),
        ("superior", parsed.top_bars),
    ):
        for group in groups:
            bars.extend(
                _longitudinal_bars(
                    group,
                    role=role,
                    span=span,
                    element_id=element_id,
                    defaults=cfg,
                    warnings=warnings,
                    assumptions=assumptions,
                    source_refs=source_refs or [],
                )
            )

    # Sin etiqueta inf/sup no se inventa la posición por el orden del texto.
    if not parsed.bottom_bars and not parsed.top_bars and parsed.other_bars:
        record_warning(
            warnings,
            code=WarningCode.AMBIGUOUS_TEXT,
            message=(
                "Hay barras longitudinales sin posición inferior o superior. "
                "No se clasifican por el orden del texto."
            ),
            field="bars",
            evidence="; ".join(group.raw for group in parsed.other_bars),
            condition="longitudinal_without_position",
        )

    # Estribos. La sección sugerida no se usa para fabricar el estribo.
    if parsed.stirrups and span is not None and section_from_text:
        bars.append(
            _stirrup_bar(
                parsed,
                width=width,
                height=height,
                span=span,
                element_id=element_id,
                defaults=cfg,
                warnings=warnings,
                assumptions=assumptions,
                source_refs=source_refs or [],
            )
        )
    elif parsed.stirrups and not section_from_text:
        warnings.append(
            ProposalWarning(
                code=WarningCode.MISSING_SECTION,
                message="Hay estribos en el texto, pero la sección no está medida; no se genera el estribo.",  # noqa: E501  # el enunciado no cabe en 100 sin cortar una palabra
                field="section",
            )
        )
    elif parsed.stirrups and span is None:
        warnings.append(
            ProposalWarning(
                code=WarningCode.NEEDS_REVIEW,
                message="Hay estribos en el texto pero falta longitud para calcular cantidad.",
                field="stirrups",
            )
        )

    if any(b.notes in {"inferior", "superior"} for b in bars):
        assumed(
            WarningCode.ASSUMED_HOOKS,
            f"Ganchos longitudinales no están en el texto; se sugiere: {cfg.longitudinal_hooks}. "
            "Confirmar con el detalle estructural.",
            field="hooks",
            assumptions=assumptions,
            warnings=warnings,
            assumption_key=f"hooks_suggested_{cfg.longitudinal_hooks}",
        )

    warnings = dedupe_warnings(warnings)
    data_complete = bool(
        span is not None
        and parsed.width_m is not None
        and parsed.height_m is not None
        and (parsed.bottom_bars or parsed.top_bars)
        and parsed.stirrups
        and parsed.stirrups.spacing_m is not None
        and all(g.quantity is not None for g in [*parsed.bottom_bars, *parsed.top_bars])
        and not assumptions
    )
    confidence = resolve_confidence(
        assumptions=assumptions,
        warnings=warnings,
        data_complete=data_complete,
    )

    return ElementProposal(
        element_id=element_id,
        element_type="viga",
        source_text=parsed.raw,
        source_refs=source_refs or [],
        confidence=confidence,
        assumptions=assumptions,
        warnings=warnings,
        bars=bars,
        metadata={
            "width_m": width if section_from_text else None,
            "height_m": height if section_from_text else None,
            "suggested_width_m": suggested_width,
            "suggested_height_m": suggested_height,
            "length_m": span,
            "stirrup_spacing_m": parsed.stirrups.spacing_m if parsed.stirrups else None,
            "needs_review": proposal_needs_review(
                confidence=confidence,
                assumptions=assumptions,
                warnings=warnings,
            ),
        },
    )


def _longitudinal_bars(
    group: ParsedBars,
    *,
    role: str,
    span: float | None,
    element_id: str,
    defaults: BeamDefaults,
    warnings: list[ProposalWarning],
    assumptions: list[str],
    source_refs: list[str],
) -> list[BarInstance]:
    if span is None:
        return []

    qty = group.quantity
    if qty is None:
        qty = defaults.bottom_qty_fallback if role == "inferior" else defaults.top_qty_fallback
        assumed(
            WarningCode.ASSUMED_BAR_COUNT,
            f"Cantidad de barras {role} no indicada; se sugiere {qty}. Confirmar.",
            field=role,
            assumptions=assumptions,
            warnings=warnings,
            assumption_key=f"qty_suggested_{role}_{qty}",
        )

    return [
        BarInstance(
            diameter_code=group.diameter_code,
            figure=straight(span, hooks=defaults.longitudinal_hooks),
            quantity=qty,
            element_id=element_id,
            element_type="viga",
            source_ref=";".join(source_refs) or group.raw,
            notes=role,
        )
    ]


def _stirrup_bar(
    parsed: ParsedAnnotation,
    *,
    width: float,
    height: float,
    span: float,
    element_id: str,
    defaults: BeamDefaults,
    warnings: list[ProposalWarning],
    assumptions: list[str],
    source_refs: list[str],
) -> BarInstance:
    assert parsed.stirrups is not None
    cover = defaults.clear_cover_m
    assumed(
        WarningCode.ASSUMED_COVER,
        f"Recubrimiento libre no está en el texto; se sugiere {cover * 100:.0f} cm "
        "para dimensión de estribo. Confirmar.",
        field="cover",
        assumptions=assumptions,
        warnings=warnings,
        assumption_key=f"cover_suggested_{cover}",
    )

    inner_b = max(width - 2 * cover, 0.05)
    inner_h = max(height - 2 * cover, 0.05)
    spacing = parsed.stirrups.spacing_m or 0.20
    if parsed.stirrups.spacing_m is None:
        assumed(
            WarningCode.ASSUMED_SPACING,
            "Separación de estribos no indicada; se sugiere @20 cm. Confirmar.",
            field="stirrup_spacing",
            assumptions=assumptions,
            warnings=warnings,
            assumption_key="spacing_suggested_0.20",
        )

    # +1e-9 evita errores de punto flotante (ej. 5.8/0.2 → 28.999...)
    quantity = max(int(math.floor(span / spacing + 1e-9)) + 1, 2)
    return BarInstance(
        diameter_code=parsed.stirrups.diameter_code,
        figure=closed_stirrup(inner_b, inner_h),
        quantity=quantity,
        element_id=element_id,
        element_type="viga",
        source_ref=";".join(source_refs) or parsed.stirrups.raw,
        notes=f"estribos @{spacing * 100:.0f}cm",
    )


def dedupe_warnings(warnings: list[ProposalWarning]) -> list[ProposalWarning]:
    seen: set[tuple[str, str]] = set()
    out: list[ProposalWarning] = []
    for w in warnings:
        key = (str(w.code), w.message)
        if key in seen:
            continue
        seen.add(key)
        out.append(w)
    return out
