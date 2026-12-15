"""Diámetros comerciales de acero de refuerzo (ASTM / uso Colombia)."""

from __future__ import annotations

from enum import Enum

from pydantic import BaseModel, Field


class DiameterCode(str, Enum):  # noqa: UP042  # el JSON guarda el valor, no el nombre de StrEnum
    """Códigos usuales en planos y cartillas colombianas."""

    N2 = "#2"
    N3 = "#3"
    N4 = "#4"
    N5 = "#5"
    N6 = "#6"
    N7 = "#7"
    N8 = "#8"
    N9 = "#9"
    N10 = "#10"
    N11 = "#11"
    D6 = "6mm"
    D8 = "8mm"
    D10 = "10mm"
    D12 = "12mm"
    D16 = "16mm"
    D20 = "20mm"
    D25 = "25mm"


class Diameter(BaseModel):
    """Diámetro con propiedades físicas para cuantificación."""

    code: str = Field(description="Etiqueta comercial, ej. #4 o 1/2\"")
    nominal_mm: float = Field(gt=0, description="Diámetro nominal en milímetros")
    weight_kg_per_m: float = Field(gt=0, description="Peso unitario kg/m")
    area_cm2: float = Field(gt=0, description="Área de sección cm²")

    @property
    def nominal_m(self) -> float:
        return self.nominal_mm / 1000.0

    def label(self) -> str:
        return self.code


# Tabla de referencia ASTM A615 / equivalencias frecuentes en Colombia.
DIAMETER_TABLE: dict[str, Diameter] = {
    "#2": Diameter(code="#2", nominal_mm=6.4, weight_kg_per_m=0.249, area_cm2=0.32),
    "#3": Diameter(code="#3", nominal_mm=9.5, weight_kg_per_m=0.560, area_cm2=0.71),
    "#4": Diameter(code="#4", nominal_mm=12.7, weight_kg_per_m=0.994, area_cm2=1.29),
    "#5": Diameter(code="#5", nominal_mm=15.9, weight_kg_per_m=1.552, area_cm2=2.00),
    "#6": Diameter(code="#6", nominal_mm=19.1, weight_kg_per_m=2.235, area_cm2=2.87),
    "#7": Diameter(code="#7", nominal_mm=22.2, weight_kg_per_m=3.042, area_cm2=3.87),
    "#8": Diameter(code="#8", nominal_mm=25.4, weight_kg_per_m=3.973, area_cm2=5.10),
    "#9": Diameter(code="#9", nominal_mm=28.7, weight_kg_per_m=5.060, area_cm2=6.45),
    "#10": Diameter(code="#10", nominal_mm=32.3, weight_kg_per_m=6.404, area_cm2=8.19),
    "#11": Diameter(code="#11", nominal_mm=35.8, weight_kg_per_m=7.907, area_cm2=10.06),
    '1/4"': Diameter(code='1/4"', nominal_mm=6.4, weight_kg_per_m=0.249, area_cm2=0.32),
    '3/8"': Diameter(code='3/8"', nominal_mm=9.5, weight_kg_per_m=0.560, area_cm2=0.71),
    '1/2"': Diameter(code='1/2"', nominal_mm=12.7, weight_kg_per_m=0.994, area_cm2=1.29),
    '5/8"': Diameter(code='5/8"', nominal_mm=15.9, weight_kg_per_m=1.552, area_cm2=2.00),
    '3/4"': Diameter(code='3/4"', nominal_mm=19.1, weight_kg_per_m=2.235, area_cm2=2.87),
    '7/8"': Diameter(code='7/8"', nominal_mm=22.2, weight_kg_per_m=3.042, area_cm2=3.87),
    '1"': Diameter(code='1"', nominal_mm=25.4, weight_kg_per_m=3.973, area_cm2=5.10),
    "6mm": Diameter(code="6mm", nominal_mm=6.0, weight_kg_per_m=0.222, area_cm2=0.28),
    "8mm": Diameter(code="8mm", nominal_mm=8.0, weight_kg_per_m=0.395, area_cm2=0.50),
    "10mm": Diameter(code="10mm", nominal_mm=10.0, weight_kg_per_m=0.617, area_cm2=0.79),
    "12mm": Diameter(code="12mm", nominal_mm=12.0, weight_kg_per_m=0.888, area_cm2=1.13),
    "14mm": Diameter(code="14mm", nominal_mm=14.0, weight_kg_per_m=1.208, area_cm2=1.54),
    "16mm": Diameter(code="16mm", nominal_mm=16.0, weight_kg_per_m=1.578, area_cm2=2.01),
    "20mm": Diameter(code="20mm", nominal_mm=20.0, weight_kg_per_m=2.466, area_cm2=3.14),
    "25mm": Diameter(code="25mm", nominal_mm=25.0, weight_kg_per_m=3.853, area_cm2=4.91),
    "32mm": Diameter(code="32mm", nominal_mm=32.0, weight_kg_per_m=6.313, area_cm2=8.04),
    "40mm": Diameter(code="40mm", nominal_mm=40.0, weight_kg_per_m=9.864, area_cm2=12.57),
}


_ALIASES: dict[str, str] = {
    "2": "#2",
    "3": "#3",
    "4": "#4",
    "5": "#5",
    "6": "#6",
    "7": "#7",
    "8": "#8",
    "9": "#9",
    "10": "#10",
    "11": "#11",
    "n2": "#2",
    "n3": "#3",
    "n4": "#4",
    "n5": "#5",
    "n6": "#6",
    "n7": "#7",
    "n8": "#8",
    "1/4": '1/4"',
    "3/8": '3/8"',
    "1/2": '1/2"',
    "5/8": '5/8"',
    "3/4": '3/4"',
    "7/8": '7/8"',
    "1": '1"',
}


def resolve_diameter(code: str) -> Diameter:
    """Resuelve un diámetro desde etiqueta comercial o alias."""
    key = code.strip()
    if key in DIAMETER_TABLE:
        return DIAMETER_TABLE[key]
    lowered = key.lower().replace(" ", "")
    if lowered in DIAMETER_TABLE:
        return DIAMETER_TABLE[lowered]
    if lowered in _ALIASES:
        return DIAMETER_TABLE[_ALIASES[lowered]]
    if not key.startswith("#") and f"#{key}" in DIAMETER_TABLE:
        return DIAMETER_TABLE[f"#{key}"]
    raise ValueError(f"Diámetro desconocido: {code!r}")
