"""Contratos del plan de corte (artefacto derivado; no muta Schedule)."""

from __future__ import annotations

from pydantic import BaseModel, Field


ENGINE_VERSION = "3.0.0-mvp"


class CutDemand(BaseModel):
    mark: str
    diameter_code: str
    length_m: float = Field(gt=0)
    quantity: int = Field(gt=0)


class CutPiece(BaseModel):
    mark: str
    length_m: float = Field(gt=0)
    count: int = Field(gt=0, default=1)


class CutPattern(BaseModel):
    stock_length_m: float
    cuts: list[CutPiece] = Field(default_factory=list)
    remnant_m: float = 0.0
    scrap_m: float = 0.0
    kerf_total_m: float = 0.0
    bar_count: int = Field(default=1, ge=1, description="Varillas idénticas con este patrón")


class DiameterCutPlan(BaseModel):
    diameter_code: str
    stock_length_m: float
    patterns: list[CutPattern] = Field(default_factory=list)
    bars_used: int = 0
    total_demand_length_m: float = 0.0
    total_stock_length_m: float = 0.0
    total_kerf_m: float = 0.0
    utilization_pct: float = 0.0
    solver: str = "heuristic_ffd"


class WasteReport(BaseModel):
    scrap_m: float = 0.0
    scrap_kg: float = 0.0
    remnant_reusable_m: float = 0.0
    remnant_reusable_kg: float = 0.0
    useful_kg: float = 0.0
    stock_kg: float = 0.0
    utilization_pct: float = 0.0
    by_diameter: list[dict] = Field(default_factory=list)


class CutPlan(BaseModel):
    project_name: str = ""
    engine_version: str = ENGINE_VERSION
    export_unit: str = "m"
    schedule_hash: str = ""
    profile_hash: str = ""
    per_diameter: list[DiameterCutPlan] = Field(default_factory=list)
    waste: WasteReport = Field(default_factory=WasteReport)
    notes: list[str] = Field(default_factory=list)
