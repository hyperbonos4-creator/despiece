"""
Exportación hacia formato de proveedor / cartilla tipo DL-NET.

No existe API pública documentada de DL-NET Nimbus para importar cartillas
externas. Este módulo genera:
  1. Excel estructurado (hoja Pedido) con columnas compatibles con digitación
     o importación manual/asistida.
  2. CSV UTF-8 del mismo contenido.
  3. JSON de pedido (intercambio con otros sistemas).

Las longitudes de tramos se exportan en **centímetros** (práctica frecuente
en cartillas de figuración en Colombia). El peso permanece en kg.

Gate de fabricación: una cartilla `approved` solo se exporta si su
`approval_content_hash` sigue coincidiendo con el contenido actual.
Los borradores se exportan solo como vista previa «BORRADOR — NO FABRICAR».
"""

from __future__ import annotations

import csv
import hashlib
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from despiece.models.schedule import Schedule

LengthUnit = Literal["cm", "m"]

DRAFT_FABRICATION_LABEL = "BORRADOR — NO FABRICAR"
APPROVED_FABRICATION_LABEL = "APPROVED"

PROVEEDOR_HEADERS = [
    "Posicion",
    "Diametro",
    "Figura",
    "A",
    "B",
    "C",
    "D",
    "E",
    "F",
    "G",
    "H",
    "J",
    "K",
    "Longitud",
    "Cantidad",
    "Peso_unit_kg",
    "Peso_total_kg",
    "Elemento",
    "Observaciones",
]


@dataclass(frozen=True)
class SupplierExportGate:
    """Resultado del control previo a generar archivos de proveedor."""

    supplier_name: str
    length_unit: LengthUnit
    fabrication_allowed: bool
    document_status: str
    content_hash: str
    approval_content_hash: str
    approval_verification_hash: str
    package_hash: str


def _factor(unit: LengthUnit) -> float:
    return 100.0 if unit == "cm" else 1.0


def schedule_to_supplier_rows(
    schedule: Schedule,
    *,
    length_unit: LengthUnit = "cm",
) -> list[dict[str, Any]]:
    """Convierte la cartilla interna a filas planas para proveedor."""
    factor = _factor(length_unit)
    rows: list[dict[str, Any]] = []
    for row in schedule.rows():
        weight_unit = (
            round(row.total_weight_kg / row.quantity, 3) if row.quantity else 0.0
        )
        rows.append(
            {
                "Posicion": row.mark,
                "Diametro": row.diameter,
                "Figura": row.figure,
                "A": _scale(row.A, factor),
                "B": _scale(row.B, factor),
                "C": _scale(row.C, factor),
                "D": _scale(row.D, factor),
                "E": _scale(row.E, factor),
                "F": _scale(row.F, factor),
                "G": _scale(row.G, factor),
                "H": _scale(row.H, factor),
                "J": _scale(row.J, factor),
                "K": _scale(row.K, factor),
                "Longitud": round(row.cut_length_m * factor, 1),
                "Cantidad": row.quantity,
                "Peso_unit_kg": weight_unit,
                "Peso_total_kg": row.total_weight_kg,
                "Elemento": row.elements,
                "Observaciones": row.notes,
            }
        )
    return rows


def export_package_hash(
    *,
    content_hash: str,
    supplier_name: str,
    length_unit: LengthUnit,
    document_status: str,
    approval_content_hash: str,
    approval_verification_hash: str,
    rows: list[dict[str, Any]],
) -> str:
    """Huella del paquete enviado (pedido + proveedor + unidad + filas)."""
    payload = {
        "content_hash": content_hash,
        "supplier": supplier_name or "",
        "length_unit": length_unit,
        "document_status": document_status,
        "approval_content_hash": approval_content_hash or "",
        "approval_verification_hash": approval_verification_hash or "",
        "rows": rows,
    }
    raw = json.dumps(payload, sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def assert_supplier_export_allowed(
    schedule: Schedule,
    *,
    length_unit: LengthUnit = "cm",
    supplier_name: str = "",
) -> SupplierExportGate:
    """
    Control único de exportación a proveedor.

    - `approved`: exige huellas de aprobación vigentes y proveedor coherente.
    - resto: permite vista previa marcada como BORRADOR — NO FABRICAR.
    """
    from despiece.models.review import ReviewValidationError
    from despiece.validation.engine import schedule_content_hash

    if length_unit not in {"cm", "m"}:
        raise ReviewValidationError("Unidad de tramos inválida (use cm o m).")

    requested = (supplier_name or "").strip()
    frozen_supplier = (schedule.supplier or "").strip()
    effective_supplier = requested or frozen_supplier
    content_hash = schedule_content_hash(schedule)
    status = (schedule.status or "").strip().lower()

    if status == "approved":
        if requested and requested != frozen_supplier:
            raise ReviewValidationError(
                "No se puede cambiar el proveedor de una cartilla aprobada "
                "sin re-aprobar. "
                f"Aprobado para {frozen_supplier!r}; solicitado {requested!r}."
            )

        from despiece.validation.approval_seal import assert_approved_export_integrity

        # Misma evidencia criptográfica que Excel/JSON generales.
        assert_approved_export_integrity(schedule)
        # content_hash ya revalidado dentro del control central
        content_hash = schedule_content_hash(schedule)
        approval_content = (schedule.approval_content_hash or "").strip().lower()
        approval_report = (schedule.approval_verification_hash or "").strip().lower()

        document_status = APPROVED_FABRICATION_LABEL
        fabrication_allowed = True
        approval_content_hash = approval_content
        approval_verification_hash = approval_report
    else:
        document_status = DRAFT_FABRICATION_LABEL
        fabrication_allowed = False
        approval_content_hash = ""
        approval_verification_hash = ""

    rows = schedule_to_supplier_rows(schedule, length_unit=length_unit)
    package = export_package_hash(
        content_hash=content_hash,
        supplier_name=effective_supplier,
        length_unit=length_unit,
        document_status=document_status,
        approval_content_hash=approval_content_hash,
        approval_verification_hash=approval_verification_hash,
        rows=rows,
    )
    return SupplierExportGate(
        supplier_name=effective_supplier,
        length_unit=length_unit,
        fabrication_allowed=fabrication_allowed,
        document_status=document_status,
        content_hash=content_hash,
        approval_content_hash=approval_content_hash,
        approval_verification_hash=approval_verification_hash,
        package_hash=package,
    )


def _export_meta_rows(schedule: Schedule, gate: SupplierExportGate) -> list[tuple[str, Any]]:
    nota = (
        "PEDIDO APROBADO PARA FABRICACIÓN. Validar figuras con el proveedor."
        if gate.fabrication_allowed
        else (
            f"{DRAFT_FABRICATION_LABEL}. Vista previa únicamente; "
            "no enviar a fabricación ni digitar como pedido aprobado."
        )
    )
    return [
        ("Proyecto", schedule.project_name),
        ("Codigo", schedule.project_code),
        ("Proveedor", gate.supplier_name),
        ("Elaboro", schedule.prepared_by),
        ("Reviso", schedule.reviewed_by or ""),
        ("Estado", gate.document_status),
        ("Fabricacion_permitida", "SI" if gate.fabrication_allowed else "NO"),
        ("Unidad_tramos", gate.length_unit),
        ("Barras_totales", schedule.total_bars),
        ("Peso_total_kg", schedule.total_weight_kg),
        ("content_hash", gate.content_hash),
        ("approval_content_hash", gate.approval_content_hash or "—"),
        ("approval_verification_hash", gate.approval_verification_hash or "—"),
        ("approval_seal", schedule.approval_seal or "—"),
        ("export_package_hash", gate.package_hash),
        ("Nota", nota),
    ]


def export_supplier_excel(
    schedule: Schedule,
    path: str | Path,
    *,
    length_unit: LengthUnit = "cm",
    supplier_name: str = "",
) -> Path:
    """Excel de pedido listo para enviar / digitar en DL-NET."""
    # Siempre revalida: no se acepta un SupplierExportGate externo/reutilizado.
    gate = assert_supplier_export_allowed(
        schedule, length_unit=length_unit, supplier_name=supplier_name
    )
    output = Path(path)
    output.parent.mkdir(parents=True, exist_ok=True)

    wb = Workbook()
    ws = wb.active
    ws.title = "Pedido"

    title = (
        "PEDIDO DE ACERO FIGURADO"
        if gate.fabrication_allowed
        else f"PEDIDO DE ACERO FIGURADO — {DRAFT_FABRICATION_LABEL}"
    )
    ws["A1"] = title
    ws["A1"].font = Font(bold=True, size=14)
    ws.merge_cells("A1:O1")

    for idx, (label, value) in enumerate(_export_meta_rows(schedule, gate), start=3):
        ws.cell(row=idx, column=1, value=label).font = Font(bold=True)
        ws.cell(row=idx, column=2, value=value)

    header_row = 20
    fill = PatternFill("solid", fgColor="833C0C")
    font = Font(bold=True, color="FFFFFF")
    thin = Border(
        left=Side(style="thin", color="CCCCCC"),
        right=Side(style="thin", color="CCCCCC"),
        top=Side(style="thin", color="CCCCCC"),
        bottom=Side(style="thin", color="CCCCCC"),
    )

    for col, title_h in enumerate(PROVEEDOR_HEADERS, start=1):
        cell = ws.cell(row=header_row, column=col, value=title_h)
        cell.fill = fill
        cell.font = font
        cell.alignment = Alignment(horizontal="center")
        cell.border = thin

    for r_idx, row in enumerate(
        schedule_to_supplier_rows(schedule, length_unit=gate.length_unit),
        start=header_row + 1,
    ):
        for c_idx, key in enumerate(PROVEEDOR_HEADERS, start=1):
            cell = ws.cell(row=r_idx, column=c_idx, value=row[key])
            cell.border = thin

    summary = wb.create_sheet("Resumen")
    summary["A1"] = "Peso por diametro (kg)"
    summary["A1"].font = Font(bold=True)
    summary["A3"] = "Diametro"
    summary["B3"] = "Peso_kg"
    for idx, (dia, weight) in enumerate(schedule.weight_by_diameter().items(), start=4):
        summary.cell(row=idx, column=1, value=dia)
        summary.cell(row=idx, column=2, value=weight)

    figs = wb.create_sheet("Figuras")
    figs["A1"] = "Codigo"
    figs["B1"] = "Descripcion"
    figs["A1"].font = Font(bold=True)
    figs["B1"].font = Font(bold=True)
    catalog = {
        "01": "Barra recta",
        "02": "Recta con gancho un extremo",
        "03": "Recta con ganchos ambos extremos",
        "11": "Figura en L",
        "21": "Figura en U",
        "31": "Figura en Z",
        "41": "Estribo cerrado",
        "42": "Estribo abierto",
        "99": "Personalizada",
    }
    used = {str(r.figure) for r in schedule.rows()}
    for idx, code in enumerate(sorted(used), start=2):
        figs.cell(row=idx, column=1, value=code)
        figs.cell(row=idx, column=2, value=catalog.get(code, ""))

    widths = [10, 10, 8, 8, 8, 8, 8, 8, 8, 10, 10, 12, 12, 18, 24]
    for i, w in enumerate(widths, start=1):
        ws.column_dimensions[get_column_letter(i)].width = w

    wb.save(output)
    return output


def export_supplier_csv(
    schedule: Schedule,
    path: str | Path,
    *,
    length_unit: LengthUnit = "cm",
    supplier_name: str = "",
) -> Path:
    gate = assert_supplier_export_allowed(
        schedule, length_unit=length_unit, supplier_name=supplier_name
    )
    output = Path(path)
    output.parent.mkdir(parents=True, exist_ok=True)
    rows = schedule_to_supplier_rows(schedule, length_unit=gate.length_unit)
    with output.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=PROVEEDOR_HEADERS)
        writer.writeheader()
        writer.writerows(rows)
        # Pie de auditoría (no rompe DictWriter de datos; comentario al final)
        fh.write(
            f"# Estado={gate.document_status}; "
            f"Fabricacion_permitida={'SI' if gate.fabrication_allowed else 'NO'}; "
            f"export_package_hash={gate.package_hash}; "
            f"approval_content_hash={gate.approval_content_hash or '-'}; "
            f"content_hash={gate.content_hash}\n"
        )
    return output


def export_supplier_json(
    schedule: Schedule,
    path: str | Path,
    *,
    length_unit: LengthUnit = "cm",
    supplier_name: str = "",
) -> Path:
    gate = assert_supplier_export_allowed(
        schedule, length_unit=length_unit, supplier_name=supplier_name
    )
    output = Path(path)
    output.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "format": "despiece.supplier.v1",
        "compatible_with": ["DL-NET cartilla manual", "Excel proveedor", "CSV"],
        "length_unit": gate.length_unit,
        "project_name": schedule.project_name,
        "project_code": schedule.project_code,
        "supplier": gate.supplier_name,
        "prepared_by": schedule.prepared_by,
        "reviewed_by": schedule.reviewed_by,
        "status": gate.document_status,
        "schedule_status": schedule.status,
        "fabrication_allowed": gate.fabrication_allowed,
        "content_hash": gate.content_hash,
        "approval_content_hash": gate.approval_content_hash or None,
        "approval_verification_hash": gate.approval_verification_hash or None,
        "approval_seal": schedule.approval_seal or None,
        "export_package_hash": gate.package_hash,
        "total_bars": schedule.total_bars,
        "total_weight_kg": schedule.total_weight_kg,
        "rows": schedule_to_supplier_rows(schedule, length_unit=gate.length_unit),
        "weight_by_diameter": schedule.weight_by_diameter(),
        "notes": (
            "PEDIDO APROBADO PARA FABRICACIÓN."
            if gate.fabrication_allowed
            else (
                f"{DRAFT_FABRICATION_LABEL}. No es un pedido de fabricación. "
                "Este archivo no es un .dli nativo."
            )
        ),
    }
    output.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    return output


def export_supplier_bundle(
    schedule: Schedule,
    out_dir: str | Path,
    *,
    stem: str = "pedido",
    length_unit: LengthUnit = "cm",
    supplier_name: str = "",
) -> dict[str, Path]:
    # Preflight: falla temprano si no es exportable; cada formato revalida igual.
    assert_supplier_export_allowed(
        schedule, length_unit=length_unit, supplier_name=supplier_name
    )
    folder = Path(out_dir)
    folder.mkdir(parents=True, exist_ok=True)
    return {
        "excel": export_supplier_excel(
            schedule,
            folder / f"{stem}_proveedor.xlsx",
            length_unit=length_unit,
            supplier_name=supplier_name,
        ),
        "csv": export_supplier_csv(
            schedule,
            folder / f"{stem}_proveedor.csv",
            length_unit=length_unit,
            supplier_name=supplier_name,
        ),
        "json": export_supplier_json(
            schedule,
            folder / f"{stem}_proveedor.json",
            length_unit=length_unit,
            supplier_name=supplier_name,
        ),
    }


def _scale(value: float | None, factor: float) -> float | None:
    if value is None:
        return None
    return round(value * factor, 1)
