"""Proyecto de construcción / lote de despiece."""

from __future__ import annotations

from datetime import datetime, timezone

from pydantic import BaseModel, Field

from despiece.models.bar import BarInstance
from despiece.models.drawing import DrawingSnapshot
from despiece.models.schedule import Schedule


class Project(BaseModel):
    """Contenedor raíz: planos importados, barras detectadas y cartillas."""

    name: str
    code: str = ""
    client: str = ""
    location: str = ""
    units: str = Field(default="m", description="Unidad interna: metros")
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    drawings: list[DrawingSnapshot] = Field(default_factory=list)
    bars: list[BarInstance] = Field(default_factory=list)
    schedules: list[Schedule] = Field(default_factory=list)
    metadata: dict[str, str] = Field(default_factory=dict)
