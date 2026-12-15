"""Sesión de revisión del ingeniero sobre propuestas de despiece."""

from __future__ import annotations

from collections import Counter
from datetime import UTC, datetime
from enum import Enum
from typing import Any

from pydantic import BaseModel, Field, model_validator

from despiece.models.bar import BarInstance
from despiece.models.identity import assign_identities
from despiece.models.proposal import Confidence, ElementProposal, InterpretationResult
from despiece.models.reconciliation import SpecCorrection, SpecExclusion, stamp_inventory_hash


class DecisionStatus(str, Enum):  # noqa: UP042  # el JSON guarda el valor, no el nombre de StrEnum
    PENDING = "pending"
    ACCEPTED = "accepted"
    REJECTED = "rejected"
    CORRECTED = "corrected"


class ReviewValidationError(ValueError):
    """Aprobación insegura: faltan confirmaciones explícitas."""


class BarCorrection(BaseModel):
    """Corrección parcial de una barra propuesta (por índice)."""

    index: int = Field(ge=0, description="Índice en proposal.bars")
    diameter: str | None = None
    quantity: int | None = Field(default=None, gt=0)
    cut_length_m: float | None = Field(default=None, gt=0)
    notes: str | None = None
    remove: bool = False

    def is_effective(self) -> bool:
        """True si el patch modifica o elimina algo."""
        return (
            self.remove
            or self.diameter is not None
            or self.quantity is not None
            or self.cut_length_m is not None
            or self.notes is not None
        )


class ElementDecision(BaseModel):
    proposal_id: str = ""
    element_id: str
    element_type: str = "viga"
    status: DecisionStatus = DecisionStatus.PENDING
    reviewer_note: str = ""
    # Obligatorio si needs_review y status=accepted
    acknowledge_assumptions: bool = False
    acknowledged_codes: list[str] = Field(
        default_factory=list,
        description="Códigos de warning/assumption confirmados explícitamente",
    )
    bars_override: list[BarInstance] | None = None
    bar_patches: list[BarCorrection] = Field(default_factory=list)
    corrections: list[SpecCorrection] = Field(default_factory=list)
    exclusions: list[SpecExclusion] = Field(default_factory=list)
    source_text: str = ""
    confidence: Confidence | str = Confidence.MEDIUM


class ReviewSession(BaseModel):
    """
    Archivo que el ingeniero edita.

    Flujo:
    1. `despiece review-init` crea el JSON desde una interpretación.
    2. El ingeniero marca accepted / rejected / corrected.
    3. `despiece review-apply` genera la cartilla aprobada.
    """

    project_name: str
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    reviewed_by: str = ""
    reviewed_at: datetime | None = None
    interpretation_path: str = ""
    decisions: list[ElementDecision] = Field(default_factory=list)
    identity_status: str = ""
    identity_notes: list[str] = Field(default_factory=list)
    spec_inventory_hash: str = ""
    notes: str = (
        "Edite status: pending | accepted | rejected | corrected. "
        "Si accepted y hay supuestos, ponga acknowledge_assumptions=true. "
        "corrected exige bars_override o bar_patches reales."
    )

    @property
    def pending_count(self) -> int:
        return sum(1 for d in self.decisions if d.status == DecisionStatus.PENDING)

    @property
    def accepted_count(self) -> int:
        return sum(
            1
            for d in self.decisions
            if d.status in {DecisionStatus.ACCEPTED, DecisionStatus.CORRECTED}
        )

    def summary(self) -> dict[str, Any]:
        return {
            "project_name": self.project_name,
            "total": len(self.decisions),
            "pending": self.pending_count,
            "accepted_or_corrected": self.accepted_count,
            "rejected": sum(1 for d in self.decisions if d.status == DecisionStatus.REJECTED),
            "reviewed_by": self.reviewed_by,
            "identity_status": self.identity_status,
        }

    @model_validator(mode="after")
    def _flag_legacy_identity(self) -> ReviewSession:
        """Una decisión vieja, sin proposal_id, no se reescribe ni se casa por element_id."""
        missing = [item for item in self.decisions if not item.proposal_id.strip()]
        if not missing:
            self.identity_status = "resolved"
            self.identity_notes = []
            return self
        repeated = sorted(
            element_id
            for element_id, count in Counter(item.element_id for item in missing).items()
            if count > 1
        )
        if repeated:
            self.identity_status = "ambiguous"
            self.identity_notes = [
                "Decisiones sin proposal_id y con element_id repetido ("
                + ", ".join(repeated)
                + "). No se migran por element_id."
            ]
        else:
            self.identity_status = "unresolved"
            self.identity_notes = [
                "Decisiones sin proposal_id. No se migran por element_id."
            ]
        return self


def session_from_interpretation(
    result: InterpretationResult,
    *,
    interpretation_path: str = "",
    reviewed_by: str = "",
    auto_accept_high: bool = False,
) -> ReviewSession:
    assign_identities(result.proposals)
    decisions: list[ElementDecision] = []
    for proposal in result.proposals:
        status = DecisionStatus.PENDING
        if auto_accept_high and proposal.confidence == Confidence.HIGH and not proposal.needs_review:  # noqa: E501  # el enunciado no cabe en 100 sin cortar una palabra
            status = DecisionStatus.ACCEPTED
        decisions.append(
            ElementDecision(
                proposal_id=proposal.proposal_id,
                element_id=proposal.element_id,
                element_type=proposal.element_type,
                status=status,
                source_text=proposal.source_text,
                confidence=proposal.confidence,
            )
        )
    inventory = stamp_inventory_hash(result)
    return ReviewSession(
        project_name=result.project_name,
        reviewed_by=reviewed_by,
        interpretation_path=interpretation_path,
        decisions=decisions,
        spec_inventory_hash=inventory,
    )


def validate_decision(proposal: ElementProposal, decision: ElementDecision) -> list[str]:
    """
    Devuelve errores de validación. Vacío = OK.

    Reglas de oro (siempre activas en el núcleo):
    - accepted + needs_review exige acknowledge_assumptions=True
    - corrected exige una corrección real (override o patches efectivos)
    - índices de patch deben existir

    acknowledge_assumptions registra que el ingeniero vio el supuesto.
    No completa longitud, cantidad, geometría ni diámetro, y no cambia
    el estado de conciliación de una especificación.
    """
    errors: list[str] = []
    eid = proposal.element_id

    if decision.status == DecisionStatus.ACCEPTED and proposal.needs_review:
        if not decision.acknowledge_assumptions:
            errors.append(
                f"{eid}: tiene supuestos/faltantes y no fue confirmado "
                "(acknowledge_assumptions=true requerido)."
            )

    if decision.status == DecisionStatus.CORRECTED:
        has_override = decision.bars_override is not None
        effective_patches = [p for p in decision.bar_patches if p.is_effective()]
        if not has_override and not effective_patches:
            errors.append(
                f"{eid}: status=corrected sin corrección real "
                "(bars_override o bar_patches con cambios)."
            )

        for patch in decision.bar_patches:
            if patch.index >= len(proposal.bars):
                errors.append(
                    f"{eid}: bar_patches índice {patch.index} inexistente "
                    f"(hay {len(proposal.bars)} barras)."
                )
            elif not patch.is_effective():
                errors.append(
                    f"{eid}: bar_patches[{patch.index}] no modifica ningún campo."
                )

    return errors


def apply_review(
    result: InterpretationResult,
    session: ReviewSession,
) -> InterpretationResult:
    """
    Aplica decisiones del ingeniero y devuelve un InterpretationResult filtrado.

    La validación es obligatoria: no existe modo permisivo. Cualquier aprobación
    insegura lanza ReviewValidationError.
    """
    if any(not decision.proposal_id.strip() for decision in session.decisions):
        raise ReviewValidationError(
            "IDENTITY_UNRESOLVED: hay decisiones sin proposal_id. "
            "No se migran por element_id."
        )
    by_id: dict[str, ElementProposal] = {}
    for proposal in result.proposals:
        if not proposal.proposal_id.strip():
            raise ReviewValidationError(
                "IDENTITY_UNRESOLVED: hay una propuesta sin proposal_id."
            )
        if proposal.proposal_id in by_id:
            raise ReviewValidationError(
                f"IDENTITY_AMBIGUOUS: proposal_id repetido {proposal.proposal_id}."
            )
        by_id[proposal.proposal_id] = proposal
    approved: list[ElementProposal] = []
    errors: list[str] = []

    for decision in session.decisions:
        proposal = by_id.get(decision.proposal_id)
        if proposal is None:
            errors.append(f"proposal_id desconocido: {decision.proposal_id}.")
            continue
        if decision.status == DecisionStatus.REJECTED:
            continue
        if decision.status == DecisionStatus.PENDING:
            continue

        decision_errors = validate_decision(proposal, decision)
        if decision_errors:
            errors.extend(decision_errors)
            continue

        if decision.status == DecisionStatus.ACCEPTED:
            copy = proposal.model_copy(deep=True)
            if decision.acknowledge_assumptions and proposal.needs_review:
                copy.assumptions = list(copy.assumptions) + ["engineer_acknowledged"]
                if decision.reviewer_note:
                    copy.assumptions.append(f"reviewer:{decision.reviewer_note}")
                copy.confidence = Confidence.MANUAL
            approved.append(copy)
            continue

        if decision.status == DecisionStatus.CORRECTED:
            corrected = proposal.model_copy(deep=True)
            if decision.bars_override is not None:
                corrected.bars = decision.bars_override
            else:
                corrected.bars = _apply_patches(corrected.bars, decision.bar_patches)
            if decision.reviewer_note:
                corrected.assumptions = list(corrected.assumptions) + [
                    f"reviewer:{decision.reviewer_note}"
                ]
            corrected.confidence = Confidence.MANUAL
            approved.append(corrected)

    if errors:
        raise ReviewValidationError("; ".join(errors))

    notes = (
        f"Cartilla tras revisión. Aceptados/corregidos: {len(approved)}. "
        f"Revisor: {session.reviewed_by or 'N/D'}."
    )
    return InterpretationResult(
        project_name=result.project_name,
        proposals=approved,
        unmatched_texts=result.unmatched_texts,
        notes=notes,
    )


def _apply_patches(bars: list[BarInstance], patches: list[BarCorrection]) -> list[BarInstance]:
    """Aplica patches. Los índices inválidos ya fueron rechazados en validate_decision."""
    result = list(bars)
    for patch in sorted(patches, key=lambda p: p.index, reverse=True):
        if patch.index >= len(result):
            raise ReviewValidationError(
                f"bar_patches índice {patch.index} inexistente (hay {len(result)} barras)."
            )
        if patch.remove:
            result.pop(patch.index)
            continue
        bar = result[patch.index].model_copy(deep=True)
        data = bar.model_dump()
        if patch.diameter is not None:
            data["diameter_code"] = patch.diameter
        if patch.quantity is not None:
            data["quantity"] = patch.quantity
        if patch.cut_length_m is not None:
            data["cut_length_m"] = patch.cut_length_m
        if patch.notes is not None:
            data["notes"] = patch.notes
        result[patch.index] = BarInstance(**data)
    return result
