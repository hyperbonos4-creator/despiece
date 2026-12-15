"""Los errores de la CLI salen en una línea, con código distinto de cero."""

from __future__ import annotations

from pathlib import Path

from typer.testing import CliRunner

from despiece.cli import app

RUNNER = CliRunner()
EXAMPLES = Path(__file__).resolve().parents[1] / "examples"
CASA = EXAMPLES / "real" / "CASA_DESPIECE_TEST_001" / "03_DESPIECE" / "cartilla_maestra.json"


def _no_trace(result) -> None:
    assert "Traceback" not in (result.output or "")
    assert result.exception is None or result.exit_code != 0


def test_version_and_bad_paths(tmp_path: Path):
    assert RUNNER.invoke(app, ["version"]).exit_code == 0
    empty = tmp_path / "vacio.dxf"
    empty.write_bytes(b"")
    garbage = tmp_path / "basura.dxf"
    garbage.write_bytes(b"no es un dxf")
    missing = tmp_path / "no-esta.dxf"
    for args in (
        ["inspect-cad", str(empty)],
        ["inspect-cad", str(garbage)],
        ["inspect-cad", str(missing)],
        ["interpret", str(garbage)],
        ["interpret", str(CASA if CASA.exists() else empty)],
    ):
        result = RUNNER.invoke(app, args)
        assert result.exit_code != 0, args
        _no_trace(result)


def test_import_rejects_empty_and_imports_sdi(tmp_path: Path):
    sdi = tmp_path / "roto.SDI"
    sdi.write_text("esto no es un SDI\n[LDDAT:roto\n", encoding="utf-8")
    csv = tmp_path / "solo.csv"
    csv.write_text("marca,diametro_mm,figura,longitud_corte_mm,cantidad\n", encoding="utf-8")
    bad_xlsx = tmp_path / "roto.xlsx"
    bad_xlsx.write_bytes(b"PK\x03\x04 no es excel")
    for path in (sdi, csv, bad_xlsx):
        result = RUNNER.invoke(app, ["import-bbs", str(path), "-o", str(tmp_path / path.stem)])
        assert result.exit_code not in (0, None)
        _no_trace(result)
    out = tmp_path / "uk"
    result = RUNNER.invoke(app, ["import-bbs", str(EXAMPLES / "real" / "1001.SDI"), "-o", str(out)])
    assert result.exit_code == 0, result.output
    cartilla = next(out.glob("*_bbs.json"))
    approved = tmp_path / "aprobada"
    sealed = RUNNER.invoke(
        app,
        [
            "aprobar-bbs",
            str(cartilla),
            "--by",
            "Ing. Pérez",
            "--acknowledge-warnings",
            "-o",
            str(approved),
        ],
    )
    assert sealed.exit_code == 0, sealed.output
    plan_json = next(approved.glob("*_aprobada.json"))
    plan = RUNNER.invoke(app, ["plan-corte", str(plan_json), "-o", str(tmp_path / "plan")])
    assert plan.exit_code == 0, plan.output


def test_shape51_import_is_review_required(tmp_path: Path):
    result = RUNNER.invoke(app, ["import-bbs", str(CASA), "-o", str(tmp_path / "casa")])
    assert result.exit_code == 3
    _no_trace(result)
    assert "REVIEW_REQUIRED" in result.output
    cartilla = next((tmp_path / "casa").glob("*_bbs.json"))
    blocked = RUNNER.invoke(
        app,
        [
            "aprobar-bbs",
            str(cartilla),
            "--by",
            "Ing. Pérez",
            "--acknowledge-warnings",
            "-o",
            str(tmp_path / "no"),
        ],
    )
    assert blocked.exit_code != 0
    _no_trace(blocked)
    for mark in ("M002", "M004"):
        resolved = RUNNER.invoke(
            app,
            [
                "resolver-geometria",
                str(cartilla),
                "--mark",
                mark,
                "--by",
                "Ing. Pérez",
                "--reason",
                "Acepto la longitud de corte de la cartilla",
            ],
        )
        assert resolved.exit_code == 0, resolved.output
    sealed = RUNNER.invoke(
        app,
        [
            "aprobar-bbs",
            str(cartilla),
            "--by",
            "Ing. Pérez",
            "--acknowledge-warnings",
            "-o",
            str(tmp_path / "si"),
        ],
    )
    assert sealed.exit_code == 0, sealed.output
    plan_json = next((tmp_path / "si").glob("*_aprobada.json"))
    plan = RUNNER.invoke(app, ["plan-corte", str(plan_json), "-o", str(tmp_path / "plan")])
    assert plan.exit_code == 0, plan.output


def test_json_errors_are_clean(tmp_path: Path):
    bad = tmp_path / "mal.json"
    bad.write_text("{no json", encoding="utf-8")
    for args in (
        ["verificar", str(bad)],
        ["cartilla", str(bad)],
        ["plan-corte", str(bad)],
        ["export-proveedor", str(bad), "-o", str(tmp_path / "out")],
    ):
        result = RUNNER.invoke(app, args)
        assert result.exit_code not in (0, None), args
        _no_trace(result)
    beam = EXAMPLES / "sample_beam.dxf"
    inspected = RUNNER.invoke(app, ["inspect-cad", str(beam), "-o", str(tmp_path / "snap.json")])
    assert inspected.exit_code == 0, inspected.output
    demo = RUNNER.invoke(app, ["demo", "-o", str(tmp_path / "demo")])
    assert demo.exit_code == 0, demo.output
