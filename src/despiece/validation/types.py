"""Tipos del motor de verificación de cartillas."""

from __future__ import annotations

from enum import Enum
from typing import Any

from pydantic import BaseModel, Field


class CheckSeverity(str, Enum):  # noqa: UP042  # el JSON guarda el valor, no el nombre de StrEnum
    PASS = "pass"
    WARNING = "warning"
    BLOCKED = "blocked"


class VerificationStatus(str, Enum):  # noqa: UP042  # el JSON guarda el valor, no el nombre de StrEnum
    """
    Estado agregado de la cartilla tras verificar.

    PASS: todas las comprobaciones OK.
    REVIEW_REQUIRED: hay WARNING pendientes de decisión del ingeniero.
    BLOCKED: hay problemas que impiden aprobar/exportar.
    APPROVED: solo tras aprobación explícita del ingeniero (no lo asigna verify).
    """

    PASS = "pass"
    REVIEW_REQUIRED = "review_required"
    BLOCKED = "blocked"
    APPROVED = "approved"


class CheckResult(BaseModel):
    code: str
    title: str
    severity: CheckSeverity
    message: str
    details: dict[str, Any] = Field(default_factory=dict)

    @property
    def ok(self) -> bool:
        return self.severity == CheckSeverity.PASS


class ValidationProfile(BaseModel):
    """Umbrales configurables por proyecto / perfil de fabricación."""

    name: str = "default"
    # Peso: delta absoluto (kg) y relativo (%) declarado vs calculado
    weight_warning_kg: float = 5.0
    weight_block_kg: float = 50.0
    weight_warning_pct: float = 0.5
    weight_block_pct: float = 2.0
    # Si hay peso de archivo pero no por marca → WARNING (cobertura incompleta)
    warn_file_weight_without_per_mark: bool = True
    # Dimensiones / geometría
    require_positive_cut: bool = True
    require_figure_legs_when_shaped: bool = True
    validate_figure_geometry: bool = True
    # Tolerancia relativa |suma tramos - corte| / corte
    geometry_length_tolerance: float = 0.15
    geometry_length_block_tolerance: float = 0.50
    # Cantidades
    require_members_qty_coherent: bool = True
    # Marcas / elementos
    block_duplicate_marks: bool = True
    warn_missing_element: bool = True
    block_missing_element: bool = True
    # Procedencia
    require_source: bool = True
