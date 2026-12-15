"""Extrae filas BBS embebidas como atributos de bloques en uk_sample.dwg."""

from __future__ import annotations

import json
from collections import defaultdict
from pathlib import Path

import xlrd
from ezdxf import options
from ezdxf.addons import odafc

from despiece.geometry.figures_factory import make_figure
from despiece.models.bar import BarInstance
from despiece.schedule.builder import build_schedule
from despiece.export.excel import export_schedule_excel
from despiece.export.supplier import export_supplier_bundle

EXE = Path.home() / "AppData/Local/ODA/ODAFileConverter/ODAFileConverter.exe"
options.set("odafc-addon", "win_exec_path", str(EXE))

ROOT = Path(__file__).parent
OUT = ROOT / "out"
OUT.mkdir(parents=True, exist_ok=True)


def _num(value: str) -> float | None:
    v = (value or "").strip().replace(",", "")
    if not v:
        return None
    try:
        return float(v)
    except ValueError:
        return None


def extract_bbs_rows(dwg: Path) -> list[dict]:
    doc = odafc.readfile(str(dwg))
    rows: list[dict] = []
    for insert in doc.modelspace().query("INSERT"):
        name = str(insert.dxf.name)
        if "BBS_ROW" not in name.upper():
            continue
        attrs = {a.dxf.tag: str(a.dxf.text).strip() for a in insert.attribs}
        if not attrs.get("Bar_Mark") and not attrs.get("Bar Mark"):
            continue
        row = {
            "block": name,
            "element": attrs.get("Element_mark") or attrs.get("Element Mark") or "",
            "mark": attrs.get("Bar_Mark") or attrs.get("Bar Mark") or "",
            "size": attrs.get("Bar_Type_and_Size") or attrs.get("Type & Size") or "",
            "members": _num(attrs.get("No._of_Members") or attrs.get("No. of mbrs") or ""),
            "qty_each": _num(attrs.get("Quantity") or attrs.get("No. in each") or ""),
            "total": _num(
                attrs.get("Total_No._of_bars") or attrs.get("Total No.") or attrs.get("Total_No") or ""
            ),
            "cut_mm": _num(
                attrs.get("Total_Length_-_CUT")
                or attrs.get("Length")
                or attrs.get("Total_Length")
                or ""
            ),
            "shape": attrs.get("Bend_Type") or attrs.get("Shape code") or "",
            "A": _num(attrs.get("A") or ""),
            "B": _num(attrs.get("B") or ""),
            "C": _num(attrs.get("C") or ""),
            "D": _num(attrs.get("D") or ""),
            "E": _num(attrs.get("E") or attrs.get("E:R") or ""),
            "F": _num(attrs.get("F") or ""),
            "raw_attrs": attrs,
        }
        rows.append(row)
    return rows


def diameter_from_uk(size: str) -> str:
    # H16 / T16 / B16 → 16mm
    s = size.upper().replace(" ", "")
    digits = "".join(ch for ch in s if ch.isdigit())
    if digits:
        return f"{digits}mm"
    return size


def rows_to_bars(rows: list[dict]) -> list[BarInstance]:
    bars: list[BarInstance] = []
    for row in rows:
        total = int(row["total"] or 0)
        if total <= 0:
            continue
        cut_m = (row["cut_mm"] or 0) / 1000.0
        if cut_m <= 0:
            continue
        # Figura: usar tramos A..F en metros si existen; si no, recta con cut length.
        legs = {}
        for key in ("A", "B", "C", "D", "E", "F"):
            if row.get(key):
                legs[key] = row[key] / 1000.0
        shape = str(row.get("shape") or "01")
        # Mapear códigos UK a nuestros cuando sea posible; si no, CUSTOM con legs
        fig_code = "01" if shape in {"00", "0", "01", "1"} else "99"
        if len(legs) >= 2 and shape not in {"00", "0", "01", "1"}:
            fig_code = "99"
        if not legs:
            legs = {"A": cut_m}
            fig_code = "01"
        figure = make_figure(
            fig_code,
            A=legs.get("A"),
            B=legs.get("B"),
            C=legs.get("C"),
            D=legs.get("D"),
            E=legs.get("E"),
            F=legs.get("F"),
            description=f"UK shape {shape}",
        )
        bars.append(
            BarInstance(
                diameter_code=diameter_from_uk(row["size"]),
                figure=figure,
                quantity=total,
                element_id=row["element"] or "UK",
                element_type="bbs",
                source_ref=f"mark:{row['mark']}|shape:{shape}",
                notes=f"UK mark {row['mark']} shape {shape}",
                cut_length_m=cut_m,
            )
        )
    return bars


def load_xls_rows(path: Path) -> list[dict]:
    book = xlrd.open_workbook(path)
    sheet = book.sheet_by_index(0)
    rows = []
    for r in range(12, sheet.nrows):
        member = str(sheet.cell_value(r, 0)).strip()
        mark = str(sheet.cell_value(r, 1)).strip()
        if not member and not mark:
            continue
        if not mark or mark.lower() == "bar mark":
            continue
        rows.append(
            {
                "element": member,
                "mark": mark.zfill(2) if mark.isdigit() else mark,
                "size": str(sheet.cell_value(r, 2)).strip(),
                "total": float(sheet.cell_value(r, 5) or 0),
                "cut_mm": float(sheet.cell_value(r, 6) or 0),
                "shape": str(sheet.cell_value(r, 7)).strip(),
            }
        )
    return rows


def main() -> None:
    dwg_rows = extract_bbs_rows(ROOT / "uk_sample.dwg")
    (OUT / "uk_bbs_from_dwg.json").write_text(
        json.dumps(dwg_rows, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    print(f"DWG BBS rows: {len(dwg_rows)}")

    # Agrupar por marca+elemento+size+cut+shape
    key_counts: dict[tuple, int] = defaultdict(int)
    for row in dwg_rows:
        key = (
            row["element"],
            row["mark"],
            row["size"],
            row["total"],
            row["cut_mm"],
            row["shape"],
        )
        key_counts[key] += 1
    print(f"Unique DWG row signatures: {len(key_counts)}")

    xls_rows = load_xls_rows(ROOT / "uk_bbs_form.xls")
    print(f"XLS BBS rows: {len(xls_rows)}")
    print("XLS sample:", xls_rows[:3])

    # Comparación superficial: el XLS es muro RW1; el DWG parece Foundation 1
    dwg_elements = sorted({r["element"] for r in dwg_rows if r["element"]})
    xls_elements = sorted({r["element"] for r in xls_rows if r["element"]})
    print("DWG elements:", dwg_elements[:20])
    print("XLS elements:", xls_elements[:20])

    bars = rows_to_bars(dwg_rows)
    schedule = build_schedule(
        bars,
        project_name="UK Sample Drawing BBS",
        project_code="UK-REAL-001",
        prepared_by="despiece-bbs-extractor",
        supplier="demo",
    )
    schedule.status = "draft"
    schedule.notes = (
        "Extraído de atributos BBS_ROW del DWG UK Sample. "
        "No es interpretación geométrica del refuerzo dibujado."
    )
    export_schedule_excel(schedule, OUT / "uk_bbs_cartilla.xlsx")
    export_supplier_bundle(schedule, OUT, stem="uk_bbs")
    print(
        f"Cartilla: marcas={len(schedule.marks)} barras={schedule.total_bars} "
        f"peso={schedule.total_weight_kg} kg"
    )
    print("Salida:", OUT)


if __name__ == "__main__":
    main()
