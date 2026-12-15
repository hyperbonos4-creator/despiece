"""Exportación de cartilla a Excel (formato revisable por el ingeniero)."""

from __future__ import annotations

from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from despiece.models.schedule import Schedule

HEADERS = [
    "Marca",
    "Diámetro",
    "Figura",
    "A (m)",
    "B (m)",
    "C (m)",
    "D (m)",
    "E (m)",
    "F (m)",
    "G (m)",
    "H (m)",
    "J (m)",
    "K (m)",
    "Long. corte (m)",
    "Cantidad",
    "Long. total (m)",
    "Peso calc (kg)",
    "Peso decl. (kg)",
    "Elementos",
    "Notas",
]

_DRAFT_LABEL = "BORRADOR — NO FABRICAR"
_APPROVED_LABEL = "APPROVED"


def export_schedule_excel(schedule: Schedule, path: str | Path) -> Path:
    from despiece.validation.approval_seal import assert_approved_export_integrity

    # Toda salida que pueda decir APPROVED pasa por el control central.
    assert_approved_export_integrity(schedule)

    output = Path(path)
    output.parent.mkdir(parents=True, exist_ok=True)

    is_approved = (schedule.status or "").strip().lower() == "approved"
    document_status = _APPROVED_LABEL if is_approved else _DRAFT_LABEL

    wb = Workbook()
    ws = wb.active
    ws.title = "Cartilla"

    title = (
        "CARTILLA DE FIGURACIÓN — DESPIECE"
        if is_approved
        else f"CARTILLA DE FIGURACIÓN — DESPIECE — {_DRAFT_LABEL}"
    )
    ws["A1"] = title
    ws["A1"].font = Font(bold=True, size=14)
    ws.merge_cells("A1:T1")

    meta_rows = [
        ("Proyecto", schedule.project_name),
        ("Código", schedule.project_code),
        ("Edificio / zona", schedule.building or schedule.level_or_zone),
        ("Proveedor", schedule.supplier),
        ("Elaboró", schedule.prepared_by),
        ("Revisó", schedule.reviewed_by or ""),
        ("Estado", document_status),
        ("Estado_interno", schedule.status),
        ("Fabricacion_permitida", "SI" if is_approved else "NO"),
        ("Barras totales", schedule.total_bars),
        ("Peso calculado (kg)", schedule.total_weight_kg),
        (
            "Peso declarado (kg)",
            schedule.total_declared_weight_kg
            if schedule.total_declared_weight_kg is not None
            else schedule.source_file_weight_kg,
        ),
        ("approval_content_hash", schedule.approval_content_hash or "—"),
        ("approval_verification_hash", schedule.approval_verification_hash or "—"),
        ("approval_seal", schedule.approval_seal or "—"),
    ]
    for idx, (label, value) in enumerate(meta_rows, start=3):
        ws.cell(row=idx, column=1, value=label).font = Font(bold=True)
        ws.cell(row=idx, column=2, value=value)

    header_row = 20
    header_fill = PatternFill("solid", fgColor="1F4E79")
    header_font = Font(bold=True, color="FFFFFF")
    thin = Border(
        left=Side(style="thin", color="CCCCCC"),
        right=Side(style="thin", color="CCCCCC"),
        top=Side(style="thin", color="CCCCCC"),
        bottom=Side(style="thin", color="CCCCCC"),
    )

    for col, title_h in enumerate(HEADERS, start=1):
        cell = ws.cell(row=header_row, column=col, value=title_h)
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal="center", wrap_text=True)
        cell.border = thin

    for row_idx, row in enumerate(schedule.rows(), start=header_row + 1):
        values = [
            row.mark,
            row.diameter,
            row.figure,
            row.A,
            row.B,
            row.C,
            row.D,
            row.E,
            row.F,
            row.G,
            row.H,
            row.J,
            row.K,
            row.cut_length_m,
            row.quantity,
            row.total_length_m,
            row.total_weight_kg,
            row.declared_weight_kg,
            row.elements,
            row.notes,
        ]
        for col, value in enumerate(values, start=1):
            cell = ws.cell(row=row_idx, column=col, value=value)
            cell.border = thin
            if col >= 4 and col <= 18 and isinstance(value, (int, float)):
                cell.alignment = Alignment(horizontal="center")

    summary = wb.create_sheet("Resumen")
    summary["A1"] = "Peso por diámetro"
    summary["A1"].font = Font(bold=True, size=12)
    summary["A3"] = "Diámetro"
    summary["B3"] = "Peso (kg)"
    summary["A3"].font = Font(bold=True)
    summary["B3"].font = Font(bold=True)
    for idx, (diameter, weight) in enumerate(schedule.weight_by_diameter().items(), start=4):
        summary.cell(row=idx, column=1, value=diameter)
        summary.cell(row=idx, column=2, value=weight)
    summary.cell(row=4 + len(schedule.weight_by_diameter()), column=1, value="TOTAL")
    summary.cell(
        row=4 + len(schedule.weight_by_diameter()),
        column=2,
        value=schedule.total_weight_kg,
    )

    widths = [10, 10, 10, 10, 10, 10, 10, 10, 10, 14, 10, 14, 12, 24, 24]
    for i, width in enumerate(widths, start=1):
        ws.column_dimensions[get_column_letter(i)].width = width
    summary.column_dimensions["A"].width = 14
    summary.column_dimensions["B"].width = 14

    wb.save(output)
    return output
