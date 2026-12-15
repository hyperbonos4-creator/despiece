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
    """Geometría determinista. Una recta y una U no comparten esta huella.

    Incluye tramos, orden, ángulos y ganchos. El radio de doblado entra solo
    si la figura lo trae: el modelo no lo inventa.
    """
    code = figure.code
    code_text = str(code.value if hasattr(code, "value") else code)
    legs = {key: round(float(value), 6) for key, value in sorted(figure.legs.items())}
    payload: dict[str, Any] = {
        "figure": code_text,
        "legs": legs,
        "leg_sequence": [round(float(value), 6) for value in figure.ordered_lengths()],
        "hook_start_deg": figure.hook_start_deg,
        "hook_end_deg": figure.hook_end_deg,
        "bend_angles_deg": [round(float(angle), 4) for angle in figure.bend_angles_deg],
    }
    radii = getattr(figure, "bend_radii_mm", None)
    if not radii:
        radii = getattr(figure, "bend_radii", None)
    if radii:
        payload["bend_radii_mm"] = [round(float(value), 6) for value in radii]
    return payload


def normalize_geometry(geometry: dict[str, Any] | None) -> dict[str, Any]:
    """La misma forma que `canonical_geometry`, leída de un diccionario ya guardado."""
    raw = geometry or {}
    legs = {
        str(key): round(float(value), 6)
        for key, value in sorted((raw.get("legs") or {}).items())
    }
    payload: dict[str, Any] = {
        "figure": str(raw.get("figure") or ""),
        "legs": legs,
        "leg_sequence": [round(float(value), 6) for value in (raw.get("leg_sequence") or [])],
        "hook_start_deg": raw.get("hook_start_deg"),
        "hook_end_deg": raw.get("hook_end_deg"),
        "bend_angles_deg": [round(float(value), 4) for value in (raw.get("bend_angles_deg") or [])],
    }
    if raw.get("bend_radii_mm"):
        payload["bend_radii_mm"] = [round(float(value), 6) for value in raw["bend_radii_mm"]]
    return payload


def geometry_part(row: dict[str, Any]) -> dict[str, Any]:
    """Corte y figura. Es lo que una corrección geométrica puede aceptar."""
    try:
        cut = round(float(row.get("cut_length_m") or 0), 6)
    except (TypeError, ValueError):
        cut = 0.0
    return {"cut_length_m": cut, "geometry": normalize_geometry(row.get("geometry") or {})}


def _opt_kg(value: Any) -> float | None:
    if value is None:
        return None
    return round(float(value), 6)


def _locations(points: Any) -> list[list[float]]:
    found: list[list[float]] = []
    for pair in points or []:
        found.append([round(float(pair[0]), 6), round(float(pair[1]), 6)])
    return found


_IDENTITY_KEYS = (
    "row_id",
    "mark",
    "diameter",
    "quantity",
    "elements",
    "cad_handles",
    "source_refs",
    "locations_xy",
    "declared_weight_kg",
)


def canonical_mark_record(mark: Any, index: int) -> dict[str, Any]:
    """Fila canónica: identidad, traza y geometría completa."""
    from despiece.models.schedule import effective_link_id

    return {
        "row_id": effective_link_id(mark, index),
        "mark": mark.mark,
        "diameter": mark.diameter_code,
        "quantity": int(mark.quantity),
        "cut_length_m": round(float(mark.cut_length_m), 6),
        "elements": sorted(mark.element_ids or []),
        "cad_handles": list(mark.cad_handles or []),
        "source_refs": list(mark.source_refs or []),
        "locations_xy": _locations(mark.locations_xy),
        "declared_weight_kg": _opt_kg(mark.declared_weight_kg),
        "geometry": canonical_geometry(mark.figure),
    }


def _normalize_mark(row: dict[str, Any]) -> dict[str, Any]:
    part = geometry_part(row)
    return {
        "row_id": str(row.get("row_id") or ""),
        "mark": str(row.get("mark") or ""),
        "diameter": str(row.get("diameter") or ""),
        "quantity": int(row.get("quantity") or 0),
        "cut_length_m": part["cut_length_m"],
        "elements": [str(item) for item in (row.get("elements") or [])],
        "cad_handles": [str(item) for item in (row.get("cad_handles") or [])],
        "source_refs": [str(item) for item in (row.get("source_refs") or [])],
        "locations_xy": _locations(row.get("locations_xy")),
        "declared_weight_kg": _opt_kg(row.get("declared_weight_kg")),
        "geometry": part["geometry"],
    }


def canonical_schedule_document(schedule: Any) -> dict[str, Any]:
    """Documento que ata la cartilla a la geometría importada. No incluye notas."""
    marks = [
        _normalize_mark(canonical_mark_record(mark, index))
        for index, mark in enumerate(schedule.marks)
    ]
    marks.sort(key=lambda row: (row["row_id"], row["mark"], row["diameter"], row["cut_length_m"]))
    return {
        "project_name": schedule.project_name or "",
        "project_code": schedule.project_code or "",
        "building": schedule.building or "",
        "source_file_weight_kg": _opt_kg(schedule.source_file_weight_kg),
        "marks": marks,
    }


def normalize_schedule_document(document: dict[str, Any] | None) -> dict[str, Any]:
    raw = document or {}
    marks = [_normalize_mark(row) for row in (raw.get("marks") or []) if isinstance(row, dict)]
    marks.sort(key=lambda row: (row["row_id"], row["mark"], row["diameter"], row["cut_length_m"]))
    return {
        "project_name": str(raw.get("project_name") or ""),
        "project_code": str(raw.get("project_code") or ""),
        "building": str(raw.get("building") or ""),
        "source_file_weight_kg": _opt_kg(raw.get("source_file_weight_kg")),
        "marks": marks,
    }


def identity_part(document: dict[str, Any]) -> dict[str, Any]:
    """Lo que no se corrige con una aceptación geométrica."""
    normalized = normalize_schedule_document(document)
    return {
        "project_name": normalized["project_name"],
        "project_code": normalized["project_code"],
        "building": normalized["building"],
        "source_file_weight_kg": normalized["source_file_weight_kg"],
        "marks": [{key: row[key] for key in _IDENTITY_KEYS} for row in normalized["marks"]],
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
