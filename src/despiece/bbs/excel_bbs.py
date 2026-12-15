"""Importador de cartillas BBS desde Excel (.xlsx / .xls) y CSV."""

from __future__ import annotations

import re
from pathlib import Path

from despiece.bbs.rows import BbsRow
from despiece.models.diameters import resolve_diameter

_UNIT_SUFFIX = re.compile(r"\s+(mm|cm|m|kg)$")


def load_bbs_excel(path: str | Path, *, sheet: str | None = None) -> list[BbsRow]:
    """
    Carga filas BBS desde Excel.

    Soporta:
    1. Cartilla DESPIECE exportada (encabezados Marca/Diámetro/…).
    2. Formulario UK típico (xlrd): Member…Weight con A–E.
    """
    file_path = Path(path)
    suffix = file_path.suffix.lower()
    try:
        if suffix == ".xlsx":
            return _load_xlsx(file_path, sheet=sheet)
        if suffix == ".csv":
            return load_bbs_csv(file_path)
        if suffix == ".xls":
            return _load_xls_uk_form(file_path)
    except ValueError:
        raise
    except Exception as exc:  # noqa: BLE001
        raise ValueError(f"No se pudo leer el Excel: {exc}") from exc
    raise ValueError(f"Excel no soportado: {suffix}")


def load_bbs_json(path: str | Path) -> list[BbsRow]:
    """Lee una lista de marcas (cartilla_maestra.json), no un Schedule exportado."""
    import json

    file_path = Path(path)
    try:
        payload = json.loads(file_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValueError(f"JSON de cartilla ilegible: {exc}") from exc
    if isinstance(payload, dict):
        raise ValueError("El JSON debe ser una lista de marcas, no una cartilla Schedule.")
    if not isinstance(payload, list) or not payload:
        raise ValueError("El JSON no contiene filas de cartilla.")
    rows: list[BbsRow] = []
    for item in payload:
        if not isinstance(item, dict) or not item.get("mark"):
            raise ValueError("Cada fila JSON necesita marca, figura, corte y cantidad.")
        dims = item.get("dims_mm") or {}
        diameter = item.get("diameter_mm")
        size = f"{int(diameter)}mm" if isinstance(diameter, (int, float)) else str(item.get("size") or "")  # noqa: E501  # el enunciado no cabe en 100 sin cortar una palabra
        rows.append(
            BbsRow(
                mark=str(item["mark"]),
                element=str(item.get("element_type") or item.get("element") or ""),
                size=size,
                total=int(item.get("quantity") or item.get("total") or 0),
                cut_mm=float(item.get("cut_length_mm") or 0),
                shape=str(item.get("figure") or item.get("shape") or ""),
                A=_num(dims.get("A")),
                B=_num(dims.get("B")),
                C=_num(dims.get("C")),
                D=_num(dims.get("D")),
                E=_num(dims.get("E")),
                F=_num(dims.get("F")),
                G=_num(dims.get("G")),
                H=_num(dims.get("H")),
                J=_num(dims.get("J")),
                K=_num(dims.get("K")),
                source="json",
                raw={"source_file": str(file_path)},
            )
        )
    return rows


def load_bbs_csv(path: str | Path) -> list[BbsRow]:
    """Lee una cartilla CSV con el mismo contrato de columnas que el Excel."""
    import csv

    file_path = Path(path)
    with file_path.open(encoding="utf-8-sig", newline="") as handle:
        rows = [tuple(row) for row in csv.reader(handle)]
    header_idx, mapping, units = _find_header(rows)
    if mapping is None:
        raise ValueError(
            "No se encontró encabezado de cartilla (Marca/Diámetro/Figura/…)."
        )
    return _rows_from_table(rows, header_idx, mapping, units, file_path)


def _load_xlsx(path: Path, *, sheet: str | None = None) -> list[BbsRow]:
    from openpyxl import load_workbook

    wb = load_workbook(path, data_only=True, read_only=True)
    try:
        if sheet is not None and sheet not in wb.sheetnames:
            names = ", ".join(wb.sheetnames)
            raise ValueError(f"La hoja {sheet!r} no está en el libro. Hojas: {names}.")
        names = [sheet] if sheet is not None else list(wb.sheetnames)
        found: list[tuple] = []
        for name in names:
            rows = list(wb[name].iter_rows(values_only=True))
            header_idx, mapping, units = _find_header(rows)
            if mapping is not None:
                found.append((name, rows, header_idx, mapping, units))
        if not found:
            raise ValueError(
                "No se encontró encabezado de cartilla (Marca/Diámetro/Figura/…)."
            )
        if len(found) > 1:
            cartilla = [item for item in found if str(item[0]).strip().lower() == "cartilla"]
            if len(cartilla) == 1:
                found = cartilla
            else:
                hojas = ", ".join(str(item[0]) for item in found)
                raise ValueError(
                    "Hay varias hojas con encabezado de cartilla "
                    f"({hojas}). Indique la hoja."
                )
        _name, rows, header_idx, mapping, units = found[0]
        return _rows_from_table(rows, header_idx, mapping, units, path)
    finally:
        wb.close()


def _rows_from_table(rows_raw, header_idx, mapping, units, path: Path) -> list[BbsRow]:
    out: list[BbsRow] = []
    for raw in rows_raw[header_idx + 1 :]:
        if not raw or all(c is None or str(c).strip() == "" for c in raw):
            continue
        mark = _cell(raw, mapping.get("mark"))
        if not mark or mark.lower() in {"marca", "mark", "bar mark"}:
            continue
        cut = _num(_cell(raw, mapping.get("cut")))
        cut_mm = _to_mm(cut, units.get("cut")) or 0.0

        def leg(key: str, raw: tuple = raw) -> float | None:
            return _to_mm(_num(_cell(raw, mapping.get(key))), units.get(key))

        qty = int(_num(_cell(raw, mapping.get("qty"))) or 0)
        members = _int(_cell(raw, mapping.get("members")))
        qty_each = _int(_cell(raw, mapping.get("qty_each")))
        decl = _num(_cell(raw, mapping.get("declared")))
        out.append(
            BbsRow(
                mark=mark,
                element=_cell(raw, mapping.get("element")) or "",
                size=_diameter_code(_cell(raw, mapping.get("diameter")), units.get("diameter")),
                members=members,
                qty_each=qty_each,
                total=qty,
                cut_mm=float(cut_mm or 0),
                shape=_cell(raw, mapping.get("figure")) or "",
                A=leg("A"),
                B=leg("B"),
                C=leg("C"),
                D=leg("D"),
                E=leg("E"),
                F=leg("F"),
                G=leg("G"),
                H=leg("H"),
                J=leg("J"),
                K=leg("K"),
                weight_cut_kg=decl,
                source="excel",
                raw={"file": str(path)},
            )
        )
    return out


def _load_xls_uk_form(path: Path) -> list[BbsRow]:
    """
    Formulario UK (fila 10 encabezados, datos desde 12):

    Member | Bar mark | Type & Size | No. of mbrs | No. in each | Total No. |
    Length | Shape code | A* | B* | C* | D* | E/R* | Weight | Revision
    """
    import xlrd

    book = xlrd.open_workbook(str(path))
    sheet = book.sheet_by_index(0)
    out: list[BbsRow] = []
    for r in range(12, sheet.nrows):
        member = str(sheet.cell_value(r, 0)).strip()
        mark = str(sheet.cell_value(r, 1)).strip()
        if not member and not mark:
            continue
        if not mark or mark.lower() == "bar mark":
            continue
        mark_n = mark.zfill(2) if mark.isdigit() else mark

        def col_num(c: int, r: int = r) -> float | None:
            val = sheet.cell_value(r, c)
            if val is None or val == "":
                return None
            try:
                return float(val)
            except (TypeError, ValueError):
                text = str(val).strip().replace(",", "")
                if not text:
                    return None
                try:
                    return float(text)
                except ValueError:
                    return None

        members = col_num(3)
        qty_each = col_num(4)
        total = col_num(5)
        cut_mm = col_num(6) or 0.0
        shape = str(sheet.cell_value(r, 7)).strip()
        weight = col_num(13)

        out.append(
            BbsRow(
                mark=mark_n,
                element=member,
                size=str(sheet.cell_value(r, 2)).strip(),
                members=int(members) if members is not None else None,
                qty_each=int(qty_each) if qty_each is not None else None,
                total=int(total or 0),
                cut_mm=float(cut_mm),
                shape=shape,
                A=col_num(8),
                B=col_num(9),
                C=col_num(10),
                D=col_num(11),
                E=col_num(12),
                weight_cut_kg=weight,
                source="excel",
                raw={
                    "file": str(path),
                    "profile": "uk_bbs_form",
                    "revision": str(sheet.cell_value(r, 14)).strip()
                    if sheet.ncols > 14
                    else "",
                },
            )
        )
    return out


def _find_header(rows_raw: list) -> tuple[int, dict[str, int] | None, dict[str, str | None]]:
    aliases = {
        "mark": {"marca", "mark", "bar mark", "posicion", "posición"},
        "diameter": {"diámetro", "diametro", "diameter", "ø", "size", "type & size"},
        "figure": {"figura", "figure", "shape", "bend", "shape code"},
        "cut": {
            "long. corte (m)",
            "longitud",
            "longitud corte",
            "cut",
            "corte",
            "long. corte",
            "length",
        },
        "qty": {"cantidad", "qty", "quantity", "total", "total no."},
        "members": {"members", "no. of mbrs", "no. of members", "miembros"},
        "qty_each": {"qty_each", "no. in each", "cantidad por miembro"},
        "element": {"elementos", "elemento", "element", "member", "tipo elemento"},
        "declared": {
            "peso decl. (kg)",
            "peso declarado",
            "declared",
            "weight_-_cut",
            "weight",
            "peso (kg)",
            "peso calc (kg)",
            "peso",
            "peso calculado",
        },
        "A": {"a (m)", "a", "a*"},
        "B": {"b (m)", "b", "b*"},
        "C": {"c (m)", "c", "c*"},
        "D": {"d (m)", "d", "d*"},
        "E": {"e (m)", "e", "e*", "e/r", "e/r*"},
        "F": {"f (m)", "f"},
        "G": {"g (m)", "g"},
        "H": {"h (m)", "h"},
        "J": {"j (m)", "j"},
        "K": {"k (m)", "k"},
    }
    for idx, row in enumerate(rows_raw[:40]):
        if not row:
            continue
        labels = [_norm_label(c) for c in row]
        mapping: dict[str, int] = {}
        units: dict[str, str | None] = {}
        for field, names in aliases.items():
            for col, (lab, unit) in enumerate(labels):
                if lab in names and field not in mapping:
                    mapping[field] = col
                    units[field] = unit
                    break
        if "mark" in mapping and ("cut" in mapping or "qty" in mapping):
            return idx, mapping, units
    return 0, None, {}


def _norm_label(cell: object) -> tuple[str, str | None]:
    if cell is None:
        return "", None
    label = str(cell).strip().lower().rstrip(" *").replace("_", " ")
    label = re.sub(r"\s+", " ", label)
    match = _UNIT_SUFFIX.search(label)
    if not match:
        return label, None
    return label[: match.start()].strip(), match.group(1)


def _to_mm(value: float | None, unit: str | None) -> float | None:
    if value is None:
        return None
    if unit == "mm":
        return float(value)
    if unit == "cm":
        return float(value) * 10.0
    if unit == "m":
        return float(value) * 1000.0
    return float(value) * 1000.0 if value < 50 else float(value)


def _diameter_code(raw: str, unit: str | None) -> str:
    text = raw.strip()
    if unit == "mm" and re.fullmatch(r"\d+(?:\.0+)?", text):
        code = f"{int(float(text))}mm"
        try:
            resolve_diameter(code)
        except ValueError:
            return text
        return code
    return text


def _cell(row: tuple, idx: int | None) -> str:
    if idx is None or idx >= len(row) or row[idx] is None:
        return ""
    return str(row[idx]).strip()


def _num(value: str | float | None) -> float | None:
    if value is None or value == "":
        return None
    if isinstance(value, (int, float)):
        return float(value)
    text = str(value).strip().replace(",", "")
    try:
        return float(text)
    except ValueError:
        return None


def _int(value: str | float | None) -> int | None:
    n = _num(value)
    if n is None:
        return None
    return int(n)
