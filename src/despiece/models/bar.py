"""Instancias y marcas de barras de refuerzo."""

from __future__ import annotations

from pydantic import BaseModel, Field, computed_field

from despiece.models.diameters import Diameter, resolve_diameter
from despiece.models.figures import RebarFigure


class BarInstance(BaseModel):
    """Una barra concreta (o un conjunto idéntico) antes de agrupar en marca."""

    diameter_code: str
    figure: RebarFigure
    quantity: int = Field(default=1, gt=0)
    element_id: str = Field(description="Ej. V-12, C-3, Losa-P4")
    element_type: str = Field(default="", description="viga | columna | losa | zapata | ...")
    level: str = Field(default="", description="Nivel / piso")
    source_ref: str = Field(
        default="",
        description="Referencia al plano, detalle o entidad CAD de origen",
    )
    notes: str = ""
    cut_length_m: float | None = Field(
        default=None,
        description="Longitud de corte; si es None se calcula del figure",
    )
    original_mark: str = Field(
        default="",
        description="Marca original del proveedor/CAD (no regenerar al agrupar)",
    )
    original_shape: str = Field(
        default="",
        description="Código de figura/Bend_Type original del documento",
    )
    weight_cut_kg: float | None = Field(
        default=None,
        description="Peso declarado en origen (p.ej. Weight_-_CUT)",
    )
    cad_handle: str = Field(default="", description="Handle CAD del bloque/fila")
    location_xy: tuple[float, float] | None = Field(
        default=None,
        description="Ubicación INSERT en el plano (x, y)",
    )

    def diameter(self) -> Diameter:
        return resolve_diameter(self.diameter_code)

    def grouping_key(self) -> tuple:
        length = round(self.resolved_cut_length_m(), 4)
        if self.original_mark:
            return (
                "orig",
                self.element_id,
                self.original_mark,
                self.diameter_code,
                self.figure.signature(),
                length,
            )
        return (self.diameter_code, self.figure.signature(), length)

    def resolved_cut_length_m(self) -> float:
        if self.cut_length_m is not None:
            return self.cut_length_m
        from despiece.geometry.lengths import developed_length

        return developed_length(self.figure, self.diameter())


class BarMark(BaseModel):
    """
    Marca de despiece (N1, N2...): barras idénticas agrupadas.

    Es la unidad que aparece en la cartilla de figuración.
    """

    mark: str = Field(description="Identificador comercial de marca, ej. N1 / 01")
    link_id: str = Field(
        default="",
        description=(
            "ID interno único de fila para linking UI/plano "
            "(permite dos filas con el mismo mark comercial)"
        ),
    )
    diameter_code: str
    figure: RebarFigure
    cut_length_m: float = Field(gt=0)
    quantity: int = Field(gt=0)
    element_ids: list[str] = Field(default_factory=list)
    source_refs: list[str] = Field(default_factory=list)
    cad_handles: list[str] = Field(
        default_factory=list,
        description="Handles CAD de las instancias agrupadas (orden de aparición, sin inventar)",
    )
    locations_xy: list[tuple[float, float]] = Field(
        default_factory=list,
        description="Ubicaciones INSERT (x, y) de las instancias agrupadas",
    )
    notes: str = ""
    declared_weight_kg: float | None = Field(
        default=None,
        description="Peso declarado en origen (suma Weight_-_CUT); no reemplaza el calculado",
    )

    def diameter(self) -> Diameter:
        return resolve_diameter(self.diameter_code)

    @computed_field  # type: ignore[prop-decorator]
    @property
    def total_length_m(self) -> float:
        return self.cut_length_m * self.quantity

    @computed_field  # type: ignore[prop-decorator]
    @property
    def total_weight_kg(self) -> float:
        """Peso calculado con la tabla interna de diámetros."""
        return self.total_length_m * self.diameter().weight_kg_per_m

    @property
    def weight_delta_kg(self) -> float | None:
        if self.declared_weight_kg is None:
            return None
        return round(self.declared_weight_kg - self.total_weight_kg, 4)

    def to_schedule_dict(self) -> dict:
        legs = self.figure.legs
        return {
            "mark": self.mark,
            "link_id": self.link_id or self.mark,
            "diameter": self.diameter_code,
            "figure": str(
                self.figure.code.value
                if hasattr(self.figure.code, "value")
                else self.figure.code
            ),
            "A": legs.get("A"),
            "B": legs.get("B"),
            "C": legs.get("C"),
            "D": legs.get("D"),
            "E": legs.get("E"),
            "F": legs.get("F"),
            "G": legs.get("G"),
            "H": legs.get("H"),
            "J": legs.get("J"),
            "K": legs.get("K"),
            "cut_length_m": round(self.cut_length_m, 3),
            "quantity": self.quantity,
            "total_length_m": round(self.total_length_m, 3),
            "total_weight_kg": round(self.total_weight_kg, 2),
            "declared_weight_kg": (
                round(self.declared_weight_kg, 2)
                if self.declared_weight_kg is not None
                else None
            ),
            "elements": ", ".join(self.element_ids),
            "notes": self.notes,
        }
