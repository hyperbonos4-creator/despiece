"""Export Plan_de_Corte (Excel / PDF / CSV / JSON)."""

from __future__ import annotations

import csv
import json
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Font

from despiece.optimization.types import CutPlan


def _scale(plan: CutPlan) -> float:
    return 100.0 if plan.export_unit == "cm" else 1.0


def _unit(plan: CutPlan) -> str:
    return "cm" if plan.export_unit == "cm" else "m"


def export_plan_json(plan: CutPlan, path: str | Path) -> Path:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(plan.model_dump_json(indent=2), encoding="utf-8")
    return target


def export_plan_csv(plan: CutPlan, path: str | Path) -> Path:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.writer(fh)
        writer.writerow(
            [
                "diameter",
                f"stock_{_unit(plan)}",
                "bar_count",
                "cuts",
                f"kerf_{_unit(plan)}",
                f"remnant_{_unit(plan)}",
                f"scrap_{_unit(plan)}",
            ]
        )
        scale = _scale(plan)
        for diam in plan.per_diameter:
            for pattern in diam.patterns:
                cuts = "; ".join(
                    f"{c.mark}×{c.count}@{c.length_m * scale}{_unit(plan)}"
                    for c in pattern.cuts
                )
                writer.writerow(
                    [
                        diam.diameter_code,
                        pattern.stock_length_m * scale,
                        pattern.bar_count,
                        cuts,
                        pattern.kerf_total_m * scale,
                        pattern.remnant_m * scale,
                        pattern.scrap_m * scale,
                    ]
                )
    return target


def export_plan_excel(plan: CutPlan, path: str | Path) -> Path:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    wb = Workbook()

    summary = wb.active
    summary.title = "Resumen"
    summary["A1"] = "Plan_de_Corte"
    summary["A1"].font = Font(bold=True, size=14)
    summary["A2"] = f"Proyecto: {plan.project_name}"
    unit = _unit(plan)
    scale = _scale(plan)
    summary["A3"] = f"Motor: {plan.engine_version} · unidades: {unit}"
    summary["A4"] = f"schedule_hash: {plan.schedule_hash[:16]}…"
    summary["A5"] = (
        f"Útil {plan.waste.useful_kg} kg · stock {plan.waste.stock_kg} kg · "
        f"scrap {plan.waste.scrap_kg} kg · uso {plan.waste.utilization_pct}%"
    )
    headers = [
        "Diámetro",
        "Varillas",
        f"Stock {unit}",
        f"Demanda {unit}",
        f"Kerf {unit}",
        f"Scrap {unit}",
        "Scrap kg",
        f"Remanente {unit}",
        "% uso",
    ]
    for col, title in enumerate(headers, start=1):
        cell = summary.cell(7, col, title)
        cell.font = Font(bold=True)
    for row, item in enumerate(plan.waste.by_diameter, start=8):
        values = [
            item["diameter"],
            item["bars_used"],
            item["stock_m"] * scale,
            item["demand_m"] * scale,
            item["kerf_m"] * scale,
            item["scrap_m"] * scale,
            item["scrap_kg"],
            item["remnant_reusable_m"] * scale,
            item["utilization_pct"],
        ]
        for col, value in enumerate(values, start=1):
            summary.cell(row, col, value)

    patterns = wb.create_sheet("Patrones")
    patterns.append(
        [
            "Diámetro",
            f"Stock {unit}",
            "N varillas",
            "Cortes",
            f"Kerf {unit}",
            f"Remanente {unit}",
            f"Scrap {unit}",
        ]
    )
    for diam in plan.per_diameter:
        for pattern in diam.patterns:
            cuts = " | ".join(
                f"{c.mark} x{c.count} @ {round(c.length_m * scale, 3)} {unit}"
                for c in pattern.cuts
            )
            patterns.append(
                [
                    diam.diameter_code,
                    pattern.stock_length_m * scale,
                    pattern.bar_count,
                    cuts,
                    pattern.kerf_total_m * scale,
                    pattern.remnant_m * scale,
                    pattern.scrap_m * scale,
                ]
            )

    demand = wb.create_sheet("Demanda")
    demand.append(["Diámetro", "Marca", f"Longitud {unit}", "Cantidad", "Cubierta"])
    for diam in plan.per_diameter:
        covered: dict[tuple[str, float], int] = {}
        for pattern in diam.patterns:
            for cut in pattern.cuts:
                key = (cut.mark, round(cut.length_m, 6))
                covered[key] = covered.get(key, 0) + cut.count * pattern.bar_count
        for (mark, length), qty in sorted(covered.items()):
            demand.append([diam.diameter_code, mark, round(length * scale, 3), qty, qty])

    remnants = wb.create_sheet("Remanentes")
    remnants.append(
        ["Diámetro", f"Stock {unit}", "N varillas", f"Remanente {unit}", "Reusable"]
    )
    for diam in plan.per_diameter:
        for pattern in diam.patterns:
            if pattern.remnant_m <= 0:
                continue
            remnants.append(
                [
                    diam.diameter_code,
                    pattern.stock_length_m * scale,
                    pattern.bar_count,
                    pattern.remnant_m * scale,
                    "sí",
                ]
            )

    wb.save(target)
    return target


def _pdf_text(value: object) -> str:
    """Helvetica solo cubre Latin-1. Un carácter fuera de ese juego no tumba el PDF."""
    return str(value).encode("latin-1", errors="replace").decode("latin-1")


def export_plan_pdf(plan: CutPlan, path: str | Path) -> Path:
    from fpdf import FPDF

    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    unit = _unit(plan)
    scale = _scale(plan)
    pdf = FPDF()
    pdf.set_auto_page_break(auto=True, margin=12)
    pdf.add_page()
    pdf.set_font("Helvetica", "B", 14)
    pdf.cell(0, 8, "Plan_de_Corte", new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("Helvetica", size=9)
    pdf.multi_cell(
        0,
        5,
        _pdf_text(
            f"Proyecto: {plan.project_name}\n"
            f"Unidades: {unit}  |  motor {plan.engine_version}\n"
            f"Uso {plan.waste.utilization_pct}%  |  "
            f"scrap {plan.waste.scrap_kg} kg  |  "
            f"util {plan.waste.useful_kg} kg\n"
            "Heuristica FFD o DP exacto segun tamano. No altera la cartilla."
        ),
        new_x="LMARGIN",
        new_y="NEXT",
    )
    pdf.ln(2)
    pdf.set_font("Helvetica", "B", 9)
    pdf.cell(0, 6, "Resumen por diametro", new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("Helvetica", size=8)
    for item in plan.waste.by_diameter:
        pdf.cell(
            0,
            5,
            _pdf_text(
                f"{item['diameter']}: {item['bars_used']} varillas, "
                f"stock {round(item['stock_m'] * scale, 2)} {unit}, "
                f"uso {item['utilization_pct']}% ({item['solver']})"
            ),
            new_x="LMARGIN",
            new_y="NEXT",
        )
    pdf.ln(2)
    pdf.set_font("Helvetica", "B", 9)
    pdf.cell(0, 6, "Patrones", new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("Helvetica", size=8)
    for diam in plan.per_diameter:
        for pattern in diam.patterns:
            cuts = ", ".join(
                f"{c.mark} x{c.count}@{round(c.length_m * scale, 2)}{unit}"
                for c in pattern.cuts
            )
            pdf.multi_cell(
                0,
                4,
                _pdf_text(
                    f"{diam.diameter_code} x{pattern.bar_count} "
                    f"stock {round(pattern.stock_length_m * scale, 2)}{unit}: {cuts}"
                ),
                new_x="LMARGIN",
                new_y="NEXT",
            )
    pdf.output(str(target))
    return target


def export_plan_bundle(plan: CutPlan, out_dir: str | Path, stem: str = "Plan_de_Corte") -> dict[str, Path]:  # noqa: E501  # el enunciado no cabe en 100 sin cortar una palabra
    folder = Path(out_dir)
    folder.mkdir(parents=True, exist_ok=True)
    return {
        "excel": export_plan_excel(plan, folder / f"{stem}.xlsx"),
        "pdf": export_plan_pdf(plan, folder / f"{stem}.pdf"),
        "json": export_plan_json(plan, folder / f"{stem}.json"),
        "csv": export_plan_csv(plan, folder / f"{stem}.csv"),
    }


def load_schedule_json(path: str | Path):
    from despiece.models.schedule import Schedule

    data = json.loads(Path(path).read_text(encoding="utf-8"))
    return Schedule.model_validate(data)
