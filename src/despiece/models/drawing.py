"""Representación estructurada de un plano CAD importado."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Literal

from pydantic import BaseModel, Field


EntityKind = Literal[
    "line",
    "polyline",
    "circle",
    "arc",
    "text",
    "mtext",
    "dimension",
    "block_ref",
    "solid",
    "hatch",
    "leader",
    "other",
]


class DrawingEntity(BaseModel):
    """Entidad geométrica o de anotación extraída del DWG/DXF."""

    id: str
    kind: EntityKind
    layer: str = "0"
    points: list[tuple[float, float, float]] = Field(default_factory=list)
    text: str | None = None
    attributes: dict[str, Any] = Field(default_factory=dict)


class DrawingLayer(BaseModel):
    name: str
    on: bool = True
    color: int | None = None
    entity_count: int = 0


class UnitScale(BaseModel):
    """Unidad original del plano y su conversión a milímetros.

    `factor_to_mm` queda en None cuando la unidad no es fiable. Las coordenadas
    del snapshot siguen en unidades del archivo; el factor solo se aplica al
    interpretar longitudes y distancias.
    """

    original_unit: str = "unknown"
    factor_to_mm: float | None = None
    source: str = "absent"
    reliable: bool = False
    insunits: int | None = None


class DrawingSnapshot(BaseModel):
    """Snapshot normalizado de un archivo CAD."""

    source_path: str
    source_format: str = Field(description="dxf | dwg")
    imported_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    units_hint: str = "unknown"
    # Ausente en JSON antiguos: la interpretación lo deriva de units_hint.
    unit_scale: UnitScale | None = None
    layers: list[DrawingLayer] = Field(default_factory=list)
    entities: list[DrawingEntity] = Field(default_factory=list)
    texts: list[DrawingEntity] = Field(default_factory=list)
    dimensions: list[DrawingEntity] = Field(default_factory=list)
    stats: dict[str, int] = Field(default_factory=dict)
    # Referencias externas (xref) que el plano declara. No se resuelven ni se dibujan.
    xrefs: list[dict[str, Any]] = Field(default_factory=list)

    def summary(self) -> dict[str, Any]:
        scale = self.unit_scale
        return {
            "source_path": self.source_path,
            "source_format": self.source_format,
            "layers": len(self.layers),
            "entities": len(self.entities),
            "texts": len(self.texts),
            "dimensions": len(self.dimensions),
            "stats": self.stats,
            "xrefs": len(self.xrefs),
            "units_hint": self.units_hint,
            "unit_scale": scale.model_dump(mode="json") if scale is not None else None,
        }
