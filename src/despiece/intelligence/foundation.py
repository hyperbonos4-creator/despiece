"""Propuesta de despiece para zapatas / cimentación."""

from __future__ import annotations

from dataclasses import dataclass

from despiece.geometry.figures_factory import straight
from despiece.intelligence.annotations import ParsedAnnotation, ParsedBars
from despiece.intelligence.beam import dedupe_warnings
from despiece.intelligence.mesh import bars_from_mesh_layer
from despiece.intelligence.safety import (
    assumed,
    proposal_needs_review,
    record_warning,
    resolve_confidence,
)
from despiece.models.bar import BarInstance
from despiece.models.proposal import ElementProposal, ProposalWarning, WarningCode


@dataclass
class FoundationDefaults:
    default_side_m: float = 2.50
    hooks: str = "none"
    dowel_qty_fallback: int = 4
    suggest_both_ways: bool = True


def propose_footing_despiece(
    parsed: ParsedAnnotation,
    *,
    source_refs: list[str] | None = None,
    defaults: FoundationDefaults | None = None,
) -> ElementProposal:
    """
    Propone malla de zapata y, si hay barras con cantidad fija sin @, arranques.
    """
    cfg = defaults or FoundationDefaults()
    warnings: list[ProposalWarning] = []
    assumptions: list[str] = []
    bars: list[BarInstance] = []

    element_id = parsed.element_id or "Z-?"
    a = parsed.width_m
    b = parsed.height_m
    dims_from_text = a is not None and b is not None
    suggested_a = None
    suggested_b = None

    if not dims_from_text:
        suggested_a = cfg.default_side_m
        suggested_b = cfg.default_side_m
        assumed(
            WarningCode.MISSING_SECTION,
            f"Faltan dimensiones de zapata; se sugiere {suggested_a}x{suggested_b} m como borrador. "  # noqa: E501  # el enunciado no cabe en 100 sin cortar una palabra
            "No se crea malla con esa medida.",
            field="plan",
            assumptions=assumptions,
            warnings=warnings,
            assumption_key=f"footing_suggested_{suggested_a}x{suggested_b}",
        )

    both_ways = bool(parsed.both_ways)
    if not both_ways and cfg.suggest_both_ways:
        both_ways = True
        assumed(
            WarningCode.ASSUMED_BOTH_WAYS,
            "El texto no indica 'ambos sentidos'; se sugiere malla bidireccional. Confirmar.",
            field="both_ways",
            assumptions=assumptions,
            warnings=warnings,
            assumption_key="both_ways_suggested",
        )

    mesh_groups: list[tuple[str, ParsedBars]] = []
    dowels: list[ParsedBars] = []
    saw_reinforcement = False

    for role, groups in (
        ("inferior", parsed.bottom_bars),
        ("superior", parsed.top_bars),
        ("malla", parsed.other_bars),
    ):
        for group in groups:
            saw_reinforcement = True
            if group.per_direction:
                record_warning(
                    warnings,
                    code=WarningCode.MISSING_LENGTH,
                    message=(
                        f"Parrilla {group.mark or ''}: {group.quantity} barras por dirección, "
                        f"diámetro {group.diameter_code}. El texto no trae la longitud de corte; "
                        "no se crea la barra."
                    ),
                    field="cut_length_m",
                    evidence=group.raw,
                    condition="grid_without_cut_length",
                )
                continue
            if group.spacing_m is not None and dims_from_text:
                mesh_groups.append(
                    (role if role != "malla" else (group.role or "malla"), group)
                )
            elif group.spacing_m is not None:
                warnings.append(
                    ProposalWarning(
                        code=WarningCode.MISSING_SECTION,
                        message="Hay malla en el texto, pero la planta no está medida; no se crea la barra.",  # noqa: E501  # el enunciado no cabe en 100 sin cortar una palabra
                        field="plan",
                    )
                )
            elif group.quantity is not None:
                dowels.append(group)
            else:
                group.spacing_m = 0.20
                assumed(
                    WarningCode.ASSUMED_SPACING,
                    "Separación de malla no indicada; se sugiere @20 cm. Confirmar.",
                    field="spacing",
                    assumptions=assumptions,
                    warnings=warnings,
                    assumption_key="spacing_suggested_0.20",
                )
                mesh_groups.append(("ambos" if parsed.both_ways else role, group))

    if not saw_reinforcement:
        record_warning(
            warnings,
            code=WarningCode.NEEDS_REVIEW,
            message="No se detectó refuerzo en la anotación de zapata.",
            field="bars",
            evidence=parsed.raw,
            condition="footing_without_reinforcement",
        )

    for role, group in mesh_groups:
        bars.extend(
            bars_from_mesh_layer(
                group,
                length_m=a,
                width_m=b,
                element_id=element_id,
                element_type="zapata",
                role=role,
                both_ways=both_ways or role == "ambos",
                source_refs=source_refs or [],
                hooks=cfg.hooks,
            )
        )

    for group in dowels:
        qty = group.quantity or cfg.dowel_qty_fallback
        if group.quantity is None:
            assumed(
                WarningCode.ASSUMED_BAR_COUNT,
                f"Cantidad de arranques no indicada; se sugiere {qty}. Confirmar.",
                field="dowels",
                assumptions=assumptions,
                warnings=warnings,
                assumption_key=f"dowel_qty_suggested_{qty}",
            )
        if not parsed.length_m:
            warnings.append(
                ProposalWarning(
                    code=WarningCode.MISSING_LENGTH,
                    message=(
                        "El arranque no trae longitud de corte. "
                        "No se crea una barra con una L sugerida."
                    ),
                    field="dowels",
                )
            )
            continue
        bars.append(
            BarInstance(
                diameter_code=group.diameter_code,
                figure=straight(parsed.length_m, hooks="none"),
                quantity=qty,
                element_id=element_id,
                element_type="zapata",
                source_ref=";".join(source_refs or []) or group.raw,
                notes="arranque",
                original_mark=group.mark,
            )
        )

    warnings = dedupe_warnings(warnings)
    confidence = resolve_confidence(
        assumptions=assumptions,
        warnings=warnings,
        data_complete=bool(
            parsed.element_id and (mesh_groups or dowels) and dims_from_text and parsed.both_ways
        ),
    )

    return ElementProposal(
        element_id=element_id,
        element_type="zapata",
        source_text=parsed.raw,
        source_refs=source_refs or [],
        confidence=confidence,
        assumptions=assumptions,
        warnings=warnings,
        bars=bars,
        metadata={
            "a_m": a if dims_from_text else None,
            "b_m": b if dims_from_text else None,
            "suggested_a_m": suggested_a,
            "suggested_b_m": suggested_b,
            "thickness_m": parsed.thickness_m,
            "both_ways": both_ways,
            "needs_review": proposal_needs_review(
                confidence=confidence,
                assumptions=assumptions,
                warnings=warnings,
            ),
        },
    )
