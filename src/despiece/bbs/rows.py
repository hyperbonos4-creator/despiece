"""Fila normalizada de cartilla BBS (CAD o SDI)."""

from __future__ import annotations

from pydantic import BaseModel, Field


class BbsRow(BaseModel):
    """Una fila de cartilla con identidad y geometría de fabricación."""

    mark: str
    element: str = ""
    size: str = ""
    members: int | None = None
    qty_each: int | None = None
    total: int = 0
    cut_mm: float = 0.0
    shape: str = ""
    A: float | None = None
    B: float | None = None
    C: float | None = None
    D: float | None = None
    E: float | None = None
    F: float | None = None
    G: float | None = None
    H: float | None = None
    J: float | None = None
    K: float | None = None
    weight_cut_kg: float | None = None
    block: str = ""
    cad_handle: str = ""
    location_xy: tuple[float, float] | None = None
    source: str = Field(default="", description="cad | sdi | merged")
    raw: dict = Field(default_factory=dict)
