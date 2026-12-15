"""Propuestas de despiece con trazabilidad y advertencias."""

from __future__ import annotations

from enum import Enum
from typing import Any

from pydantic import BaseModel, Field

from despiece.models.bar import BarInstance


class Confidence(str, Enum):  # noqa: UP042  # el JSON guarda el valor, no el nombre de StrEnum
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"
    MANUAL = "manual"


class WarningCode(str, Enum):  # noqa: UP042  # el JSON guarda el valor, no el nombre de StrEnum
    MISSING_LENGTH = "missing_length"
    MISSING_SECTION = "missing_section"
    ASSUMED_COVER = "assumed_cover"
    ASSUMED_HOOKS = "assumed_hooks"
    ASSUMED_BAR_COUNT = "assumed_bar_count"
    ASSUMED_SPACING = "assumed_spacing"
    ASSUMED_BOTH_WAYS = "assumed_both_ways"
    ASSUMED_DIMENSION = "assumed_dimension"
    ASSUMED_HEIGHT = "assumed_height"
    AMBIGUOUS_TEXT = "ambiguous_text"
    AMBIGUOUS_GEOMETRY = "ambiguous_geometry"
    UNRELIABLE_UNITS = "unreliable_units"
    PROXIMITY_ONLY = "proximity_only"
    NEEDS_REVIEW = "needs_review"


class ProposalWarning(BaseModel):
    code: WarningCode | str
    message: str
    field: str | None = None
    evidence: str = ""
    condition: str = ""
    resolution: str = "open"


class ProposalLocation(BaseModel):
    """Inserción del título, en milímetros cuando la unidad del archivo es fiable."""

    x_mm: float | None = None
    y_mm: float | None = None
    rotation_deg: float = 0.0


class ProposalSourceContext(BaseModel):
    """De dónde salió la propuesta. No es la decisión del ingeniero."""

    drawing: str = ""
    layer: str = ""
    block: str = ""
    unit: str = ""
    detail: str = ""


class ElementProposal(BaseModel):
    """Propuesta de despiece para un elemento estructural."""

    proposal_id: str = ""
    element_id: str
    element_type: str = "viga"
    level: str = ""
    source_text: str = ""
    source_refs: list[str] = Field(default_factory=list)
    source_handles: list[str] = Field(default_factory=list)
    location: ProposalLocation = Field(default_factory=ProposalLocation)
    source_context: ProposalSourceContext = Field(default_factory=ProposalSourceContext)
    confidence: Confidence = Confidence.MEDIUM
    assumptions: list[str] = Field(default_factory=list)
    warnings: list[ProposalWarning] = Field(default_factory=list)
    bars: list[BarInstance] = Field(default_factory=list)
    metadata: dict[str, Any] = Field(default_factory=dict)

    @property
    def needs_review(self) -> bool:
        from despiece.intelligence.safety import proposal_needs_review

        return proposal_needs_review(
            confidence=self.confidence,
            assumptions=self.assumptions,
            warnings=self.warnings,
        )


class InterpretationResult(BaseModel):
    """Resultado de interpretar un plano o un lote de anotaciones."""

    project_name: str = ""
    proposals: list[ElementProposal] = Field(default_factory=list)
    unmatched_texts: list[str] = Field(default_factory=list)
    notes: str = ""
    pending_associations: list[dict[str, Any]] = Field(default_factory=list)
    spec_inventory_hash: str = Field(
        default="",
        description="Huella del inventario de acero al abrir la revisión",
    )

    @property
    def all_bars(self) -> list[BarInstance]:
        bars: list[BarInstance] = []
        for proposal in self.proposals:
            bars.extend(proposal.bars)
        return bars

    @property
    def review_count(self) -> int:
        return sum(1 for p in self.proposals if p.needs_review)
