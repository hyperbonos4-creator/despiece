"""Figuras de doblado parametrizadas (estilo cartilla / DL-NET)."""

from __future__ import annotations

from enum import Enum

from pydantic import BaseModel, Field, field_validator, model_validator


class FigureCode(str, Enum):  # noqa: UP042  # el JSON guarda el valor, no el nombre de StrEnum
    """Códigos de figura estándar del motor (extensibles)."""

    STRAIGHT = "01"  # Recta
    HOOK_ONE = "02"  # Recta + gancho un extremo
    HOOK_BOTH = "03"  # Recta + gancho ambos extremos
    L_SHAPE = "11"  # Forma L (2 tramos)
    U_SHAPE = "21"  # Forma U (3 tramos)
    Z_SHAPE = "31"  # Forma Z
    STIRRUP_CLOSED = "41"  # Estribo cerrado rectangular
    STIRRUP_OPEN = "42"  # Estribo abierto / estribo en U
    CUSTOM = "99"  # Figura libre por segmentos


LEG_LABELS = ("A", "B", "C", "D", "E", "F", "G", "H", "J", "K")


class RebarFigure(BaseModel):
    """
    Geometría de una barra figurada.

    Las medidas de tramos se expresan en metros (unidad interna del motor).
    Los ganchos pueden modelarse como tramos adicionales o flags.
    """

    code: FigureCode | str = Field(description="Código de figura, ej. 01, 11, 41")
    legs: dict[str, float] = Field(
        default_factory=dict,
        description="Tramos nominados A, B, C... en metros",
    )
    bend_angles_deg: list[float] = Field(
        default_factory=list,
        description="Ángulos de doblez entre tramos consecutivos",
    )
    hook_start_deg: float | None = Field(
        default=None,
        description="Gancho inicial: 90 o 180, si aplica",
    )
    hook_end_deg: float | None = Field(
        default=None,
        description="Gancho final: 90 o 180, si aplica",
    )
    description: str = ""

    @field_validator("legs")
    @classmethod
    def positive_legs(cls, value: dict[str, float]) -> dict[str, float]:
        for label, length in value.items():
            if length < 0:
                raise ValueError(f"Tramo {label} no puede ser negativo")
        return value

    @model_validator(mode="after")
    def normalize_labels(self) -> RebarFigure:
        # Orden estable A, B, C...
        ordered = {
            k: self.legs[k]
            for k in LEG_LABELS
            if k in self.legs
        }
        extras = {k: v for k, v in self.legs.items() if k not in ordered}
        self.legs = {**ordered, **extras}
        return self

    def ordered_lengths(self) -> list[float]:
        return [self.legs[k] for k in LEG_LABELS if k in self.legs]

    def signature(self) -> tuple:
        """Clave para agrupar barras geométricamente iguales."""
        legs_key = tuple(round(v, 4) for v in self.ordered_lengths())
        return (
            str(self.code.value if isinstance(self.code, FigureCode) else self.code),
            legs_key,
            self.hook_start_deg,
            self.hook_end_deg,
            tuple(round(a, 1) for a in self.bend_angles_deg),
        )
