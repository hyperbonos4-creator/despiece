"""Propuesta de despiece para losas."""

from __future__ import annotations

from dataclasses import dataclass

from despiece.intelligence.annotations import ParsedAnnotation
from despiece.intelligence.beam import dedupe_warnings
from despiece.intelligence.mesh import bars_from_mesh_layer
from despiece.intelligence.safety import assumed, proposal_needs_review, resolve_confidence
from despiece.models.proposal import ElementProposal, ProposalWarning, WarningCode


@dataclass
class SlabDefaults:
    default_length_m: float = 5.0
    default_width_m: float = 4.0
    hooks: str = "none"
    # Si True, sugiere ambos sentidos cuando el texto no lo dice (con warning).
    suggest_both_ways: bool = True


def propose_slab_despiece(
    parsed: ParsedAnnotation,
    *,
    source_refs: list[str] | None = None,
    defaults: SlabDefaults | None = None,
) -> ElementProposal:
    """
    Propone malla de losa a partir de dimensiones y #Ø @sep inf/sup.

    Ejemplo: LOSA L-1 5.00x4.00 e=15 #4 @20 inf / #3 @25 sup
    """
    cfg = defaults or SlabDefaults()
    warnings: list[ProposalWarning] = []
    assumptions: list[str] = []
    bars = []

    element_id = parsed.element_id or "L-?"
    length = parsed.width_m
    width = parsed.height_m
    dims_from_text = length is not None and width is not None
    suggested_length = None
    suggested_width = None

    if not dims_from_text:
        suggested_length = cfg.default_length_m
        suggested_width = cfg.default_width_m
        assumed(
            WarningCode.MISSING_SECTION,
            f"Faltan dimensiones de losa; se sugiere {suggested_length}x{suggested_width} m "
            "como borrador. No se crea malla con esa medida.",
            field="plan",
            assumptions=assumptions,
            warnings=warnings,
            assumption_key=f"plan_suggested_{suggested_length}x{suggested_width}",
        )

    # Ambos sentidos: solo si el texto lo dice, o sugerencia explícita marcada.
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

    layers = []
    for group in parsed.bottom_bars:
        layers.append(("inferior", group))
    for group in parsed.top_bars:
        layers.append(("superior", group))
    for group in parsed.other_bars:
        role = (
            group.role
            if group.role not in {"", "unknown"}
            else ("ambos" if parsed.both_ways else "malla")
        )
        layers.append((role, group))

    if not layers:
        warnings.append(
            ProposalWarning(
                code=WarningCode.NEEDS_REVIEW,
                message="No se detectó malla (#Ø @sep) en la anotación de losa.",
                field="mesh",
            )
        )

    for role, group in layers:
        if not dims_from_text:
            warnings.append(
                ProposalWarning(
                    code=WarningCode.MISSING_SECTION,
                    message="Hay malla en el texto, pero la losa no tiene medidas; no se crea la barra.",  # noqa: E501  # el enunciado no cabe en 100 sin cortar una palabra
                    field="plan",
                )
            )
            continue
        if group.spacing_m is None:
            group.spacing_m = 0.20
            assumed(
                WarningCode.ASSUMED_SPACING,
                f"Capa {role} sin separación; se sugiere @20 cm. Confirmar.",
                field="spacing",
                assumptions=assumptions,
                warnings=warnings,
                assumption_key="spacing_suggested_0.20",
            )
        bars.extend(
            bars_from_mesh_layer(
                group,
                length_m=length,
                width_m=width,
                element_id=element_id,
                element_type="losa",
                role=role,
                both_ways=both_ways,
                source_refs=source_refs or [],
                hooks=cfg.hooks,
            )
        )

    warnings = dedupe_warnings(warnings)
    confidence = resolve_confidence(
        assumptions=assumptions,
        warnings=warnings,
        data_complete=bool(parsed.element_id and layers and dims_from_text and parsed.both_ways),
    )

    return ElementProposal(
        element_id=element_id,
        element_type="losa",
        source_text=parsed.raw,
        source_refs=source_refs or [],
        confidence=confidence,
        assumptions=assumptions,
        warnings=warnings,
        bars=bars,
        metadata={
            "length_m": length if dims_from_text else None,
            "width_m": width if dims_from_text else None,
            "suggested_length_m": suggested_length,
            "suggested_width_m": suggested_width,
            "thickness_m": parsed.thickness_m,
            "both_ways": both_ways,
            "needs_review": proposal_needs_review(
                confidence=confidence,
                assumptions=assumptions,
                warnings=warnings,
            ),
        },
    )
