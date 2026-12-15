"""Cartilla de figuración (Bar Bending Schedule)."""

from __future__ import annotations

from datetime import UTC, datetime

from pydantic import BaseModel, Field, computed_field, model_validator

from despiece.models.bar import BarMark


def effective_link_id(mark: BarMark, index: int) -> str:
    """ID de fila para linking: explícito o generado `{mark}::{index}`."""
    lid = (mark.link_id or "").strip()
    if lid:
        return lid
    return f"{mark.mark}::{index}"


class ScheduleRow(BaseModel):
    """Fila plana de cartilla, lista para Excel / proveedor."""

    mark: str
    diameter: str
    figure: str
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
    cut_length_m: float
    quantity: int
    total_length_m: float
    total_weight_kg: float
    declared_weight_kg: float | None = None
    elements: str = ""
    notes: str = ""


class Schedule(BaseModel):
    """Cartilla completa de un proyecto o lote de pedido."""

    project_name: str
    project_code: str = ""
    building: str = ""
    level_or_zone: str = ""
    supplier: str = ""
    prepared_by: str = ""
    reviewed_by: str = ""
    status: str = Field(default="draft", description="draft | reviewed | approved | sent")
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    marks: list[BarMark] = Field(default_factory=list)
    notes: str = ""
    origin_type: str = Field(
        default="",
        description=(
            "INTERPRETATION_DERIVED o IMPORTED_BBS, asignado al crear la cartilla. "
            "Vacío solo en cartillas anteriores a ese registro. No se lee de las notas."
        ),
    )
    provenance: dict = Field(
        default_factory=dict,
        description="Registro firmado de procedencia. Vive fuera de las notas.",
    )
    geometry_resolutions: list[dict] = Field(
        default_factory=list,
        description=(
            "Resolución explícita del ingeniero para figuras importadas incompletas. "
            "No inventa tramos. Ata la geometría canónica de esa fila."
        ),
    )
    geometry_corrections: list[dict] = Field(
        default_factory=list,
        description=(
            "Correcciones geométricas firmadas. No reescriben la foto importada. "
            "Cada una trae responsable, motivo y evidencia."
        ),
    )
    reconciliation_manifest: dict = Field(
        default_factory=dict,
        description="Manifiesto canónico de conciliación. Vacío en cartillas anteriores a v3.",
    )
    approval_seal_schema: str = Field(
        default="",
        description="Vacío conserva el sello v2. despiece.approval_seal.v3 firma el manifiesto.",
    )
    source_file_weight_kg: float | None = Field(
        default=None,
        description="Peso acumulado declarado en el archivo origen (p.ej. comentario SDI)",
    )
    approval_content_hash: str = Field(
        default="",
        description="Huella del contenido al aprobar; si cambia, la aprobación se invalida",
    )
    approved_at: datetime | None = None
    approval_verification_hash: str = Field(
        default="",
        description="content_hash del VerificationReport usado al aprobar",
    )
    approval_verification_status: str = Field(
        default="",
        description="Estado de verificación al momento de aprobar (pass/…)",
    )
    approval_engine_version: str = ""
    approval_seal: str = Field(
        default="",
        description=(
            "HMAC-SHA256 del registro de aprobación "
            "(reviewed_by, hashes, approved_at, engine). "
            "Requiere DESPIECE_APPROVAL_SECRET."
        ),
    )
    approval_artifact_hashes: dict[str, str] = Field(
        default_factory=dict,
        description=(
            "SHA-256 hex de artefactos emitidos al aprobar "
            "(aprobada_xlsx, proveedor_*, …), vinculados al sello"
        ),
    )

    @model_validator(mode="after")
    def _reject_duplicate_link_ids(self) -> Schedule:
        """
        Impide pérdidas silenciosas: IDs *efectivos* únicos.

        effective_id = link_id.strip() o «{mark}::{índice 1-based}»
        (misma regla que build_link_index).
        """
        seen: dict[str, str] = {}
        for idx, mark in enumerate(self.marks, start=1):
            lid = effective_link_id(mark, idx)
            if lid in seen:
                raise ValueError(
                    f"link_id efectivo duplicado {lid!r} "
                    f"(marcas comerciales {seen[lid]!r} y {mark.mark!r})"
                )
            seen[lid] = mark.mark
        return self

    @computed_field  # type: ignore[prop-decorator]
    @property
    def total_bars(self) -> int:
        return sum(m.quantity for m in self.marks)

    @computed_field  # type: ignore[prop-decorator]
    @property
    def total_weight_kg(self) -> float:
        """Peso calculado con tabla interna (no sustituye el declarado)."""
        return round(sum(m.total_weight_kg for m in self.marks), 2)

    @computed_field  # type: ignore[prop-decorator]
    @property
    def total_declared_weight_kg(self) -> float | None:
        parts = [m.declared_weight_kg for m in self.marks if m.declared_weight_kg is not None]
        if not parts:
            return None
        return round(sum(parts), 2)

    @computed_field  # type: ignore[prop-decorator]
    @property
    def total_length_m(self) -> float:
        return round(sum(m.total_length_m for m in self.marks), 3)

    def rows(self) -> list[ScheduleRow]:
        rows: list[ScheduleRow] = []
        for mark in self.marks:
            data = mark.to_schedule_dict()
            rows.append(ScheduleRow(**data))
        return rows

    def weight_by_diameter(self) -> dict[str, float]:
        totals: dict[str, float] = {}
        for mark in self.marks:
            totals[mark.diameter_code] = totals.get(mark.diameter_code, 0.0) + mark.total_weight_kg
        return {k: round(v, 2) for k, v in sorted(totals.items())}

    def declared_weight_by_diameter(self) -> dict[str, float]:
        totals: dict[str, float] = {}
        for mark in self.marks:
            if mark.declared_weight_kg is None:
                continue
            totals[mark.diameter_code] = (
                totals.get(mark.diameter_code, 0.0) + mark.declared_weight_kg
            )
        return {k: round(v, 2) for k, v in sorted(totals.items())}

    def weight_reconciliation(self) -> dict[str, object]:
        """Comparación peso calculado vs declarado (por marca, diámetro y total)."""
        by_mark = []
        for mark in self.marks:
            if mark.declared_weight_kg is None:
                continue
            by_mark.append(
                {
                    "mark": mark.mark,
                    "diameter": mark.diameter_code,
                    "calculated_kg": round(mark.total_weight_kg, 2),
                    "declared_kg": round(mark.declared_weight_kg, 2),
                    "delta_kg": round(mark.declared_weight_kg - mark.total_weight_kg, 2),
                }
            )
        calc_by_d = self.weight_by_diameter()
        decl_by_d = self.declared_weight_by_diameter()
        by_diameter = []
        for diam in sorted(set(calc_by_d) | set(decl_by_d)):
            calc = calc_by_d.get(diam, 0.0)
            decl = decl_by_d.get(diam)
            by_diameter.append(
                {
                    "diameter": diam,
                    "calculated_kg": calc,
                    "declared_kg": decl,
                    "delta_kg": round((decl - calc), 2) if decl is not None else None,
                }
            )
        declared = self.total_declared_weight_kg
        file_w = self.source_file_weight_kg
        return {
            "calculated_kg": self.total_weight_kg,
            "declared_kg": declared,
            "source_file_kg": file_w,
            "delta_declared_minus_calculated_kg": (
                round(declared - self.total_weight_kg, 2) if declared is not None else None
            ),
            "delta_file_minus_calculated_kg": (
                round(file_w - self.total_weight_kg, 2) if file_w is not None else None
            ),
            "by_diameter": by_diameter,
            "by_mark": by_mark,
        }
