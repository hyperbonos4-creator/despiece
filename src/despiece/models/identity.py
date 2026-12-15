"""Identidad de una propuesta, distinta del rótulo estructural del plano."""

from __future__ import annotations

import hashlib
from pathlib import Path

from despiece.models.drawing import DrawingEntity, DrawingSnapshot, UnitScale
from despiece.models.proposal import (
    ElementProposal,
    ProposalLocation,
    ProposalSourceContext,
)


def assign_identities(proposals: list[ElementProposal]) -> None:
    """Rellena `proposal_id` vacío y separa un choque. No reescribe un id ya puesto."""
    used: set[str] = set()
    for proposal in proposals:
        if not proposal.proposal_id:
            proposal.proposal_id = _digest(proposal)
        proposal_id = proposal.proposal_id
        if proposal_id in used:
            suffix = 2
            while f"{proposal_id}-{suffix}" in used:
                suffix += 1
            proposal.proposal_id = f"{proposal_id}-{suffix}"
        used.add(proposal.proposal_id)


def stamp_proposal(
    proposal: ElementProposal,
    entity: DrawingEntity,
    record: UnitScale,
    drawing: DrawingSnapshot,
) -> None:
    """Copia procedencia y ubicación. El id se asigna después, en el lote."""
    point = entity.points[0] if entity.points else None
    x_mm = y_mm = None
    if point is not None and record.reliable and record.factor_to_mm:
        x_mm = point[0] * record.factor_to_mm
        y_mm = point[1] * record.factor_to_mm
    handles = [
        str(handle)
        for handle in (proposal.source_handles or proposal.metadata.get("source_handles") or [])
        if handle
    ]
    proposal.source_handles = handles
    proposal.metadata["source_handles"] = list(handles)
    proposal.location = ProposalLocation(
        x_mm=x_mm,
        y_mm=y_mm,
        rotation_deg=float(entity.attributes.get("rotation") or 0),
    )
    proposal.source_context = ProposalSourceContext(
        drawing=Path(drawing.source_path).name,
        layer=entity.layer or "",
        block=str(entity.attributes.get("block") or ""),
        unit=record.original_unit,
        detail=proposal.element_id,
    )


def _digest(proposal: ElementProposal) -> str:
    location = proposal.location
    material = "|".join(
        [
            proposal.element_id,
            proposal.element_type,
            ",".join(proposal.source_handles),
            ",".join(proposal.source_refs),
            "" if location.x_mm is None else f"{location.x_mm:.3f}",
            "" if location.y_mm is None else f"{location.y_mm:.3f}",
            proposal.source_text,
        ]
    )
    return "proposal-" + hashlib.sha256(material.encode("utf-8")).hexdigest()[:12]
