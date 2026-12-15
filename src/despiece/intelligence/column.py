"""Propuesta de despiece para columnas."""

from __future__ import annotations

import math
from dataclasses import dataclass

from despiece.geometry.figures_factory import closed_stirrup, straight
from despiece.intelligence.annotations import ParsedAnnotation, ParsedBars
from despiece.intelligence.beam import dedupe_warnings
from despiece.intelligence.safety import (
    assumed,
    proposal_needs_review,
    record_warning,
    resolve_confidence,
)
from despiece.models.bar import BarInstance
from despiece.models.proposal import ElementProposal, ProposalWarning, WarningCode


@dataclass
class ColumnDefaults:
    clear_cover_m: float = 0.04
    longitudinal_qty_fallback: int = 8
    longitudinal_hooks: str = "both"
    default_height_m: float = 2.80


def propose_column_despiece(
    parsed: ParsedAnnotation,
    *,
    height_m: float | None = None,
    source_refs: list[str] | None = None,
    defaults: ColumnDefaults | None = None,
) -> ElementProposal:
    """Genera barras propuestas para una columna (sugerencias + revisión obligatoria)."""
    cfg = defaults or ColumnDefaults()
    warnings: list[ProposalWarning] = []
    assumptions: list[str] = []
    bars: list[BarInstance] = []

    element_id = parsed.element_id or "C-?"
    height = height_m if height_m is not None else parsed.length_m
    height_from_text = height is not None
    suggested_height = None

    if height is None:
        suggested_height = cfg.default_height_m
        assumed(
            WarningCode.ASSUMED_HEIGHT,
            f"No se encontró H=; se sugiere altura {suggested_height} m. Confirmar. "
            "No se crea una barra con esa altura.",
            field="height_m",
            assumptions=assumptions,
            warnings=warnings,
            assumption_key=f"height_suggested_{suggested_height}",
        )

    width = parsed.width_m
    depth = parsed.height_m
    section_from_text = width is not None and depth is not None
    suggested_width = None
    suggested_depth = None
    if not section_from_text:
        suggested_width = 0.40
        suggested_depth = 0.40
        assumed(
            WarningCode.MISSING_SECTION,
            "Falta sección de columna; se sugiere 0.40x0.40 m. Confirmar.",
            field="section",
            assumptions=assumptions,
            warnings=warnings,
            assumption_key="section_suggested_0.40x0.40",
        )

    long_groups = list(parsed.other_bars)
    long_groups.extend(parsed.bottom_bars)
    long_groups.extend(parsed.top_bars)

    if not long_groups:
        warnings.append(
            ProposalWarning(
                code=WarningCode.NEEDS_REVIEW,
                message="No se detectaron longitudinales en el texto de la columna.",
                field="bars",
            )
        )
    elif not height_from_text:
        warnings.append(
            ProposalWarning(
                code=WarningCode.MISSING_LENGTH,
                message="Hay longitudinales en el texto, pero no hay altura medida; no se crea la barra.",  # noqa: E501  # el enunciado no cabe en 100 sin cortar una palabra
                field="height_m",
            )
        )
    else:
        for group in long_groups:
            bars.append(
                _longitudinal(
                    group,
                    height=height,
                    element_id=element_id,
                    defaults=cfg,
                    warnings=warnings,
                    assumptions=assumptions,
                    source_refs=source_refs or [],
                )
            )
        assumed(
            WarningCode.ASSUMED_HOOKS,
            f"Ganchos de longitudinales no están en el texto; se sugiere: {cfg.longitudinal_hooks}. "  # noqa: E501  # el enunciado no cabe en 100 sin cortar una palabra
            "Confirmar.",
            field="hooks",
            assumptions=assumptions,
            warnings=warnings,
            assumption_key=f"hooks_suggested_{cfg.longitudinal_hooks}",
        )

    if parsed.stirrups and height_from_text and section_from_text:
        bars.append(
            _stirrups(
                parsed,
                width=width,
                depth=depth,
                height=height,
                element_id=element_id,
                defaults=cfg,
                warnings=warnings,
                assumptions=assumptions,
                source_refs=source_refs or [],
            )
        )
    elif parsed.stirrups:
        missing: list[tuple[str, str]] = []
        if not height_from_text:
            missing.append(("altura", "height_m"))
        if not section_from_text:
            missing.append(("sección", "section"))
        if len(missing) == 1:
            field = missing[0][1]
            condition = f"stirrup_without_{missing[0][1]}"
            message = (
                "Hay estribos en el texto, pero falta la "
                f"{missing[0][0]} medida; no se genera el estribo."
            )
        else:
            field = "stirrups"
            condition = "stirrup_without_height_and_section"
            message = (
                "Hay estribos en el texto, pero faltan la altura y la sección "
                "medidas; no se genera el estribo."
            )
        record_warning(
            warnings,
            code=WarningCode.NEEDS_REVIEW,
            message=message,
            field=field,
            evidence=parsed.stirrups.raw,
            condition=condition,
        )

    warnings = dedupe_warnings(warnings)
    data_complete = bool(
        height_from_text
        and section_from_text
        and long_groups
        and all(g.quantity is not None for g in long_groups)
        and parsed.stirrups
        and parsed.stirrups.spacing_m is not None
        and not assumptions
    )
    confidence = resolve_confidence(
        assumptions=assumptions,
        warnings=warnings,
        data_complete=data_complete,
    )

    return ElementProposal(
        element_id=element_id,
        element_type="columna",
        source_text=parsed.raw,
        source_refs=source_refs or [],
        confidence=confidence,
        assumptions=assumptions,
        warnings=warnings,
        bars=bars,
        metadata={
            "width_m": width if section_from_text else None,
            "depth_m": depth if section_from_text else None,
            "height_m": height if height_from_text else None,
            "suggested_width_m": suggested_width,
            "suggested_depth_m": suggested_depth,
            "suggested_height_m": suggested_height,
            "stirrup_spacing_m": parsed.stirrups.spacing_m if parsed.stirrups else None,
            "needs_review": proposal_needs_review(
                confidence=confidence,
                assumptions=assumptions,
                warnings=warnings,
            ),
        },
    )


def _longitudinal(
    group: ParsedBars,
    *,
    height: float,
    element_id: str,
    defaults: ColumnDefaults,
    warnings: list[ProposalWarning],
    assumptions: list[str],
    source_refs: list[str],
) -> BarInstance:
    qty = group.quantity
    if qty is None:
        qty = defaults.longitudinal_qty_fallback
        assumed(
            WarningCode.ASSUMED_BAR_COUNT,
            f"Cantidad de longitudinales no indicada; se sugiere {qty}. Confirmar.",
            field="longitudinals",
            assumptions=assumptions,
            warnings=warnings,
            assumption_key=f"qty_suggested_{qty}",
        )
    return BarInstance(
        diameter_code=group.diameter_code,
        figure=straight(height, hooks=defaults.longitudinal_hooks),
        quantity=qty,
        element_id=element_id,
        element_type="columna",
        source_ref=";".join(source_refs) or group.raw,
        notes="longitudinal",
    )


def _stirrups(
    parsed: ParsedAnnotation,
    *,
    width: float,
    depth: float,
    height: float,
    element_id: str,
    defaults: ColumnDefaults,
    warnings: list[ProposalWarning],
    assumptions: list[str],
    source_refs: list[str],
) -> BarInstance:
    assert parsed.stirrups is not None
    cover = defaults.clear_cover_m
    assumed(
        WarningCode.ASSUMED_COVER,
        f"Recubrimiento libre no está en el texto; se sugiere {cover * 100:.0f} cm. Confirmar.",
        field="cover",
        assumptions=assumptions,
        warnings=warnings,
        assumption_key=f"cover_suggested_{cover}",
    )
    inner_b = max(width - 2 * cover, 0.05)
    inner_h = max(depth - 2 * cover, 0.05)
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
    quantity = max(int(math.floor(height / spacing + 1e-9)) + 1, 2)
    return BarInstance(
        diameter_code=parsed.stirrups.diameter_code,
        figure=closed_stirrup(inner_b, inner_h),
        quantity=quantity,
        element_id=element_id,
        element_type="columna",
        source_ref=";".join(source_refs) or parsed.stirrups.raw,
        notes=f"estribos @{spacing * 100:.0f}cm",
    )
