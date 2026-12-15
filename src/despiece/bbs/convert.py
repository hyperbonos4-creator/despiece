"""Conversión de filas BBS a BarInstance / Schedule."""

from __future__ import annotations

from collections import defaultdict
from pathlib import Path

from despiece.bbs.rows import BbsRow
from despiece.geometry.figures_factory import make_figure
from despiece.models.bar import BarInstance
from despiece.models.schedule import Schedule
from despiece.schedule.builder import build_schedule


def diameter_from_uk(size: str) -> str:
    s = (size or "").upper().replace(" ", "")
    digits = "".join(ch for ch in s if ch.isdigit())
    if digits:
        return f"{digits}mm"
    return size


# Solo códigos explícitos de recta. Vacío ≠ recta.
_STRAIGHT_SHAPES = {"0", "00", "1", "01"}


class BbsGeometryError(ValueError):
    """Figura incompleta: no se inventa ni se acepta geometría parcial."""


def bars_from_rows(rows: list[BbsRow]) -> list[BarInstance]:
    """
    Convierte filas BBS a barras.

    Reglas (en el importador, no solo en verify):
    - Código de figura vacío → error (no asumir 00/recta).
    - Figura no recta sin tramos → error (no inventar 01).
    - Figura conocida con menos tramos que el mínimo → error (parcial incompleta).
    """
    from despiece.validation.geometry import SHAPE_MIN_LEGS

    bars: list[BarInstance] = []
    incomplete: list[str] = []
    for row in rows:
        total = int(row.total or 0)
        if total <= 0:
            continue
        cut_m = (row.cut_mm or 0) / 1000.0
        if cut_m <= 0:
            continue

        leg_kwargs: dict[str, float] = {}
        for key in ("A", "B", "C", "D", "E", "F", "G", "H", "J", "K"):
            value = getattr(row, key)
            if value:
                leg_kwargs[key] = float(value) / 1000.0

        shape_key = str(row.shape or "").strip()
        if not shape_key:
            incomplete.append(
                f"{row.mark}(shape=vacío: se exige código explícito, no se asume 00)"
            )
            continue

        is_straight = shape_key in _STRAIGHT_SHAPES
        min_legs = SHAPE_MIN_LEGS.get(shape_key)

        # Figura 51 con solo A y B y longitud de corte declarada: se importa
        # para revisión. No se inventan C ni D. El resto de figuras sigue estricto.
        if (
            shape_key == "51"
            and cut_m > 0
            and set(leg_kwargs) == {"A", "B"}
            and min_legs is not None
            and len(leg_kwargs) < min_legs
        ):
            from despiece.validation.geometry_review import REVIEW_TOKEN

            figure = make_figure(
                shape_key,
                description="BBS shape 51 incompleta",
                **leg_kwargs,
            )
            bars.append(
                BarInstance(
                    diameter_code=diameter_from_uk(row.size),
                    figure=figure,
                    quantity=total,
                    element_id=row.element or "UNKNOWN",
                    element_type="bbs",
                    source_ref=f"mark:{row.mark}|shape:{shape_key}|src:{row.source}",
                    notes=(
                        f"{REVIEW_TOKEN}: figura 51 con tramos A y B; "
                        "longitud de corte tomada de la cartilla; no se inventan C ni D"
                    ),
                    cut_length_m=cut_m,
                    original_mark=row.mark,
                    original_shape=shape_key,
                    weight_cut_kg=row.weight_cut_kg,
                    cad_handle=row.cad_handle,
                    location_xy=row.location_xy,
                )
            )
            continue

        if not leg_kwargs:
            if is_straight:
                leg_kwargs = {"A": cut_m}
                fig_code = "00" if shape_key in {"0", "00"} else "01"
            else:
                incomplete.append(
                    f"{row.mark}(shape={shape_key}, legs=0/{min_legs or '?'})"
                )
                continue
        else:
            fig_code = shape_key if shape_key not in {"0"} else "00"
            if min_legs is not None and len(leg_kwargs) < min_legs:
                incomplete.append(
                    f"{row.mark}(shape={shape_key}, legs={len(leg_kwargs)}/{min_legs})"
                )
                continue

        figure = make_figure(
            fig_code,
            description=f"BBS shape {shape_key}",
            **leg_kwargs,
        )
        bars.append(
            BarInstance(
                diameter_code=diameter_from_uk(row.size),
                figure=figure,
                quantity=total,
                element_id=row.element or "UNKNOWN",
                element_type="bbs",
                source_ref=f"mark:{row.mark}|shape:{shape_key}|src:{row.source}",
                notes=f"BBS mark {row.mark} shape {shape_key}",
                cut_length_m=cut_m,
                original_mark=row.mark,
                original_shape=shape_key,
                weight_cut_kg=row.weight_cut_kg,
                cad_handle=row.cad_handle,
                location_xy=row.location_xy,
            )
        )

    if incomplete:
        raise BbsGeometryError(
            "Geometría incompleta (no se inventa ni se acepta parcial): "
            + ", ".join(incomplete[:30])
            + (f" … (+{len(incomplete) - 30})" if len(incomplete) > 30 else "")
        )
    return bars


def schedule_from_rows(
    rows: list[BbsRow],
    *,
    project_name: str,
    project_code: str = "",
    prepared_by: str = "despiece-bbs",
    supplier: str = "",
    source_file: str | Path | None = None,
) -> Schedule:
    bars = bars_from_rows(rows)
    schedule = build_schedule(
        bars,
        project_name=project_name,
        project_code=project_code,
        prepared_by=prepared_by,
        supplier=supplier,
        mark_prefix="",
    )

    file_weight = None
    for row in rows:
        if "file_weight_kg" in row.raw:
            file_weight = float(row.raw["file_weight_kg"])
            break
    schedule.source_file_weight_kg = file_weight
    from despiece.validation.origin import ORIGIN_BBS, attach_provenance

    source_sha = ""
    source_name = ""
    if source_file:
        from despiece.validation.artifacts import sha256_file

        source_path = Path(source_file)
        source_sha = sha256_file(source_path)
        source_name = source_path.name
    attach_provenance(
        schedule,
        origin_type=ORIGIN_BBS,
        project_id=project_code or project_name,
        cad_refs=sorted({row.source for row in rows if row.source}),
        reconciliation_required=False,
        source_file_sha256=source_sha,
        source_file_name=source_name,
    )

    recon = schedule.weight_reconciliation()
    notes = [
        "Importación BBS (cartilla estructurada), no interpretación estructural.",
        f"Filas={len(rows)} marcas={len(schedule.marks)} barras={schedule.total_bars}",
        f"Peso calculado (tabla interna)={schedule.total_weight_kg:.2f} kg",
    ]
    if schedule.total_declared_weight_kg is not None:
        notes.append(
            f"Peso declarado (Weight_-_CUT)={schedule.total_declared_weight_kg:.2f} kg"
        )
        notes.append(
            f"Delta (declarado - calculado)="
            f"{recon['delta_declared_minus_calculated_kg']} kg"
        )
    if file_weight is not None:
        notes.append(f"Peso archivo origen={file_weight:.2f} kg")
        notes.append(
            f"Delta (archivo - calculado)={recon['delta_file_minus_calculated_kg']} kg"
        )
    schedule.notes = " ".join(notes)
    schedule.status = "draft"
    return schedule


def element_totals(rows: list[BbsRow]) -> dict[str, dict[str, int]]:
    """Distribución por elemento: registros y barras."""
    out: dict[str, dict[str, int]] = defaultdict(lambda: {"records": 0, "bars": 0})
    for row in rows:
        key = row.element or "UNKNOWN"
        out[key]["records"] += 1
        out[key]["bars"] += int(row.total or 0)
    return dict(out)


def merge_cad_with_sdi(cad_rows: list[BbsRow], sdi_rows: list[BbsRow]) -> list[BbsRow]:
    """
    Completa Element_mark vacío del CAD usando SDI por marca original.

    Prefiere geometría/atributos CAD; elemento y dims faltantes vienen del SDI.
    """
    by_mark = {r.mark.lstrip("0") or "0": r for r in sdi_rows}
    # También indexar con padding
    by_mark.update({r.mark: r for r in sdi_rows})

    merged: list[BbsRow] = []
    for cad in cad_rows:
        key = cad.mark
        sdi = by_mark.get(key) or by_mark.get(key.lstrip("0") or "0")
        if sdi is None:
            merged.append(cad)
            continue
        data = cad.model_dump()
        if not data.get("element"):
            data["element"] = sdi.element
        for dim in ("A", "B", "C", "D", "E", "F", "G", "H", "J", "K"):
            if data.get(dim) in (None, 0) and getattr(sdi, dim):
                data[dim] = getattr(sdi, dim)
        if not data.get("shape") and sdi.shape:
            data["shape"] = sdi.shape
        if data.get("weight_cut_kg") is None and sdi.weight_cut_kg is not None:
            data["weight_cut_kg"] = sdi.weight_cut_kg
        data["source"] = "merged"
        data["raw"] = {**cad.raw, "sdi_element": sdi.element, "sdi_mark": sdi.mark}
        # Propagar peso de archivo SDI si existe
        if "file_weight_kg" in sdi.raw:
            data["raw"]["file_weight_kg"] = sdi.raw["file_weight_kg"]
        merged.append(BbsRow(**data))
    return merged


def load_bbs_rows(
    path: str | Path,
    *,
    sdi_path: str | Path | None = None,
    sheet: str | None = None,
) -> list[BbsRow]:
    """
    Entrada unificada: .SDI, .DXF, .DWG, .XLSX, .XLS → mismas filas BbsRow.

    Si el CAD viene sin Element_mark, pase sdi_path para completar elementos.
    """
    from despiece.bbs.cad_attrs import extract_bbs_from_cad
    from despiece.bbs.excel_bbs import load_bbs_excel
    from despiece.bbs.sdi import load_sdi

    file_path = Path(path)
    suffix = file_path.suffix.lower()
    if suffix == ".sdi":
        rows = load_sdi(file_path)
    elif suffix == ".csv":
        from despiece.bbs.excel_bbs import load_bbs_csv

        rows = load_bbs_csv(file_path)
    elif suffix in {".xlsx", ".xls"}:
        rows = load_bbs_excel(file_path, sheet=sheet)
    elif suffix == ".json":
        from despiece.bbs.excel_bbs import load_bbs_json

        rows = load_bbs_json(file_path)
    elif suffix in {".dxf", ".dwg"}:
        rows = extract_bbs_from_cad(file_path)
        if sdi_path is not None:
            rows = merge_cad_with_sdi(rows, load_sdi(sdi_path))
    else:
        raise ValueError(
            f"Formato BBS no soportado: {suffix}. Use .sdi, .dxf, .dwg, .xlsx, .xls, .csv o .json"
        )
    if not rows:
        raise ValueError(
            f"El archivo no contiene filas de cartilla: {file_path.name}."
        )
    return rows
