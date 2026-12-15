"""CLI del motor de despiece."""

from __future__ import annotations

from datetime import UTC
from pathlib import Path

import typer
from rich.console import Console
from rich.table import Table

from despiece import __version__
from despiece.cad.importer import import_drawing
from despiece.export.excel import export_schedule_excel
from despiece.export.json_export import export_drawing_json, export_schedule_json
from despiece.schedule.builder import build_schedule, load_bars_json

app = typer.Typer(
    name="despiece",
    help="Motor de despiece de acero de refuerzo: CAD → cartilla → pedido",
    no_args_is_help=True,
    pretty_exceptions_enable=False,
)
console = Console()


def _fail(exc: BaseException, code: int = 1) -> None:
    """Mensaje de una línea y salida. Sin volcado de pila."""
    console.print(f"[red]{exc.__class__.__name__}:[/red] {exc}")
    raise typer.Exit(code=code)


@app.callback()
def main_callback() -> None:
    """Despiece CLI."""


@app.command("version")
def version() -> None:
    """Muestra la versión."""
    console.print(f"despiece {__version__}")


@app.command("ui")
def ui(
    host: str = typer.Option("127.0.0.1", "--host", "-h", help="Host"),
    port: int = typer.Option(8000, "--port", "-p", help="Puerto"),
    reload: bool = typer.Option(False, "--reload", help="Auto-reload en desarrollo"),
) -> None:
    """Abre la interfaz web (FastAPI + UI de revisión)."""
    import uvicorn

    console.print(f"[bold green]Despiece UI[/bold green] -> http://{host}:{port}")
    uvicorn.run("despiece.web.app:app", host=host, port=port, reload=reload)


@app.command("view")
def view_cmd(
    path: Path = typer.Argument(..., exists=True, readable=True, help="DXF/DWG o cartilla JSON"),
    sdi: Path | None = typer.Option(
        None, "--sdi", help="SDI para completar Element_mark del CAD"
    ),
    schedule_json: Path | None = typer.Option(
        None, "--schedule", help="Cartilla JSON (si se omite, se importa desde path)"
    ),
    host: str = typer.Option("127.0.0.1", "--host", "-h", help="Host"),
    port: int = typer.Option(8000, "--port", "-p", help="Puerto"),
    open_browser: bool = typer.Option(True, "--open/--no-open", help="Abrir navegador"),
) -> None:
    """Abre el visualizador CAD ↔ cartilla (reutiliza FastAPI)."""
    import json
    import webbrowser
    from threading import Timer

    import uvicorn

    from despiece.bbs.convert import load_bbs_rows, schedule_from_rows
    from despiece.cad.importer import import_drawing
    from despiece.export.json_export import export_drawing_json, export_schedule_json
    from despiece.models.schedule import Schedule
    from despiece.web.session_store import SessionStore

    store = SessionStore()
    suffix = path.suffix.lower()
    drawing_path: Path | None = None
    drawing = None

    if schedule_json is not None:
        data = json.loads(schedule_json.read_text(encoding="utf-8"))
        schedule = Schedule.model_validate(data)
        project = schedule.project_name or path.stem
    elif suffix in {".dxf", ".dwg"}:
        try:
            rows = load_bbs_rows(path, sdi_path=sdi)
        except Exception as exc:  # noqa: BLE001
            raise typer.BadParameter(str(exc)) from exc
        schedule = schedule_from_rows(rows, project_name=path.stem, source_file=path)
        project = schedule.project_name
        drawing_path = path
        drawing = import_drawing(path)
    elif suffix == ".json":
        data = json.loads(path.read_text(encoding="utf-8"))
        schedule = Schedule.model_validate(data)
        project = schedule.project_name or path.stem
    else:
        raise typer.BadParameter("Use DXF/DWG, cartilla JSON, o --schedule")

    if drawing_path is None and suffix in {".dxf", ".dwg"}:
        drawing_path = path
        drawing = import_drawing(path)

    session = store.create(project_name=project, source_filename=path.name)
    if drawing_path is not None:
        dest = session.dir() / f"source{drawing_path.suffix.lower()}"
        if Path(drawing_path).resolve() != dest.resolve():
            dest.write_bytes(Path(drawing_path).read_bytes())
        session.drawing_path = str(dest)
        if drawing is None:
            drawing = import_drawing(dest)
        snap = export_drawing_json(drawing, session.dir() / "drawing.json")
        session.files["drawing_json"] = str(snap)

    session.schedule = schedule
    if (schedule.status or "").strip().lower() == "approved":
        # El sello HMAC se exige en cada lectura; aquí solo se enruta la sesión
        # para que plan-corte y las descargas usen la cartilla aprobada.
        session.approved_schedule = schedule
    from despiece.visualization.versions import record_version

    record_version(
        session,
        schedule,
        "aprobada" if (schedule.status or "").strip().lower() == "approved" else "importada",
    )
    cartilla_path = export_schedule_json(schedule, session.dir() / "propuesta.json")
    session.files["propuesta_json"] = str(cartilla_path)
    store.save(session)

    url = f"http://{host}:{port}/view?session={session.id}"
    console.print(f"[bold green]Despiece viewer[/bold green] -> {url}")
    console.print(
        f"Sesión {session.id}: {len(schedule.marks)} marcas · status={schedule.status}"
    )
    if open_browser:
        Timer(0.8, lambda: webbrowser.open(url)).start()
    uvicorn.run("despiece.web.app:app", host=host, port=port, reload=False)


@app.command("inspect-cad")
def inspect_cad(
    path: Path = typer.Argument(..., exists=True, readable=True, help="Archivo DXF/DWG"),
    out: Path | None = typer.Option(
        None, "--out", "-o", help="JSON de salida del snapshot"
    ),
) -> None:
    """Importa un plano CAD y resume capas, entidades, textos y cotas."""
    try:
        drawing = import_drawing(path)
    except Exception as exc:  # noqa: BLE001
        _fail(exc)
    summary = drawing.summary()

    console.print(f"[bold]Archivo:[/bold] {summary['source_path']}")
    console.print(f"[bold]Formato:[/bold] {summary['source_format']}")
    console.print(f"[bold]Unidades:[/bold] {drawing.units_hint}")
    if drawing.unit_scale is not None:
        scale = drawing.unit_scale
        factor = "—" if scale.factor_to_mm is None else f"{scale.factor_to_mm:g}"
        console.print(
            f"[bold]Factor a mm:[/bold] {factor}  "
            f"[bold]Origen:[/bold] {scale.source}  "
            f"[bold]Fiable:[/bold] {'sí' if scale.reliable else 'no'}"
        )
    console.print(
        f"[bold]Capas:[/bold] {summary['layers']}  "
        f"[bold]Entidades:[/bold] {summary['entities']}  "
        f"[bold]Textos:[/bold] {summary['texts']}  "
        f"[bold]Cotas:[/bold] {summary['dimensions']}"
    )

    table = Table(title="Estadísticas por tipo")
    table.add_column("Tipo")
    table.add_column("Cantidad", justify="right")
    for kind, count in sorted(summary["stats"].items(), key=lambda x: (-x[1], x[0])):
        table.add_row(kind, str(count))
    console.print(table)

    if out:
        export_drawing_json(drawing, out)
        console.print(f"[green]Snapshot guardado en[/green] {out}")


@app.command("cartilla")
def cartilla(
    input_json: Path = typer.Argument(
        ..., exists=True, readable=True, help="JSON con barras del despiece"
    ),
    excel: Path | None = typer.Option(
        None, "--excel", "-x", help="Ruta Excel de salida"
    ),
    json_out: Path | None = typer.Option(
        None, "--json", "-j", help="Ruta JSON de cartilla"
    ),
) -> None:
    """
    Genera una cartilla de figuración a partir de un JSON de barras.

    Útil como flujo asistido mientras se construye la interpretación automática del CAD.
    """
    try:
        meta, bars = load_bars_json(input_json)
        schedule = build_schedule(bars, **meta)
    except Exception as exc:  # noqa: BLE001
        _fail(exc)

    table = Table(title=f"Cartilla — {schedule.project_name}")
    table.add_column("Marca")
    table.add_column("Ø")
    table.add_column("Fig")
    table.add_column("Corte (m)", justify="right")
    table.add_column("Cant", justify="right")
    table.add_column("Peso (kg)", justify="right")
    for row in schedule.rows():
        table.add_row(
            row.mark,
            row.diameter,
            row.figure,
            f"{row.cut_length_m:.3f}",
            str(row.quantity),
            f"{row.total_weight_kg:.2f}",
        )
    console.print(table)
    console.print(
        f"[bold]Total barras:[/bold] {schedule.total_bars}  "
        f"[bold]Peso:[/bold] {schedule.total_weight_kg} kg"
    )

    if excel is None and json_out is None:
        excel = Path("output") / f"{_slug(schedule.project_name)}_cartilla.xlsx"
        json_out = Path("output") / f"{_slug(schedule.project_name)}_cartilla.json"

    if excel:
        export_schedule_excel(schedule, excel)
        console.print(f"[green]Excel:[/green] {excel}")
    if json_out:
        export_schedule_json(schedule, json_out)
        console.print(f"[green]JSON:[/green] {json_out}")


@app.command("interpret")
def interpret(
    path: Path = typer.Argument(..., exists=True, readable=True, help="Archivo DXF/DWG"),
    out_dir: Path = typer.Option(Path("output"), "--out", "-o", help="Carpeta de salida"),
    project_name: str | None = typer.Option(None, "--name", "-n", help="Nombre del proyecto"),
) -> None:
    """
    Interpreta anotaciones de vigas/columnas en un plano CAD y propone cartilla.

    Flujo: CAD → textos → propuesta → Excel/JSON + sesión de revisión.
    """
    from despiece.intelligence.pipeline import interpret_file, schedule_from_interpretation
    from despiece.models.review import session_from_interpretation
    from despiece.review.io import save_interpretation, save_review

    try:
        drawing, result = interpret_file(path, project_name=project_name)
        schedule = schedule_from_interpretation(result, source_file=str(path))
    except Exception as exc:  # noqa: BLE001
        _fail(exc)

    out_dir.mkdir(parents=True, exist_ok=True)
    stem = _slug(result.project_name or path.stem)

    console.print(f"[bold]Plano:[/bold] {drawing.source_path}")
    console.print(
        f"[bold]Propuestas:[/bold] {len(result.proposals)}  "
        f"[bold]Requieren revisión:[/bold] {result.review_count}"
    )

    prop_table = Table(title="Elementos interpretados")
    prop_table.add_column("Elemento")
    prop_table.add_column("Tipo")
    prop_table.add_column("Confianza")
    prop_table.add_column("Barras", justify="right")
    prop_table.add_column("Warnings", justify="right")
    prop_table.add_column("Texto fuente")
    for p in result.proposals:
        prop_table.add_row(
            p.element_id,
            p.element_type,
            p.confidence.value,
            str(sum(b.quantity for b in p.bars)),
            str(len(p.warnings)),
            (p.source_text[:42] + "…") if len(p.source_text) > 42 else p.source_text,
        )
    console.print(prop_table)

    if result.unmatched_texts:
        console.print("[yellow]Textos no interpretados:[/yellow]")
        for t in result.unmatched_texts[:10]:
            console.print(f"  • {t}")

    _print_schedule(schedule, title="Cartilla propuesta")

    excel = out_dir / f"{stem}_propuesta.xlsx"
    json_path = out_dir / f"{stem}_propuesta.json"
    interp_path = out_dir / f"{stem}_interpretacion.json"
    review_path = out_dir / f"{stem}_revision.json"

    export_schedule_excel(schedule, excel)
    export_schedule_json(schedule, json_path)
    save_interpretation(result, interp_path)
    export_drawing_json(drawing, out_dir / f"{stem}_drawing.json")

    session = session_from_interpretation(result, interpretation_path=str(interp_path))
    save_review(session, review_path)

    console.print(f"[green]Excel:[/green] {excel}")
    console.print(f"[green]Cartilla JSON:[/green] {json_path}")
    console.print(f"[green]Interpretación:[/green] {interp_path}")
    console.print(f"[green]Revisión:[/green] {review_path}")
    console.print(
        "[dim]Edite la revisión (accepted/rejected/corrected) y ejecute: "
        f"despiece review-apply {interp_path} {review_path}[/dim]"
    )


@app.command("review-init")
def review_init(
    interpretation: Path = typer.Argument(..., exists=True, help="JSON de interpretación"),
    out: Path | None = typer.Option(None, "--out", "-o", help="JSON de revisión"),
    reviewer: str = typer.Option("", "--by", help="Nombre del revisor"),
    auto_accept_high: bool = typer.Option(
        False, "--auto-accept-high", help="Aceptar automáticamente confianza high"
    ),
) -> None:
    """Crea una sesión de revisión editable a partir de una interpretación."""
    from despiece.models.review import session_from_interpretation
    from despiece.review.io import load_interpretation, save_review

    result = load_interpretation(interpretation)
    session = session_from_interpretation(
        result,
        interpretation_path=str(interpretation),
        reviewed_by=reviewer,
        auto_accept_high=auto_accept_high,
    )
    target = out or interpretation.with_name(
        interpretation.stem.replace("_interpretacion", "") + "_revision.json"
    )
    save_review(session, target)
    console.print(f"[green]Sesión de revisión:[/green] {target}")
    console.print(session.summary())


@app.command("review-apply")
def review_apply(
    interpretation: Path = typer.Argument(..., exists=True, help="JSON de interpretación"),
    review: Path = typer.Argument(..., exists=True, help="JSON de revisión editado"),
    out_dir: Path = typer.Option(Path("output"), "--out", "-o", help="Carpeta de salida"),
    reviewer: str = typer.Option("", "--by", help="Nombre del revisor"),
    acknowledge_warnings: bool = typer.Option(
        False,
        "--acknowledge-warnings",
        help="Reconocer WARNING de verificación de forma explícita antes de aprobar",
    ),
) -> None:
    """Aplica la revisión del ingeniero y genera cartilla aprobada."""
    from datetime import datetime

    from despiece.intelligence.pipeline import schedule_from_interpretation
    from despiece.models.review import DecisionStatus, ReviewValidationError, apply_review
    from despiece.review.io import load_interpretation, load_review, save_interpretation

    result = load_interpretation(interpretation)
    session = load_review(review)
    if reviewer:
        session.reviewed_by = reviewer
    session.reviewed_at = datetime.now(UTC)

    pending = [
        f"{d.proposal_id or '?'} ({d.element_id})"
        for d in session.decisions
        if d.status == DecisionStatus.PENDING
    ]
    if pending:
        console.print(
            f"[yellow]Elementos aún pending (no entran a cartilla):[/yellow] {', '.join(pending)}"
        )

    try:
        approved = apply_review(result, session)
    except ReviewValidationError as exc:
        console.print(f"[red]Aprobación bloqueada:[/red] {exc}")
        raise typer.Exit(code=1) from exc

    from despiece.models.review import ReviewValidationError as GateError
    from despiece.validation import mark_schedule_approved, verify_schedule
    from despiece.validation.engine import validate_reviewer_identity

    try:
        reviewer = validate_reviewer_identity(session.reviewed_by or reviewer or "")
    except GateError as exc:
        console.print(f"[red]Revisor inválido:[/red] {exc}")
        raise typer.Exit(code=1) from exc

    from despiece.validation.reconciliation import (
        ReconciliationBlocked,
        commit_reconciliation,
        reconcile,
    )

    report = reconcile(result, approved, session)
    draft = schedule_from_interpretation(
        approved,
        prepared_by=reviewer,
        status="draft",
    )
    commit_reconciliation(draft, report, result)
    verification = verify_schedule(draft, acknowledge_warnings=acknowledge_warnings)
    if not report.approvable:
        out_dir.mkdir(parents=True, exist_ok=True)
        stem = _slug(approved.project_name or "borrador")
        draft_path = out_dir / f"{stem}_borrador.json"
        report_path = out_dir / f"{stem}_conciliacion.json"
        draft_path.write_text(draft.model_dump_json(indent=2), encoding="utf-8")
        report_path.write_text(report.model_dump_json(indent=2), encoding="utf-8")
        blocked = ReconciliationBlocked(report)
        console.print(f"[red]Aprobación bloqueada:[/red] {blocked}")
        for spec in report.pending_specs():
            missing = ", ".join(spec.missing) or "sin destino"
            console.print(
                f"  pendiente {spec.element_id} {spec.mark} "
                f"({spec.reinforcement_spec_id}): {missing}"
            )
        console.print(f"[yellow]Borrador conservado:[/yellow] {draft_path}")
        console.print(f"[yellow]Conciliación:[/yellow] {report_path}")
        raise typer.Exit(code=1)
    if not verification.approval_eligible:
        console.print(
            f"[red]Verificación no elegible[/red] "
            f"(status={verification.status}, summary={verification.summary})."
        )
        if verification.summary.get("warning") and not acknowledge_warnings:
            console.print(
                "[yellow]Hay WARNING: reintente con --acknowledge-warnings "
                "tras revisar el informe.[/yellow]"
            )
        raise typer.Exit(code=1)
    try:
        schedule = mark_schedule_approved(
            draft,
            reviewed_by=reviewer,
            verification=verification,
            reconciliation=report,
            interpretation=result,
            review=session,
            approved=approved,
        )
    except ReconciliationBlocked as exc:
        console.print(f"[red]Aprobación bloqueada:[/red] {exc}")
        raise typer.Exit(code=1) from exc
    except GateError as exc:
        console.print(f"[red]Aprobación bloqueada por verificación:[/red] {exc}")
        raise typer.Exit(code=1) from exc

    out_dir.mkdir(parents=True, exist_ok=True)
    stem = _slug(approved.project_name or "aprobado")
    excel = out_dir / f"{stem}_aprobada.xlsx"
    json_path = out_dir / f"{stem}_aprobada.json"
    approved_path = out_dir / f"{stem}_aprobada_interpretacion.json"

    try:
        export_schedule_excel(schedule, excel)
        export_schedule_json(schedule, json_path)
        from despiece.export.supplier import export_supplier_bundle

        bundle = export_supplier_bundle(
            schedule,
            out_dir,
            stem=stem,
            supplier_name=schedule.supplier,
        )
    except GateError as exc:
        console.print(f"[red]Exportación de aprobada bloqueada:[/red] {exc}")
        raise typer.Exit(code=2) from exc

    from despiece.validation.artifacts import bind_approval_artifacts

    # Huellas de los bytes emitidos; el sello se re-firma con ellas (sesión/CLI).
    bind_approval_artifacts(
        schedule,
        {
            "aprobada_xlsx": excel,
            "aprobada_json": json_path,
            "proveedor_xlsx": bundle["excel"],
            "proveedor_csv": bundle["csv"],
            "proveedor_json": bundle["json"],
        },
    )
    # Metadatos firmados (no reescribe los artefactos ya huelleados)
    meta = out_dir / f"{stem}_aprobacion_meta.json"
    meta.write_text(
        schedule.model_dump_json(indent=2),
        encoding="utf-8",
    )

    save_interpretation(approved, approved_path)

    console.print(session.summary())
    _print_schedule(schedule, title="Cartilla aprobada")
    console.print(f"[green]Excel:[/green] {excel}")
    console.print(f"[green]JSON:[/green] {json_path}")
    console.print(f"[green]Pedido proveedor:[/green] {bundle['excel']}")


@app.command("export-proveedor")
def export_proveedor(
    cartilla: Path = typer.Argument(
        ..., exists=True, help="JSON de cartilla (propuesta o aprobada)"
    ),
    out_dir: Path = typer.Option(Path("output"), "--out", "-o", help="Carpeta de salida"),
    unit: str = typer.Option("cm", "--unit", "-u", help="Unidad de tramos: cm o m"),
    supplier: str = typer.Option("", "--supplier", "-s", help="Nombre del proveedor"),
) -> None:
    """
    Exporta cartilla a Excel/CSV/JSON estructurado tipo pedido DL-NET.

    Las medidas de tramos salen en cm por defecto (práctica de figuración).
    """
    import json

    from despiece.export.supplier import export_supplier_bundle
    from despiece.models.schedule import Schedule

    if unit not in {"cm", "m"}:
        raise typer.BadParameter("unit debe ser cm o m")

    try:
        data = json.loads(cartilla.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        _fail(exc)
    # Acepta cartilla exportada (con marks) o InterpretationResult no aplica aquí
    if "marks" in data:
        schedule = Schedule.model_validate(data)
    elif "rows" in data and "project_name" in data:
        # reconstruir mínimo desde filas no es ideal; exigir marks
        raise typer.BadParameter("El JSON debe ser una cartilla con campo 'marks'")
    else:
        raise typer.BadParameter("JSON de cartilla no reconocido")

    from despiece.models.review import ReviewValidationError

    stem = _slug(schedule.project_name or cartilla.stem)
    try:
        bundle = export_supplier_bundle(
            schedule,
            out_dir,
            stem=stem,
            length_unit=unit,  # type: ignore[arg-type]
            supplier_name=supplier or schedule.supplier,
        )
    except ReviewValidationError as exc:
        console.print(f"[red]Exportación bloqueada:[/red] {exc}")
        raise typer.Exit(code=2) from exc

    console.print("[bold green]Pedido proveedor generado[/bold green]")
    for kind, path in bundle.items():
        console.print(f"  {kind}: {path}")


@app.command("plan-corte")
def plan_corte(
    cartilla: Path = typer.Argument(..., exists=True, help="JSON de cartilla APPROVED"),
    out_dir: Path = typer.Option(Path("output"), "--out", "-o", help="Carpeta de salida"),
    profile: Path | None = typer.Option(
        None, "--profile", "-p", help="JSON PlantProfile (default 12 m, kerf 3 mm)"
    ),
) -> None:
    """Plan de corte 1D por diámetro. No modifica la cartilla aprobada."""
    from despiece.optimization.constraints import PlantProfile
    from despiece.optimization.plan import PlanRejected, build_cut_plan
    from despiece.optimization.plan_export import export_plan_bundle, load_schedule_json

    try:
        schedule = load_schedule_json(cartilla)
    except Exception as exc:  # noqa: BLE001
        _fail(exc)
    plant = PlantProfile.from_file(profile) if profile else PlantProfile()
    try:
        plan = build_cut_plan(schedule, plant)
    except PlanRejected as exc:
        console.print(f"[red]Plan de corte rechazado:[/red] {exc}")
        raise typer.Exit(code=exc.exit_code) from exc

    files = export_plan_bundle(plan, out_dir)
    console.print(
        f"[green]Plan_de_Corte[/green] {plan.project_name} · "
        f"uso {plan.waste.utilization_pct}% · scrap {plan.waste.scrap_kg} kg"
    )
    for kind, path in files.items():
        console.print(f"  {kind}: {path}")


@app.command("review-decide")
def review_decide(
    review: Path = typer.Argument(..., exists=True, help="JSON de revisión"),
    proposal_id: str = typer.Argument(..., help="Identidad de la propuesta"),
    status: str = typer.Option(..., "--status", "-s", help="accepted | rejected | pending | corrected"),  # noqa: E501  # el enunciado no cabe en 100 sin cortar una palabra
    out: Path | None = typer.Option(None, "--out", "-o", help="Salida (default: sobrescribe)"),
    acknowledge_assumptions: bool = typer.Option(
        False,
        "--acknowledge-assumptions",
        help="Confirma los supuestos de esta propuesta",
    ),
    note: str = typer.Option("", "--note", help="Nota del revisor"),
) -> None:
    """Fija la decisión de una propuesta. No usa element_id."""
    from despiece.models.review import DecisionStatus
    from despiece.review.io import load_review, save_review

    session = load_review(review)
    if session.identity_status != "resolved":
        raise typer.BadParameter(" ".join(session.identity_notes) or "IDENTITY_UNRESOLVED")
    matches = [item for item in session.decisions if item.proposal_id == proposal_id]
    if len(matches) != 1:
        raise typer.BadParameter(f"proposal_id no identifica una sola decisión: {proposal_id}")
    try:
        matches[0].status = DecisionStatus(status)
    except ValueError as exc:
        raise typer.BadParameter("status debe ser pending, accepted, rejected o corrected") from exc
    matches[0].acknowledge_assumptions = acknowledge_assumptions
    if note:
        matches[0].reviewer_note = note
    target = out or review
    save_review(session, target)
    console.print(
        f"[green]{proposal_id}[/green] ({matches[0].element_id}) → {matches[0].status.value}"
    )
    console.print(f"[green]Revisión:[/green] {target}")


@app.command("review-accept-all")
def review_accept_all(
    review: Path = typer.Argument(..., exists=True, help="JSON de revisión"),
    interpretation: Path | None = typer.Option(
        None, "--interpretation", "-i", help="JSON interpretación (filtra needs_review)"
    ),
    out: Path | None = typer.Option(None, "--out", "-o", help="Salida (default: sobrescribe)"),
    acknowledge_assumptions: bool = typer.Option(
        False,
        "--acknowledge-assumptions",
        help="Confirma y acepta también elementos con supuestos",
    ),
) -> None:
    """Acepta pendientes. Omite los que requieren revisión salvo --acknowledge-assumptions."""
    from despiece.models.review import DecisionStatus
    from despiece.review.io import load_interpretation, load_review, save_review

    session = load_review(review)
    if session.identity_status != "resolved":
        raise typer.BadParameter(" ".join(session.identity_notes) or "IDENTITY_UNRESOLVED")
    needs: set[str] = set()
    if interpretation and interpretation.exists():
        result = load_interpretation(interpretation)
        needs = {p.proposal_id for p in result.proposals if p.needs_review and p.proposal_id}
    elif not acknowledge_assumptions:
        raise typer.BadParameter(
            "Pase --interpretation para filtrar supuestos, o --acknowledge-assumptions para forzar."
        )

    skipped: list[str] = []
    for decision in session.decisions:
        if decision.status != DecisionStatus.PENDING:
            continue
        if not decision.proposal_id:
            skipped.append(decision.element_id)
            continue
        if decision.proposal_id in needs and not acknowledge_assumptions:
            skipped.append(decision.proposal_id)
            continue
        decision.status = DecisionStatus.ACCEPTED
        if decision.proposal_id in needs and acknowledge_assumptions:
            decision.acknowledge_assumptions = True

    target = out or review
    save_review(session, target)
    console.print(f"[green]Revisión actualizada:[/green] {target}")
    if skipped:
        console.print(f"[yellow]Omitidos (requieren confirmación):[/yellow] {', '.join(skipped)}")
    console.print(session.summary())


@app.command("verificar")
def verificar(
    path: Path = typer.Argument(..., exists=True, help="Archivo .SDI / .DXF / .DWG o cartilla JSON"),  # noqa: E501  # el enunciado no cabe en 100 sin cortar una palabra
    sdi: Path | None = typer.Option(
        None, "--sdi", help="SDI auxiliar si el CAD no trae Element_mark"
    ),
    out: Path | None = typer.Option(
        None, "--out", "-o", help="Guardar informe JSON de verificación"
    ),
    project: str = typer.Option("", "--project", "-p", help="Nombre de proyecto"),
    acknowledge_warnings: bool = typer.Option(
        False,
        "--acknowledge-warnings",
        help="El ingeniero reconoce WARNING y habilita elegibilidad de aprobación",
    ),
) -> None:
    """
    Verificar cartilla: auditoría independiente de cantidades, geometría, pesos y procedencia.

    Estados: PASS | REVIEW_REQUIRED | BLOCKED.
    APPROVED solo existe tras aprobación explícita del ingeniero (review-apply).
    """
    import json

    from despiece.bbs.convert import load_bbs_rows, schedule_from_rows
    from despiece.models.schedule import Schedule
    from despiece.validation import verify_bbs, verify_schedule
    from despiece.validation.types import CheckSeverity, VerificationStatus

    name = project.strip() or path.stem
    suffix = path.suffix.lower()

    if suffix == ".json":
        try:
            schedule = Schedule.model_validate_json(path.read_text(encoding="utf-8"))
        except Exception as exc:  # noqa: BLE001
            _fail(exc)
        report = verify_schedule(schedule, acknowledge_warnings=acknowledge_warnings)
    else:
        try:
            rows = load_bbs_rows(path, sdi_path=sdi)
            schedule = schedule_from_rows(
                rows, project_name=name, project_code=path.stem, source_file=path
            )
        except ValueError as exc:
            _fail(exc)
        report = verify_bbs(
            rows,
            project_name=name,
            schedule=schedule,
            acknowledge_warnings=acknowledge_warnings,
        )

    color = {
        CheckSeverity.PASS: "green",
        CheckSeverity.WARNING: "yellow",
        CheckSeverity.BLOCKED: "red",
    }
    status_color = {
        VerificationStatus.PASS: "green",
        VerificationStatus.REVIEW_REQUIRED: "yellow",
        VerificationStatus.BLOCKED: "red",
        VerificationStatus.APPROVED: "cyan",
    }
    console.print(f"[bold]Verificar cartilla[/bold] — {report.project_name}")
    console.print(report.notes)
    console.print(
        f"Estado: [{status_color[report.status]}]{report.status.value.upper()}[/] | "
        f"Elegible para aprobación: "
        f"{'[green]sí[/green]' if report.approval_eligible else '[red]no[/red]'} | "
        f"Warnings reconocidas: {report.warnings_acknowledged}"
    )
    console.print(
        "Pesos — "
        f"calculado={report.totals.get('calculated_weight_kg')} kg | "
        f"declarado_marcas={report.totals.get('declared_weight_kg')} kg | "
        f"archivo={report.totals.get('source_file_weight_kg')} kg | "
        f"cobertura={report.totals.get('weight_coverage')}"
    )
    console.print(
        f"Inventario: marcas={report.totals.get('marks')} barras={report.totals.get('bars')}"
    )
    table = Table(title="Comprobaciones")
    table.add_column("Estado")
    table.add_column("Código")
    table.add_column("Título")
    table.add_column("Detalle")
    for check in report.checks:
        table.add_row(
            f"[{color[check.severity]}]{check.severity.value.upper()}[/]",
            check.code,
            check.title,
            check.message,
        )
    console.print(table)

    if out is not None:
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(
            json.dumps(report.model_dump(mode="json"), indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
        console.print(f"[green]Informe:[/green] {out}")

    if report.status == VerificationStatus.BLOCKED:
        raise typer.Exit(code=2)
    if report.status == VerificationStatus.REVIEW_REQUIRED:
        raise typer.Exit(code=3)


@app.command("import-bbs")
def import_bbs(
    path: Path = typer.Argument(
        ..., exists=True, help="Archivo .SDI / .DXF / .DWG / .XLSX / .XLS / .CSV con BBS"
    ),
    out_dir: Path = typer.Option(Path("output"), "--out", "-o", help="Carpeta de salida"),
    sdi: Path | None = typer.Option(
        None, "--sdi", help="SDI auxiliar para completar Element_mark desde CAD"
    ),
    sheet: str | None = typer.Option(
        None, "--sheet", help="Hoja Excel cuando hay varias cartillas candidatas"
    ),
    project: str = typer.Option("", "--project", "-p", help="Nombre de proyecto"),
) -> None:
    """Importa cartilla BBS desde .SDI o bloques INSERT/ATTRIB de CAD."""
    from despiece.bbs.convert import element_totals, load_bbs_rows, schedule_from_rows
    from despiece.export.supplier import export_supplier_bundle

    name = project.strip() or path.stem
    try:
        rows = load_bbs_rows(path, sdi_path=sdi, sheet=sheet)
        schedule = schedule_from_rows(
            rows, project_name=name, project_code=path.stem, source_file=path
        )
    except ValueError as exc:
        _fail(exc)
    out_dir.mkdir(parents=True, exist_ok=True)
    stem = _slug(name)
    excel = out_dir / f"{stem}_bbs.xlsx"
    json_path = out_dir / f"{stem}_bbs.json"
    export_schedule_excel(schedule, excel)
    export_schedule_json(schedule, json_path)
    bundle = export_supplier_bundle(schedule, out_dir, stem=f"{stem}_bbs")

    totals = element_totals(rows)
    console.print(f"[bold green]BBS importado[/bold green] filas={len(rows)}")
    for element, info in sorted(totals.items()):
        console.print(f"  {element}: {info['records']} filas, {info['bars']} barras")
    recon = schedule.weight_reconciliation()
    console.print(
        f"  Peso calc={recon['calculated_kg']} kg | "
        f"declarado={recon['declared_kg']} kg | "
        f"archivo={recon['source_file_kg']} kg"
    )
    _print_schedule(schedule, title="Cartilla BBS")
    console.print(f"[green]Excel:[/green] {excel}")
    console.print(f"[green]JSON:[/green] {json_path}")
    console.print(f"[green]Pedido:[/green] {bundle['excel']}")
    from despiece.validation.geometry_review import pending_geometry_marks

    pending = pending_geometry_marks(schedule)
    if pending:
        console.print(
            "[yellow]REVIEW_REQUIRED:[/yellow] "
            f"{', '.join(pending)}. Longitud de corte de la cartilla; "
            "no se inventan tramos. Resuelva con resolver-geometria antes de aprobar."
        )
        raise typer.Exit(code=3)


@app.command("demo")
def demo(
    out_dir: Path = typer.Option(Path("output"), "--out", "-o", help="Carpeta de salida"),
) -> None:
    """Genera un ejemplo de viga (longitudinales + estribos) y exporta cartilla."""
    from despiece.geometry.figures_factory import closed_stirrup, straight
    from despiece.models.bar import BarInstance

    bars = [
        BarInstance(
            diameter_code="#5",
            figure=straight(5.80, hooks="both"),
            quantity=4,
            element_id="V-101",
            element_type="viga",
            level="Piso 1",
            source_ref="demo:longitudinal-inferior",
            notes="Inferiores",
        ),
        BarInstance(
            diameter_code="#4",
            figure=straight(5.80, hooks="both"),
            quantity=2,
            element_id="V-101",
            element_type="viga",
            level="Piso 1",
            source_ref="demo:longitudinal-superior",
            notes="Superiores",
        ),
        BarInstance(
            diameter_code="#3",
            figure=closed_stirrup(0.25, 0.40),
            quantity=32,
            element_id="V-101",
            element_type="viga",
            level="Piso 1",
            source_ref="demo:estribos",
            notes="@20cm",
        ),
        # Segunda viga idéntica → debe agruparse
        BarInstance(
            diameter_code="#5",
            figure=straight(5.80, hooks="both"),
            quantity=4,
            element_id="V-102",
            element_type="viga",
            level="Piso 1",
            source_ref="demo:longitudinal-inferior",
            notes="Inferiores",
        ),
        BarInstance(
            diameter_code="#4",
            figure=straight(5.80, hooks="both"),
            quantity=2,
            element_id="V-102",
            element_type="viga",
            level="Piso 1",
            source_ref="demo:longitudinal-superior",
            notes="Superiores",
        ),
        BarInstance(
            diameter_code="#3",
            figure=closed_stirrup(0.25, 0.40),
            quantity=32,
            element_id="V-102",
            element_type="viga",
            level="Piso 1",
            source_ref="demo:estribos",
            notes="@20cm",
        ),
    ]

    schedule = build_schedule(
        bars,
        project_name="Demo Vigas Piso 1",
        project_code="DEMO-001",
        building="Torre A",
        level_or_zone="Piso 1",
        prepared_by="despiece-engine",
    )

    out_dir.mkdir(parents=True, exist_ok=True)
    excel = out_dir / "demo_cartilla.xlsx"
    json_path = out_dir / "demo_cartilla.json"
    export_schedule_excel(schedule, excel)
    export_schedule_json(schedule, json_path)

    console.print("[bold green]Demo generada[/bold green]")
    console.print(f"  Marcas: {len(schedule.marks)}")
    console.print(f"  Barras: {schedule.total_bars}")
    console.print(f"  Peso:   {schedule.total_weight_kg} kg")
    console.print(f"  Excel:  {excel}")
    console.print(f"  JSON:   {json_path}")


def _print_schedule(schedule, title: str = "Cartilla") -> None:
    cartilla = Table(title=title)
    cartilla.add_column("Marca")
    cartilla.add_column("Ø")
    cartilla.add_column("Fig")
    cartilla.add_column("Corte (m)", justify="right")
    cartilla.add_column("Cant", justify="right")
    cartilla.add_column("Peso (kg)", justify="right")
    cartilla.add_column("Elementos")
    for row in schedule.rows():
        cartilla.add_row(
            row.mark,
            row.diameter,
            row.figure,
            f"{row.cut_length_m:.3f}",
            str(row.quantity),
            f"{row.total_weight_kg:.2f}",
            row.elements,
        )
    console.print(cartilla)
    console.print(
        f"[bold]Total barras:[/bold] {schedule.total_bars}  "
        f"[bold]Peso:[/bold] {schedule.total_weight_kg} kg  "
        f"[bold]Estado:[/bold] {schedule.status}"
    )


def _slug(name: str) -> str:
    return "".join(ch.lower() if ch.isalnum() else "_" for ch in name).strip("_") or "cartilla"


@app.command("resolver-geometria")
def resolver_geometria(
    cartilla: Path = typer.Argument(..., exists=True, help="JSON de cartilla BBS"),
    mark: str = typer.Option(..., "--mark", "-m", help="Marca con figura incompleta"),
    row: str = typer.Option(
        "",
        "--row",
        help="Fila (link_id) cuando la misma marca comercial está en más de una fila",
    ),
    reviewer: str = typer.Option(..., "--by", help="Ingeniero que resuelve"),
    reason: str = typer.Option(
        ...,
        "--reason",
        "-r",
        help="Motivo. Acepta la longitud de corte ya escrita; no inventa tramos",
    ),
    out: Path | None = typer.Option(None, "--out", "-o", help="JSON de salida"),
) -> None:
    """Acepta la longitud de corte de una figura 51 incompleta. No crea tramos C/D."""
    from despiece.models.review import ReviewValidationError
    from despiece.models.schedule import Schedule
    from despiece.validation.geometry_review import accept_cut_length

    try:
        schedule = Schedule.model_validate_json(cartilla.read_text(encoding="utf-8"))
        accept_cut_length(
            schedule, mark, reviewer=reviewer, reason=reason, row_id=row
        )
    except (ReviewValidationError, ValueError) as exc:
        _fail(exc)
    target = out or cartilla
    target.write_text(schedule.model_dump_json(indent=2), encoding="utf-8")
    console.print(
        f"[green]Resolución registrada[/green] {mark}: se acepta la longitud de corte "
        "de la cartilla. Los tramos que faltan no se inventan."
    )
    console.print(f"[green]Cartilla:[/green] {target}")


@app.command("corregir-geometria")
def corregir_geometria(
    cartilla: Path = typer.Argument(..., exists=True, help="JSON de cartilla BBS"),
    mark: str = typer.Option("", "--mark", "-m", help="Marca comercial de la fila"),
    row: str = typer.Option(
        "",
        "--row",
        help="Fila (link_id). Obligatorio si la marca comercial está repetida",
    ),
    reviewer: str = typer.Option(..., "--by", help="Responsable de la corrección"),
    reason: str = typer.Option(..., "--reason", "-r", help="Motivo de la corrección"),
    evidence: str = typer.Option(
        ...,
        "--evidence",
        "-e",
        help="Evidencia. No reescribe la geometría importada",
    ),
    out: Path | None = typer.Option(None, "--out", "-o", help="JSON de salida"),
) -> None:
    """Registra una corrección geométrica. La foto importada no se toca."""
    from despiece.models.review import ReviewValidationError
    from despiece.models.schedule import Schedule
    from despiece.validation.geometry_review import correct_geometry

    try:
        schedule = Schedule.model_validate_json(cartilla.read_text(encoding="utf-8"))
        correct_geometry(
            schedule,
            mark,
            reviewer=reviewer,
            reason=reason,
            evidence=evidence,
            row_id=row,
        )
    except (ReviewValidationError, ValueError) as exc:
        _fail(exc)
    target = out or cartilla
    target.write_text(schedule.model_dump_json(indent=2), encoding="utf-8")
    label = row or mark
    console.print(
        f"[green]Corrección registrada[/green] {label}. "
        "La geometría importada sigue en el registro de procedencia."
    )
    console.print(f"[green]Cartilla:[/green] {target}")


@app.command("aprobar-bbs")
def aprobar_bbs(
    cartilla: Path = typer.Argument(..., exists=True, help="JSON de cartilla importada"),
    reviewer: str = typer.Option(..., "--by", help="Ingeniero que aprueba"),
    out_dir: Path = typer.Option(Path("output"), "--out", "-o", help="Carpeta de salida"),
    acknowledge_warnings: bool = typer.Option(
        False,
        "--acknowledge-warnings",
        help="Reconoce WARNING ya revisados. No resuelve una figura incompleta",
    ),
) -> None:
    """Verifica y sella una cartilla IMPORTED_BBS. El plan de corte es otro comando."""
    from despiece.export.supplier import export_supplier_bundle
    from despiece.models.review import ReviewValidationError
    from despiece.models.schedule import Schedule
    from despiece.validation import mark_schedule_approved, verify_schedule
    from despiece.validation.artifacts import bind_approval_artifacts
    from despiece.validation.types import VerificationStatus

    try:
        schedule = Schedule.model_validate_json(cartilla.read_text(encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001
        _fail(exc)
    if (schedule.origin_type or "") != "IMPORTED_BBS":
        _fail(
            ReviewValidationError(
                "PROVENANCE_REQUIRED: aprobar-bbs solo sella una cartilla "
                "IMPORTED_BBS con procedencia firmada al importarla. "
                "Un documento sin ese registro no es un BBS histórico."
            )
        )
    report = verify_schedule(schedule, acknowledge_warnings=acknowledge_warnings)
    if report.status == VerificationStatus.BLOCKED or not report.approval_eligible:
        console.print(
            f"[red]No elegible[/red] status={report.status.value}. "
            "Una figura incompleta exige resolver-geometria; "
            "un WARNING, --acknowledge-warnings después de revisarlo."
        )
        raise typer.Exit(code=3 if report.status == VerificationStatus.REVIEW_REQUIRED else 2)
    try:
        sealed = mark_schedule_approved(
            schedule, reviewed_by=reviewer, verification=report
        )
    except ReviewValidationError as exc:
        _fail(exc)
    out_dir.mkdir(parents=True, exist_ok=True)
    stem = _slug(sealed.project_name or cartilla.stem)
    excel = out_dir / f"{stem}_aprobada.xlsx"
    json_path = out_dir / f"{stem}_aprobada.json"
    try:
        export_schedule_excel(sealed, excel)
        export_schedule_json(sealed, json_path)
        bundle = export_supplier_bundle(sealed, out_dir, stem=stem)
    except ReviewValidationError as exc:
        _fail(exc, code=2)
    bind_approval_artifacts(
        sealed,
        {
            "aprobada_xlsx": excel,
            "aprobada_json": json_path,
            "proveedor_xlsx": bundle["excel"],
            "proveedor_csv": bundle["csv"],
            "proveedor_json": bundle["json"],
        },
    )
    meta = out_dir / f"{stem}_aprobacion_meta.json"
    meta.write_text(sealed.model_dump_json(indent=2), encoding="utf-8")
    console.print(f"[bold green]Cartilla BBS aprobada[/bold green] {sealed.project_name}")
    console.print(f"[green]JSON:[/green] {json_path}")
    console.print(f"[green]Excel:[/green] {excel}")
    console.print(f"[green]Pedido:[/green] {bundle['excel']}")
    console.print("Siguiente: despiece plan-corte " + str(json_path))


def _exit_code(exc: BaseException) -> int:
    code = getattr(exc, "exit_code", None)
    if code is None:
        code = getattr(exc, "code", None)
    if isinstance(code, int):
        return code
    return 1


def main() -> None:
    """Punto de entrada. Los errores de uso no imprimen una traza.

    typer.Exit que escapa de app() no se vuelve a lanzar: eso imprimía
    una traza que terminaba en typer.exceptions.Exit.
    """
    try:
        app()
    except (typer.Exit, SystemExit) as exc:
        raise SystemExit(_exit_code(exc)) from None
    except Exception as exc:  # noqa: BLE001
        console.print(f"[red]{exc.__class__.__name__}:[/red] {exc}")
        raise SystemExit(1) from None


if __name__ == "__main__":
    main()
