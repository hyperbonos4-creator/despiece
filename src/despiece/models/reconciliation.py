"""Inventario de especificaciones de acero y su destino de fabricación.

Una especificación reconocida no desaparece porque no haya generado barras.
El hash se congela al abrir la revisión: cambiar el inventario después no
autoriza la aprobación.
"""

from __future__ import annotations

import hashlib
import json
from enum import Enum
from typing import Any

from pydantic import BaseModel, Field, model_validator

from despiece.models.proposal import ElementProposal, InterpretationResult


class ReconciliationState(str, Enum):  # noqa: UP042  # el JSON guarda el valor, no el nombre de StrEnum
    MATERIALIZED = "MATERIALIZED"
    CORRECTED = "CORRECTED"
    EXCLUDED = "EXCLUDED"
    UNRESOLVED = "UNRESOLVED"


class SpecCorrection(BaseModel):
    """Cambio técnico. El valor tiene que coincidir con las barras materializadas."""

    correction_id: str = ""
    reinforcement_spec_id: str
    proposal_id: str = ""
    field: str
    previous: str = ""
    value: str = ""
    original_value: str = ""
    corrected_value: str = ""
    unit: str = "m"
    normalized_value: str = ""
    reviewer: str = ""
    reason: str = ""
    timestamp: str = ""
    source_evidence: str = ""
    evidence: str = ""
    status: str = "active"
    supersedes: str = ""

    @model_validator(mode="after")
    def _align_values(self) -> SpecCorrection:
        if not self.corrected_value and self.value:
            self.corrected_value = self.value
        if not self.value and self.corrected_value:
            self.value = self.corrected_value
        if not self.original_value and self.previous:
            self.original_value = self.previous
        if not self.previous and self.original_value:
            self.previous = self.original_value
        if not self.evidence and self.source_evidence:
            self.evidence = self.source_evidence
        if not self.source_evidence and self.evidence:
            self.source_evidence = self.evidence
        if not (self.status or "").strip():
            self.status = "active"
        if not self.correction_id:
            raw = "|".join(
                [
                    self.reinforcement_spec_id,
                    self.proposal_id,
                    self.field,
                    self.corrected_value,
                    self.unit,
                    self.reviewer,
                ]
            )
            self.correction_id = "cor-" + hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]
        return self


class SpecExclusion(BaseModel):
    """La exclusión es visible. No equivale a haber materializado la barra."""

    reinforcement_spec_id: str
    justification: str
    reviewer: str
    evidence: str


UNKNOWN_DIAMETERS = frozenset(
    {"", "unknown", "?", "desconocido", "n/a", "na", "none", "null"}
)


def diameter_is_known(code: str) -> bool:
    """Un diámetro vacío o desconocido no equivale a cualquier barra."""
    return (code or "").strip().lower() not in UNKNOWN_DIAMETERS


class BarAllocation(BaseModel):
    """Una barra física queda asignada a una sola especificación."""

    allocation_id: str
    reinforcement_spec_id: str
    proposal_id: str
    element_id: str
    bar_index: int
    quantity: int
    diameter_code: str
    cut_length_m: float
    geometry: dict[str, Any] = Field(default_factory=dict)
    correction_id: str = ""


class ReinforcementSpec(BaseModel):
    reinforcement_spec_id: str
    proposal_id: str
    element_id: str
    mark: str = ""
    quantity: int | None = None
    required_quantity: int | None = None
    materialized_quantity: int = 0
    diameter_code: str = ""
    figure_code: str = ""
    role: str = ""
    spacing_m: float | None = None
    per_direction: bool = False
    source_text: str = ""
    source_handles: list[str] = Field(default_factory=list)
    location: dict[str, Any] = Field(default_factory=dict)
    missing: list[str] = Field(default_factory=list)
    state: ReconciliationState = ReconciliationState.UNRESOLVED
    length_ok: bool = False
    justification: str = ""
    reviewer: str = ""
    evidence: str = ""


class ReconciliationFinding(BaseModel):
    code: str
    message: str
    reinforcement_spec_id: str = ""
    element_id: str = ""
    proposal_id: str = ""


class ReconciliationReport(BaseModel):
    specs: list[ReinforcementSpec] = Field(default_factory=list)
    findings: list[ReconciliationFinding] = Field(default_factory=list)
    digest: str = ""
    approvable: bool = False
    tampered: bool = False
    unresolved_count: int = 0
    excluded_count: int = 0
    materialized_count: int = 0
    corrected_count: int = 0
    allocations: list[BarAllocation] = Field(default_factory=list)
    corrections: list[dict[str, Any]] = Field(default_factory=list)

    def pending_specs(self) -> list[ReinforcementSpec]:
        return [
            spec
            for spec in self.specs
            if spec.state == ReconciliationState.UNRESOLVED
        ]


def spec_id(
    proposal_id: str,
    mark: str,
    role: str,
    diameter: str,
    source_text: str,
    index: int,
) -> str:
    raw = "|".join([proposal_id, mark, role, diameter, source_text, str(index)])
    return "spec-" + hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


def _location(proposal: ElementProposal) -> dict[str, Any]:
    return {
        "x_mm": proposal.location.x_mm,
        "y_mm": proposal.location.y_mm,
        "rotation_deg": proposal.location.rotation_deg,
    }


def _required_quantity(quantity: int | None, per_direction: bool) -> int | None:
    if quantity is None:
        return None
    if per_direction:
        return quantity * 2
    return quantity


def specs_from_proposal(proposal: ElementProposal) -> list[ReinforcementSpec]:
    """Registros reconocidos. Sin barras, el estado queda sin resolver."""
    records = list(proposal.metadata.get("recognized") or [])
    specs: list[ReinforcementSpec] = []
    for index, record in enumerate(records):
        mark = str(record.get("mark") or "")
        role = str(record.get("role") or "")
        diameter = str(record.get("diameter_code") or "")
        source_text = str(record.get("source_text") or "")
        quantity = record.get("quantity")
        parsed_quantity = int(quantity) if isinstance(quantity, int) else None
        per_direction = bool(record.get("per_direction"))
        spacing = record.get("spacing_m")
        figure_code = str(record.get("figure_code") or "")
        missing: list[str] = []
        if not diameter_is_known(diameter):
            missing.append("diameter")
        if parsed_quantity is None:
            missing.append("quantity")
        missing.append("cut_length")
        specs.append(
            ReinforcementSpec(
                reinforcement_spec_id=spec_id(
                    proposal.proposal_id, mark, role, diameter, source_text, index
                ),
                proposal_id=proposal.proposal_id,
                element_id=proposal.element_id,
                mark=mark,
                quantity=parsed_quantity,
                required_quantity=_required_quantity(parsed_quantity, per_direction),
                diameter_code=diameter,
                figure_code=figure_code,
                role=role,
                spacing_m=float(spacing) if isinstance(spacing, (int, float)) else None,
                per_direction=per_direction,
                source_text=source_text,
                source_handles=list(proposal.source_handles),
                location=_location(proposal),
                missing=missing,
            )
        )
    return specs


def canonical_geometry(figure: Any) -> dict[str, Any]:
    """Geometría determinista. Una recta y una U no comparten esta huella."""
    code = figure.code
    code_text = str(code.value if hasattr(code, "value") else code)
    legs = {key: round(float(value), 6) for key, value in sorted(figure.legs.items())}
    return {
        "figure": code_text,
        "legs": legs,
        "leg_sequence": [round(float(value), 6) for value in figure.ordered_lengths()],
        "hook_start_deg": figure.hook_start_deg,
        "hook_end_deg": figure.hook_end_deg,
        "bend_angles_deg": [round(float(angle), 4) for angle in figure.bend_angles_deg],
    }


def _bar_signature(bar: Any) -> dict[str, Any]:
    try:
        length: float | None = round(float(bar.resolved_cut_length_m()), 6)
    except (TypeError, ValueError):
        length = None
    location = None
    if bar.location_xy is not None:
        location = [round(float(bar.location_xy[0]), 6), round(float(bar.location_xy[1]), 6)]
    return {
        "element_id": bar.element_id,
        "mark": bar.original_mark,
        "diameter": bar.diameter_code,
        "quantity": bar.quantity,
        "cut_length_m": length,
        "geometry": canonical_geometry(bar.figure),
        "notes": bar.notes or "",
        "cad_handle": bar.cad_handle or "",
        "source_ref": bar.source_ref or "",
        "location_xy": location,
    }


def inventory_payload(result: InterpretationResult) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for proposal in result.proposals:
        recognized: list[dict[str, Any]] = []
        for index, record in enumerate(proposal.metadata.get("recognized") or []):
            quantity = record.get("quantity")
            recognized.append(
                {
                    "index": index,
                    "mark": str(record.get("mark") or ""),
                    "quantity": int(quantity) if isinstance(quantity, int) else None,
                    "diameter_code": str(record.get("diameter_code") or ""),
                    "role": str(record.get("role") or ""),
                    "per_direction": bool(record.get("per_direction")),
                    "source_text": str(record.get("source_text") or ""),
                    "spacing_m": record.get("spacing_m"),
                    "figure_code": str(record.get("figure_code") or ""),
                }
            )
        rows.append(
            {
                "proposal_id": proposal.proposal_id,
                "element_id": proposal.element_id,
                "source_handles": list(proposal.source_handles),
                "recognized": recognized,
                "bars": [_bar_signature(bar) for bar in proposal.bars],
            }
        )
    return rows


def inventory_hash(result: InterpretationResult) -> str:
    raw = json.dumps(inventory_payload(result), sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def stamp_inventory_hash(result: InterpretationResult) -> str:
    digest = inventory_hash(result)
    result.spec_inventory_hash = digest
    return digest
