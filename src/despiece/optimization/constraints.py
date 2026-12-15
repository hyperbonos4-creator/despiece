"""Perfil de planta: longitudes comerciales, kerf, remanentes."""

from __future__ import annotations

import hashlib
import json
from typing import Any, Literal

from pydantic import BaseModel, Field


class PlantProfile(BaseModel):
    """Parámetros de corte en planta (no cambian la cartilla aprobada)."""

    name: str = "default"
    commercial_lengths_m: list[float] = Field(default_factory=lambda: [12.0])
    # Longitudes por diámetro (opcional); si falta, usa commercial_lengths_m
    lengths_by_diameter_m: dict[str, list[float]] = Field(default_factory=dict)
    kerf_m: float = Field(default=0.003, ge=0.0)
    min_remnant_m: float = Field(default=0.50, ge=0.0)
    max_pieces_per_bar: int | None = None
    allow_mixed_marks_on_stock: bool = True
    min_piece_length_m: float = Field(default=0.05, gt=0.0)
    max_piece_length_m: float | None = None
    export_unit: Literal["m", "cm"] = "m"

    def length_scale(self) -> float:
        """Factor para exportar longitudes (interno siempre en metros)."""
        return 100.0 if self.export_unit == "cm" else 1.0

    def stock_lengths_for(self, diameter_code: str) -> list[float]:
        custom = self.lengths_by_diameter_m.get(diameter_code)
        lengths = list(custom) if custom else list(self.commercial_lengths_m)
        if not lengths:
            raise ValueError("PlantProfile sin longitudes comerciales")
        return sorted({float(x) for x in lengths}, reverse=True)

    def primary_stock_m(self, diameter_code: str) -> float:
        return self.stock_lengths_for(diameter_code)[0]

    def profile_hash(self) -> str:
        payload = self.model_dump(mode="json")
        raw = json.dumps(payload, sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()

    @classmethod
    def from_file(cls, path: str | Any) -> PlantProfile:
        from pathlib import Path

        data = json.loads(Path(path).read_text(encoding="utf-8"))
        return cls.model_validate(data)


DEFAULT_PLANT = PlantProfile()
