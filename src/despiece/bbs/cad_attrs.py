"""Extracción de filas BBS desde INSERT/ATTRIB de DWG/DXF."""

from __future__ import annotations

from pathlib import Path

from despiece.bbs.rows import BbsRow
from despiece.cad.importer import _load_document


def extract_bbs_from_cad(path: str | Path) -> list[BbsRow]:
    """
    Lee bloques BBS_ROW (u otros INSERT con Bar_Mark) y produce filas BBS.

    Si Element_mark viene vacío, hereda el último elemento no vacío del grupo
    (orden de inserción en modelspace).
    """
    doc = _load_document(Path(path))
    rows: list[BbsRow] = []
    current_element = ""

    for insert in doc.modelspace().query("INSERT"):
        name = str(insert.dxf.name)
        try:
            attrs = {a.dxf.tag: str(a.dxf.text).strip() for a in insert.attribs}
        except Exception:
            continue
        if not attrs:
            continue

        mark = _attr(attrs, "Bar_Mark", "Bar Mark", "Mark")
        if not mark and "BBS_ROW" not in name.upper():
            continue
        if not mark:
            continue

        element = _attr(attrs, "Element_mark", "Element Mark", "Member")
        if element:
            current_element = element
        resolved_element = element or current_element

        location = None
        try:
            pt = insert.dxf.insert
            location = (float(pt[0]), float(pt[1]))
        except Exception:
            pass

        handle = ""
        try:
            handle = str(insert.dxf.handle)
        except Exception:
            pass

        rows.append(
            BbsRow(
                mark=mark,
                element=resolved_element,
                size=_attr(attrs, "Bar_Type_and_Size", "Type & Size", "Size"),
                members=_int(_attr(attrs, "No._of_Members", "No. of mbrs", "Members")),
                qty_each=_int(_attr(attrs, "Quantity", "No. in each", "Qty")),
                total=int(
                    _num(
                        _attr(
                            attrs,
                            "Total_No._of_bars",
                            "Total No.",
                            "Total_No",
                            "Total",
                        )
                    )
                    or 0
                ),
                cut_mm=float(
                    _num(
                        _attr(
                            attrs,
                            "Total_Length_-_CUT",
                            "Length",
                            "Total_Length",
                            "Cut_Length",
                        )
                    )
                    or 0
                ),
                shape=_attr(attrs, "Bend_Type", "Shape code", "Shape"),
                A=_num(_attr(attrs, "A")),
                B=_num(_attr(attrs, "B")),
                C=_num(_attr(attrs, "C")),
                D=_num(_attr(attrs, "D")),
                E=_num(_attr(attrs, "E", "E:R")),
                F=_num(_attr(attrs, "F")),
                G=_num(_attr(attrs, "G")),
                H=_num(_attr(attrs, "H")),
                J=_num(_attr(attrs, "J")),
                K=_num(_attr(attrs, "K")),
                weight_cut_kg=_num(
                    _attr(attrs, "Weight_-_CUT", "Weight_CUT", "Weight")
                ),
                block=name,
                cad_handle=handle,
                location_xy=location,
                source="cad",
                raw={"attribs": attrs},
            )
        )
    return rows


def extract_bbs_from_snapshot_attribs(
    entities: list,
) -> list[BbsRow]:
    """Extrae filas BBS desde DrawingEntity ya parseados (block_ref + attribs)."""
    rows: list[BbsRow] = []
    current_element = ""
    for entity in entities:
        if getattr(entity, "kind", None) != "block_ref":
            continue
        attrs_map = getattr(entity, "attributes", {}) or {}
        name = str(attrs_map.get("name", ""))
        attribs = attrs_map.get("attribs") or {}
        if not isinstance(attribs, dict):
            continue
        mark = _attr(attribs, "Bar_Mark", "Bar Mark", "Mark")
        if not mark:
            continue
        element = _attr(attribs, "Element_mark", "Element Mark", "Member")
        if element:
            current_element = element
        location = None
        points = getattr(entity, "points", None) or []
        if points:
            location = (float(points[0][0]), float(points[0][1]))
        rows.append(
            BbsRow(
                mark=mark,
                element=element or current_element,
                size=_attr(attribs, "Bar_Type_and_Size", "Type & Size", "Size"),
                members=_int(_attr(attribs, "No._of_Members", "No. of mbrs")),
                qty_each=_int(_attr(attribs, "Quantity", "No. in each")),
                total=int(
                    _num(_attr(attribs, "Total_No._of_bars", "Total No.", "Total_No"))
                    or 0
                ),
                cut_mm=float(
                    _num(_attr(attribs, "Total_Length_-_CUT", "Length", "Total_Length"))
                    or 0
                ),
                shape=_attr(attribs, "Bend_Type", "Shape code"),
                A=_num(_attr(attribs, "A")),
                B=_num(_attr(attribs, "B")),
                C=_num(_attr(attribs, "C")),
                D=_num(_attr(attribs, "D")),
                E=_num(_attr(attribs, "E", "E:R")),
                F=_num(_attr(attribs, "F")),
                G=_num(_attr(attribs, "G")),
                H=_num(_attr(attribs, "H")),
                J=_num(_attr(attribs, "J")),
                K=_num(_attr(attribs, "K")),
                weight_cut_kg=_num(_attr(attribs, "Weight_-_CUT", "Weight_CUT", "Weight")),
                block=name,
                cad_handle=str(attrs_map.get("handle", "")),
                location_xy=location,
                source="cad",
                raw={"attribs": attribs},
            )
        )
    return rows


def _attr(attrs: dict, *keys: str) -> str:
    for key in keys:
        if key in attrs and str(attrs[key]).strip():
            return str(attrs[key]).strip()
    return ""


def _num(value: str | float | None) -> float | None:
    if value is None or value == "":
        return None
    if isinstance(value, (int, float)):
        return float(value)
    text = str(value).strip().replace(",", "")
    if not text:
        return None
    try:
        return float(text)
    except ValueError:
        return None


def _int(value: str | float | None) -> int | None:
    n = _num(value)
    if n is None:
        return None
    return int(n)
