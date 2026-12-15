"""Corrida ciega de CASA_DESPIECE_TEST_001.

Fase 1: interpreta los DXF, las variantes de unidades y la cartilla sin abrir
05_VALIDACION. Fase 2: abre la verdad-terreno y compara. No modifica los
originales ni el motor.
"""

from __future__ import annotations

import datetime
import hashlib
import json
import os
import platform
import subprocess
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

os.environ.setdefault("DESPIECE_APPROVAL_SECRET", "casa-ciego-no-es-clave-de-obra")

CASA = Path(sys.argv[1]) if len(sys.argv) > 1 else (
    ROOT / "examples" / "real" / "CASA_DESPIECE_TEST_001"
)
OUT = Path(sys.argv[2]) if len(sys.argv) > 2 else (CASA / "salida_ciega")


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _git() -> str:
    try:
        return subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=ROOT, text=True
        ).strip()
    except (OSError, subprocess.CalledProcessError):
        return ""


def _deps() -> str:
    from importlib import metadata

    rows = []
    for dist in sorted(metadata.distributions(), key=lambda item: item.metadata["Name"].lower()):
        rows.append(f"{dist.metadata['Name']}=={dist.version}")
    return "\n".join(rows) + "\n"


def main() -> None:
    from despiece import __version__
    from despiece.bbs.convert import load_bbs_rows, schedule_from_rows
    from despiece.cad.importer import import_drawing
    from despiece.cad.units import normalized_geometry
    from despiece.intelligence.pipeline import interpret_file

    before = {
        str(path.relative_to(CASA)): _sha256(path)
        for path in sorted(CASA.rglob("*"))
        if path.is_file() and "05_VALIDACION" not in path.parts and "salida_ciega" not in path.parts
    }

    blind: dict = {"inputs": before, "interpret": {}, "units": {}, "cartilla": {}, "association": {}}  # noqa: E501  # el enunciado no cabe en 100 sin cortar una palabra
    for rel in [
        "01_ARQUITECTURA/planta_arquitectonica_m.dxf",
        "02_ESTRUCTURA/planta_estructural_mm.dxf",
        "02_ESTRUCTURA/detalles_refuerzo_sinteticos_mm.dxf",
    ]:
        _drawing, result = interpret_file(CASA / rel, project_name=Path(rel).stem)
        blind["interpret"][rel] = {
            "elements": sorted(proposal.element_id.replace("-", "") for proposal in result.proposals),  # noqa: E501  # el enunciado no cabe en 100 sin cortar una palabra
            "types": dict(Counter(proposal.element_type for proposal in result.proposals)),
            "bars": sum(bar.quantity for proposal in result.proposals for bar in proposal.bars),
            "recognized_marks": sorted(
                {
                    record["mark"]
                    for proposal in result.proposals
                    for record in proposal.metadata.get("recognized") or []
                    if record.get("mark")
                }
            ),
            "needs_review": sum(1 for proposal in result.proposals if proposal.needs_review),
        }
    for path in sorted((CASA / "06_VARIANTES_UNIDADES").glob("*.dxf")):
        drawing = import_drawing(path)
        geometry = normalized_geometry(drawing)
        blind["units"][path.name] = {
            "unit": drawing.units_hint,
            "reliable": bool(drawing.unit_scale and drawing.unit_scale.reliable),
            "line_mm": [
                round(item["length_mm"], 3)
                for item in (geometry or [])
                if item["kind"] == "line"
            ],
        }
    for ext in ("xlsx", "csv", "json"):
        file_path = CASA / "03_DESPIECE" / f"cartilla_maestra.{ext}"
        try:
            rows = load_bbs_rows(file_path)
            schedule = schedule_from_rows(rows, project_name="casa")
            blind["cartilla"][ext] = {
                "ok": True,
                "marks": len(schedule.marks),
                "bars": schedule.total_bars,
                "kg": round(schedule.total_weight_kg, 3),
                "review": sorted(
                    mark.mark
                    for mark in schedule.marks
                    if "GEOMETRY_REVIEW_REQUIRED" in (mark.notes or "")
                ),
            }
        except Exception as exc:  # noqa: BLE001
            blind["cartilla"][ext] = {"ok": False, "error": f"{type(exc).__name__}: {exc}"[:180]}

    for path in sorted((CASA / "07_ASOCIACION").glob("*.dxf")):
        _drawing, result = interpret_file(path, project_name=path.stem)
        proposal = result.proposals[0] if result.proposals else None
        meta = proposal.metadata if proposal else {}
        source = meta.get("length_source")
        adopted = meta.get("length_m") if source in {"geometry", "text", "text_drawing_units"} else None  # noqa: E501  # el enunciado no cabe en 100 sin cortar una palabra
        blind["association"][path.name] = {
            "element_id": proposal.element_id if proposal else "",
            "length_source": source,
            "length_link": meta.get("length_link"),
            "adopted_length_m": adopted,
            "needs_review": bool(proposal.needs_review) if proposal else True,
        }

    after = {
        key: _sha256(CASA / key)
        for key in before
    }
    untouched = before == after

    # Fase 2. La verdad-terreno se abre solo ahora.
    validation = CASA / "05_VALIDACION"
    gold_elements = json.loads((validation / "gold_truth_elements.json").read_text(encoding="utf-8"))  # noqa: E501  # el enunciado no cabe en 100 sin cortar una palabra
    gold_bars = json.loads((validation / "gold_truth_element_bars.json").read_text(encoding="utf-8"))  # noqa: E501  # el enunciado no cabe en 100 sin cortar una palabra
    cartilla = {
        item["mark"]: item
        for item in json.loads((CASA / "03_DESPIECE" / "cartilla_maestra.json").read_text(encoding="utf-8"))  # noqa: E501  # el enunciado no cabe en 100 sin cortar una palabra
    }
    gold_ids = sorted(item["element_id"] for item in gold_elements)
    gold_bar_count = sum(item["quantity_per_element"] for item in gold_bars)
    gold_kg = round(
        sum(
            item["quantity_per_element"]
            * cartilla[item["mark"]]["cut_length_m"]
            * cartilla[item["mark"]]["unit_weight_kg_m"]
            for item in gold_bars
        ),
        3,
    )
    structural = blind["interpret"]["02_ESTRUCTURA/planta_estructural_mm.dxf"]
    detail = blind["interpret"]["02_ESTRUCTURA/detalles_refuerzo_sinteticos_mm.dxf"]
    program_bars = structural["bars"] + detail["bars"]

    def unit_ok(name: str) -> bool:
        recorded = blind["units"][name]
        return any(abs(value - 5800) <= 1 for value in recorded["line_mm"])

    cases = []
    for case_id, filename in (
        ("UT-01", "test_units_mm.dxf"),
        ("UT-02", "test_units_cm.dxf"),
        ("UT-03", "test_units_m.dxf"),
        ("UT-04", "test_units_in.dxf"),
    ):
        recorded = blind["units"][filename]
        ok = unit_ok(filename)
        cases.append({
            "id": case_id,
            "result": "PASS" if ok else "FAIL",
            "evidence": f"{filename}: {recorded['line_mm']} mm ({recorded['unit']})",
            "cause": "" if ok else "la geometría normalizada no mide 5800 mm",
        })
    unitless = blind["units"]["test_units_sin_unidades.dxf"]
    unitless_ok = (not unitless["reliable"]) and not unitless["line_mm"]
    cases.append({
        "id": "UT-05",
        "result": "PASS" if unitless_ok else "FAIL",
        "evidence": str(unitless),
        "cause": "" if unitless_ok else "un archivo sin unidades no debe convertirse",
    })
    expectations = {
        "AS-01.dxf": lambda item: item["length_source"] == "candidate" and item["adopted_length_m"] is None,  # noqa: E501  # el enunciado no cabe en 100 sin cortar una palabra
        "AS-02.dxf": lambda item: item["length_source"] == "ambiguous" and item["adopted_length_m"] is None,  # noqa: E501  # el enunciado no cabe en 100 sin cortar una palabra
        "AS-03.dxf": lambda item: item["length_link"] == "linked" and item["length_source"] == "geometry",  # noqa: E501  # el enunciado no cabe en 100 sin cortar una palabra
    }
    for filename, check in expectations.items():
        item = blind["association"].get(filename)
        ok = bool(item) and check(item)
        cases.append({
            "id": filename.split(".")[0],
            "result": "PASS" if ok else "FAIL",
            "evidence": str(item),
            "cause": "" if ok else "la asociación no cumple la jerarquía de evidencia",
        })
    cart = blind["cartilla"].get("xlsx") or {}
    cart_ok = bool(cart.get("ok")) and cart.get("marks") == 7
    cases.append({
        "id": "TR-01",
        "result": "PASS" if cart_ok else "FAIL",
        "evidence": str(cart),
        "cause": "" if cart_ok else "la cartilla no produjo 7 marcas",
    })
    cases.append({
        "id": "TR-02",
        "result": "N/A",
        "evidence": "sin fixture de cartilla histórica aprobada en el expediente",
        "cause": "cubierto por las pruebas de sello del proyecto",
    })

    report = {
        "run_at": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
        "version": __version__,
        "commit": _git(),
        "python": sys.version.split()[0],
        "platform": platform.platform(),
        "originals_untouched": untouched,
        "blind": blind,
        "compare": {
            "elements": {
                "gold": len(gold_ids),
                "found_structural": len(structural["elements"]),
                "same_ids": structural["elements"] == gold_ids,
            },
            "bars": {"gold": gold_bar_count, "program": program_bars, "detail": detail["bars"], "structural": structural["bars"]},  # noqa: E501  # el enunciado no cabe en 100 sin cortar una palabra
            "kg": {"gold": gold_kg, "program": 0.0},
            "marks": {"gold": sorted(cartilla), "detail_recognized": detail["recognized_marks"]},
        },
        "cases": cases,
    }
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "casa_blind.json").write_text(json.dumps(report, indent=1, ensure_ascii=False), encoding="utf-8")  # noqa: E501  # el enunciado no cabe en 100 sin cortar una palabra
    with (OUT / "casa_history.jsonl").open("a", encoding="utf-8") as handle:
        handle.write(json.dumps({
            "run_at": report["run_at"],
            "commit": report["commit"],
            "version": __version__,
            "python": report["python"],
            "cases": {item["id"]: item["result"] for item in cases},
            "bars_program": program_bars,
            "bars_gold": gold_bar_count,
            "kg_gold": gold_kg,
        }, ensure_ascii=False) + "\n")
    deps = OUT / "dependencias.txt"
    deps.write_text(_deps(), encoding="utf-8")
    lines = [
        f"# CASA_DESPIECE_TEST_001 — corrida ciega ({report['run_at']})",
        "",
        f"Versión {__version__}. Commit {report['commit'] or 'sin commit'}. Python {report['python']}.",  # noqa: E501  # el enunciado no cabe en 100 sin cortar una palabra
        f"Originales intactos: {untouched}.",
        "",
        f"Elementos en planta: {len(structural['elements'])}/{len(gold_ids)} (ids idénticos: {structural['elements'] == gold_ids}).",  # noqa: E501  # el enunciado no cabe en 100 sin cortar una palabra
        f"Barras del programa {program_bars} frente a verdad-terreno {gold_bar_count}.",
        f"Kilogramos del programa 0 frente a {gold_kg}. Los planos no traen el acero de la cartilla; no se completa la cifra.",  # noqa: E501  # el enunciado no cabe en 100 sin cortar una palabra
        f"Marcas reconocidas en el detalle: {detail['recognized_marks']} de {sorted(cartilla)}.",
        "",
        "| Caso | Resultado | Evidencia | Causa |",
        "|---|---|---|---|",
    ]
    lines.extend(
        f"| {item['id']} | {item['result']} | {item['evidence']} | {item['cause']} |"
        for item in cases
    )
    (OUT / "casa_blind.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
