"""API + UI web para el motor de despiece."""

from __future__ import annotations

from datetime import UTC, datetime
from html import escape as html_escape
from pathlib import Path

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from despiece import __version__
from despiece.export.excel import export_schedule_excel
from despiece.export.json_export import export_schedule_json
from despiece.export.supplier import export_supplier_bundle
from despiece.intelligence.pipeline import (
    ScheduleBuildError,
    interpret_file,
    schedule_from_interpretation,
)
from despiece.models.bar import BarInstance
from despiece.models.reconciliation import SpecCorrection, SpecExclusion
from despiece.models.review import (
    DecisionStatus,
    ReviewValidationError,
    apply_review,
    session_from_interpretation,
    validate_decision,
)
from despiece.review.io import save_interpretation, save_review
from despiece.visualization.versions import record_version
from despiece.web.session_store import SessionStore

WEB_DIR = Path(__file__).resolve().parent
STATIC_DIR = WEB_DIR / "static"
TEMPLATES_DIR = WEB_DIR / "templates"

store = SessionStore()

app = FastAPI(
    title="Despiece",
    description="Despiece asistido de acero de refuerzo",
    version=__version__,
)

app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


class DecisionUpdate(BaseModel):
    proposal_id: str
    element_id: str = ""
    status: DecisionStatus
    reviewer_note: str = ""
    # None = no tocar el valor ya persistido (p. ej. tras accept-all)
    acknowledge_assumptions: bool | None = None
    bars_override: list[BarInstance] | None = None
    corrections: list[SpecCorrection] | None = None
    exclusions: list[SpecExclusion] | None = None


class ReviewPayload(BaseModel):
    reviewed_by: str = ""
    decisions: list[DecisionUpdate] = Field(default_factory=list)


@app.get("/", response_class=HTMLResponse)
def index() -> HTMLResponse:
    html = (TEMPLATES_DIR / "index.html").read_text(encoding="utf-8")
    return HTMLResponse(html)


@app.get("/view", response_class=HTMLResponse)
def view_page() -> HTMLResponse:
    """UI del visualizador CAD ↔ cartilla (Fase 2)."""
    html = (TEMPLATES_DIR / "view.html").read_text(encoding="utf-8")
    return HTMLResponse(html)


def _corte_page(banner: str, summary: str, svg: str, *, status_code: int = 200) -> HTMLResponse:
    html = (TEMPLATES_DIR / "corte.html").read_text(encoding="utf-8")
    page = (
        html.replace("__BANNER__", banner)
        .replace("__SUMMARY__", summary)
        .replace("__SVG__", svg)
    )
    return HTMLResponse(page, status_code=status_code)


@app.get("/corte", response_class=HTMLResponse)
def corte_page(session: str = "") -> HTMLResponse:
    """Gráfico del plan guardado en la sesión. No ejecuta el optimizador."""
    from despiece.visualization.api import fabrication_notice
    from despiece.visualization.cut_plan_svg import render_plan_svg
    from despiece.visualization.session_plan import load_verified_plan

    if not session.strip():
        return _corte_page(
            "Falta la sesión",
            "",
            "<p>Abra el plan desde la estación del proyecto. "
            "El gráfico no lee archivos fijos de otra corrida.</p>",
            status_code=400,
        )
    try:
        work = store.load(session.strip())
    except KeyError as exc:
        raise HTTPException(404, "Sesión no encontrada") from exc

    schedule = work.approved_schedule or work.schedule
    loaded = load_verified_plan(work.dir(), work.files, schedule)
    if loaded.state == "none":
        state = schedule.status if schedule is not None else "sin cartilla"
        return _corte_page(
            "Esta sesión no tiene plan de corte",
            "",
            "<p>Estado de la cartilla: "
            f"{state}. El gráfico solo muestra el JSON guardado en la sesión "
            "después de plan-corte. No lo sustituye por un plan de otra carpeta.</p>",
        )

    # Mismo control que la descarga: cartilla approved con sello vigente y
    # huella SHA-256 del JSON. Un plan alterado o huérfano no se dibuja.
    if loaded.state == "no_schedule":
        return _corte_page(
            "Plan bloqueado",
            "",
            f"<p>{html_escape(loaded.message)}</p>",
            status_code=400,
        )
    if loaded.state == "blocked":
        return _corte_page(
            "Plan bloqueado: integridad no verificada",
            "",
            f"<p>{html_escape(loaded.message)}</p>",
            status_code=400,
        )
    plan = loaded.plan
    notice = fabrication_notice(schedule)
    banner = (
        f"{notice['title']} — {notice['detail']}"
        if notice
        else "Plan guardado en esta sesión, con sello y huella verificados. "
        "No se volvió a ejecutar el optimizador."
    )
    waste = plan.waste
    bars = sum(item.bars_used for item in plan.per_diameter)
    summary = (
        f"<div><span>Aprovechamiento</span><strong>{waste.utilization_pct:.2f} %</strong></div>"
        f"<div><span>Útil</span><strong>{waste.useful_kg:.3f} kg</strong></div>"
        f"<div><span>Scrap</span><strong>{waste.scrap_kg:.3f} kg</strong></div>"
        f"<div><span>Varillas</span><strong>{bars}</strong></div>"
    )
    return _corte_page(banner, summary, render_plan_svg(plan))


@app.get("/api/health")
def health() -> dict:
    return {"ok": True, "version": __version__}


@app.post("/api/sessions")
async def create_session(
    file: UploadFile = File(...),
    project_name: str = Form(""),
) -> dict:
    filename = file.filename or "plano.dxf"
    suffix = Path(filename).suffix.lower()
    if suffix not in {".dxf", ".dwg"}:
        raise HTTPException(400, "Suba un archivo DXF (recomendado) o DWG.")

    name = project_name.strip() or Path(filename).stem
    session = store.create(project_name=name, source_filename=filename)
    dest = session.dir() / f"source{suffix}"
    content = await file.read()
    dest.write_bytes(content)
    session.drawing_path = str(dest)

    try:
        _drawing, result = interpret_file(dest, project_name=name)
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(400, f"No se pudo interpretar el plano: {exc}") from exc

    try:
        schedule = schedule_from_interpretation(
            result, prepared_by="despiece-web", source_file=str(dest)
        )
        from despiece.validation.origin import stamp_session

        stamp_session(schedule, session.id)
    except ScheduleBuildError as exc:
        raise HTTPException(
            status_code=400,
            detail={
                "code": "INTERPRETATION_REQUIRES_CORRECTION",
                "message": str(exc),
                "element_id": exc.element_id,
                "source_text": exc.source_text,
                "diameter_code": exc.diameter_code,
            },
        ) from exc
    review = session_from_interpretation(
        result,
        interpretation_path=str(session.dir() / "interpretacion.json"),
    )

    interp_path = save_interpretation(result, session.dir() / "interpretacion.json")
    review_path = save_review(review, session.dir() / "revision.json")
    excel_path = export_schedule_excel(schedule, session.dir() / "propuesta.xlsx")
    json_path = export_schedule_json(schedule, session.dir() / "propuesta.json")

    session.interpretation = result
    session.review = review
    session.schedule = schedule
    record_version(session, schedule, "importada")
    session.files = {
        "interpretacion": str(interp_path),
        "revision": str(review_path),
        "propuesta_xlsx": str(excel_path),
        "propuesta_json": str(json_path),
    }
    store.save(session)
    return _session_payload(session)


_BBS_SUFFIXES = {".sdi", ".xls", ".xlsx", ".csv", ".json"}


@app.post("/api/sessions/import-bbs")
async def import_bbs_session(
    file: UploadFile = File(...),
    project_name: str = Form(""),
) -> dict:
    """Carga una cartilla SDI, Excel, CSV o JSON en una sesión. Origen IMPORTED_BBS."""
    from despiece.bbs.convert import load_bbs_rows, schedule_from_rows

    filename = Path(file.filename or "cartilla.sdi").name
    suffix = Path(filename).suffix.lower()
    if suffix not in _BBS_SUFFIXES:
        raise HTTPException(
            400,
            "Suba una cartilla .sdi, .xls, .xlsx, .csv o .json.",
        )
    name = project_name.strip() or Path(filename).stem
    session = store.create(project_name=name, source_filename=filename)
    dest = session.dir() / f"source{suffix}"
    dest.write_bytes(await file.read())
    try:
        rows = load_bbs_rows(dest)
        schedule = schedule_from_rows(
            rows,
            project_name=name,
            project_code=Path(filename).stem,
            source_file=dest,
        )
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    from despiece.validation.origin import stamp_session

    stamp_session(schedule, session.id)
    json_path = export_schedule_json(schedule, session.dir() / "propuesta.json")
    excel_path = export_schedule_excel(schedule, session.dir() / "propuesta.xlsx")
    session.schedule = schedule
    record_version(session, schedule, "bbs_importada")
    session.files = {
        "propuesta_json": str(json_path),
        "propuesta_xlsx": str(excel_path),
        "bbs_source": str(dest),
    }
    store.save(session)
    return _session_payload(session)


class GeometryResolutionPayload(BaseModel):
    mark: str = ""
    row_id: str = ""
    reviewer: str
    reason: str


class GeometryCorrectionPayload(BaseModel):
    mark: str = ""
    row_id: str = ""
    reviewer: str
    reason: str
    evidence: str


@app.post("/api/sessions/{session_id}/resolve-geometry")
def resolve_geometry(session_id: str, payload: GeometryResolutionPayload) -> dict:
    """El ingeniero acepta la longitud de corte ya escrita. No inventa tramos."""
    from despiece.validation.geometry_review import accept_cut_length

    try:
        session = store.load(session_id)
    except KeyError as exc:
        raise HTTPException(404, "Sesión no encontrada") from exc
    schedule = session.schedule
    if schedule is None:
        raise HTTPException(400, "La sesión no tiene cartilla.")
    if session.approved_schedule is not None:
        raise HTTPException(400, "La cartilla aprobada no se modifica. Abra un borrador.")
    try:
        accept_cut_length(
            schedule,
            payload.mark,
            reviewer=payload.reviewer,
            reason=payload.reason,
            row_id=payload.row_id,
        )
    except ReviewValidationError as exc:
        raise HTTPException(400, str(exc)) from exc
    json_path = export_schedule_json(schedule, session.dir() / "propuesta.json")
    session.files["propuesta_json"] = str(json_path)
    session.schedule = schedule
    store.save(session)
    return _session_payload(session)


@app.post("/api/sessions/{session_id}/correct-geometry")
def correct_geometry_session(session_id: str, payload: GeometryCorrectionPayload) -> dict:
    """Registra una corrección geométrica. No reescribe la foto importada."""
    from despiece.validation.geometry_review import correct_geometry

    try:
        session = store.load(session_id)
    except KeyError as exc:
        raise HTTPException(404, "Sesión no encontrada") from exc
    schedule = session.schedule
    if schedule is None:
        raise HTTPException(400, "La sesión no tiene cartilla.")
    if session.approved_schedule is not None:
        raise HTTPException(400, "La cartilla aprobada no se modifica. Abra un borrador.")
    try:
        correct_geometry(
            schedule,
            payload.mark,
            reviewer=payload.reviewer,
            reason=payload.reason,
            evidence=payload.evidence,
            row_id=payload.row_id,
        )
    except ReviewValidationError as exc:
        raise HTTPException(400, str(exc)) from exc
    json_path = export_schedule_json(schedule, session.dir() / "propuesta.json")
    session.files["propuesta_json"] = str(json_path)
    session.schedule = schedule
    store.save(session)
    return _session_payload(session)


@app.post("/api/sessions/{session_id}/approve-bbs")
def approve_bbs_session(
    session_id: str,
    reviewed_by: str = Form(...),
    acknowledge_warnings: str = Form(""),
) -> dict:
    """Sella una cartilla importada. Las mismas reglas que la llamada directa."""
    from despiece.export.supplier import export_supplier_bundle
    from despiece.validation import mark_schedule_approved, verify_schedule
    from despiece.validation.artifacts import bind_approval_artifacts
    from despiece.validation.types import VerificationStatus

    try:
        session = store.load(session_id)
    except KeyError as exc:
        raise HTTPException(404, "Sesión no encontrada") from exc
    schedule = session.schedule
    if schedule is None:
        raise HTTPException(400, "La sesión no tiene cartilla.")
    if (schedule.origin_type or "") != "IMPORTED_BBS":
        raise HTTPException(
            400,
            "PROVENANCE_REQUIRED: solo se sella aquí una cartilla IMPORTED_BBS "
            "con procedencia firmada al importarla.",
        )
    ack = acknowledge_warnings.strip().lower() in {"1", "true", "yes", "on"}
    verification = verify_schedule(schedule, acknowledge_warnings=ack)
    if not verification.approval_eligible:
        code = (
            409
            if verification.status == VerificationStatus.REVIEW_REQUIRED
            else 400
        )
        raise HTTPException(
            code,
            {
                "code": verification.status.value,
                "message": (
                    "La cartilla no es elegible. Una figura incompleta exige "
                    "resolución explícita; un WARNING exige reconocimiento."
                ),
                "summary": verification.summary,
            },
        )
    try:
        sealed = mark_schedule_approved(
            schedule, reviewed_by=reviewed_by, verification=verification
        )
    except ReviewValidationError as exc:
        raise HTTPException(400, str(exc)) from exc
    excel = export_schedule_excel(sealed, session.dir() / "aprobada.xlsx")
    json_path = export_schedule_json(sealed, session.dir() / "aprobada.json")
    try:
        bundle = export_supplier_bundle(sealed, session.dir(), stem="pedido")
    except ReviewValidationError as exc:
        raise HTTPException(400, str(exc)) from exc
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
    meta = session.dir() / "aprobacion_meta.json"
    meta.write_text(sealed.model_dump_json(indent=2), encoding="utf-8")
    session.approved_schedule = sealed
    session.files.update(
        {
            "aprobada_xlsx": str(excel),
            "aprobada_json": str(json_path),
            "proveedor_xlsx": str(bundle["excel"]),
            "proveedor_csv": str(bundle["csv"]),
            "proveedor_json": str(bundle["json"]),
            "aprobacion_meta": str(meta),
        }
    )
    store.save(session)
    return _session_payload(session)


@app.get("/api/sessions/{session_id}")
def get_session(session_id: str) -> dict:
    try:
        session = store.load(session_id)
    except KeyError as exc:
        raise HTTPException(404, "Sesión no encontrada") from exc
    return _session_payload(session)


@app.put("/api/sessions/{session_id}/review")
def update_review(session_id: str, payload: ReviewPayload) -> dict:
    try:
        session = store.load(session_id)
    except KeyError as exc:
        raise HTTPException(404, "Sesión no encontrada") from exc
    if not session.review or not session.interpretation:
        raise HTTPException(400, "La sesión no tiene interpretación")

    if session.review.identity_status != "resolved":
        raise HTTPException(
            409,
            detail={
                "code": "IDENTITY_UNRESOLVED",
                "message": " ".join(session.review.identity_notes),
                "identity_status": session.review.identity_status,
            },
        )
    by_decision = {d.proposal_id: d for d in session.review.decisions}
    by_proposal = {p.proposal_id: p for p in session.interpretation.proposals}
    errors: list[str] = []
    for item in payload.decisions:
        if not item.proposal_id.strip():
            errors.append("Falta proposal_id. La revisión no usa solo element_id.")
            continue
        decision = by_decision.get(item.proposal_id)
        if decision is None:
            errors.append(f"proposal_id desconocido: {item.proposal_id}.")
            continue
        decision.status = item.status
        decision.reviewer_note = item.reviewer_note
        if item.acknowledge_assumptions is not None:
            decision.acknowledge_assumptions = item.acknowledge_assumptions
        elif item.status != DecisionStatus.ACCEPTED:
            decision.acknowledge_assumptions = False
        if item.bars_override is not None:
            decision.bars_override = item.bars_override
        if item.corrections is not None:
            decision.corrections = item.corrections
        if item.exclusions is not None:
            decision.exclusions = item.exclusions
        proposal = by_proposal.get(item.proposal_id)
        if proposal:
            errors.extend(validate_decision(proposal, decision))

    if errors:
        raise HTTPException(400, detail="; ".join(errors))

    if payload.reviewed_by:
        session.review.reviewed_by = payload.reviewed_by

    save_review(session.review, session.dir() / "revision.json")
    store.save(session)
    return _session_payload(session)


@app.post("/api/sessions/{session_id}/accept-all")
def accept_all(
    session_id: str,
    acknowledge_assumptions: bool = False,
) -> dict:
    """
    Acepta elementos pendientes.

    Por defecto NO acepta propuestas con supuestos/faltantes (needs_review).
    Pase acknowledge_assumptions=true solo si el ingeniero confirma explícitamente
    esos supuestos.
    """
    try:
        session = store.load(session_id)
    except KeyError as exc:
        raise HTTPException(404, "Sesión no encontrada") from exc
    if not session.review or not session.interpretation:
        raise HTTPException(400, "Sin revisión")

    if session.review.identity_status != "resolved":
        raise HTTPException(
            409,
            detail={
                "code": "IDENTITY_UNRESOLVED",
                "message": " ".join(session.review.identity_notes),
                "identity_status": session.review.identity_status,
            },
        )
    by_id = {p.proposal_id: p for p in session.interpretation.proposals}
    skipped: list[str] = []
    for decision in session.review.decisions:
        if decision.status != DecisionStatus.PENDING:
            continue
        proposal = by_id.get(decision.proposal_id)
        if proposal is None:
            skipped.append(decision.proposal_id or decision.element_id)
            continue
        if proposal.needs_review and not acknowledge_assumptions:
            skipped.append(decision.proposal_id)
            continue
        decision.status = DecisionStatus.ACCEPTED
        if proposal.needs_review:
            decision.acknowledge_assumptions = True
    save_review(session.review, session.dir() / "revision.json")
    store.save(session)
    payload = _session_payload(session)
    payload["accept_all_skipped"] = skipped
    payload["acknowledge_assumptions"] = acknowledge_assumptions
    return payload


@app.post("/api/sessions/{session_id}/apply")
def apply_session_review(
    session_id: str,
    reviewed_by: str = Form(""),
    acknowledge_warnings: bool = Form(False),
) -> dict:
    from despiece.models.review import ReviewValidationError as GateError
    from despiece.validation import mark_schedule_approved, verify_schedule
    from despiece.validation.approval_seal import require_approval_secret
    from despiece.validation.engine import validate_reviewer_identity

    # Fallo de configuración antes que 409 de verificación (no ocultar secreto faltante)
    try:
        require_approval_secret()
    except GateError as exc:
        raise HTTPException(400, detail=str(exc)) from exc

    try:
        session = store.load(session_id)
    except KeyError as exc:
        raise HTTPException(404, "Sesión no encontrada") from exc
    if not session.review or not session.interpretation:
        raise HTTPException(400, "Sesión incompleta")

    if reviewed_by:
        session.review.reviewed_by = reviewed_by
    session.review.reviewed_at = datetime.now(UTC)

    try:
        approved = apply_review(session.interpretation, session.review)
    except ReviewValidationError as exc:
        raise HTTPException(400, detail=str(exc)) from exc

    try:
        reviewer = validate_reviewer_identity(session.review.reviewed_by or "")
    except GateError as exc:
        raise HTTPException(400, detail=str(exc)) from exc

    from despiece.validation.reconciliation import (
        ReconciliationBlocked,
        commit_reconciliation,
        reconcile,
    )

    report = reconcile(session.interpretation, approved, session.review)
    draft = schedule_from_interpretation(
        approved,
        prepared_by=reviewer,
        status="draft",
        source_file=session.drawing_path or None,
    )
    from despiece.validation.origin import stamp_session

    stamp_session(draft, session.id)
    commit_reconciliation(draft, report, session.interpretation)
    verification = verify_schedule(draft, acknowledge_warnings=acknowledge_warnings)
    if not report.approvable:
        session.schedule = draft
        report_path = session.dir() / "conciliacion.json"
        report_path.write_text(report.model_dump_json(indent=2), encoding="utf-8")
        session.files["conciliacion"] = str(report_path)
        store.save(session)
        raise HTTPException(409, detail=ReconciliationBlocked(report).detail())
    if not verification.approval_eligible:
        warn_checks = [
            {"code": c.code, "title": c.title, "message": c.message}
            for c in verification.checks
            if str(c.severity) == "warning" or getattr(c.severity, "value", None) == "warning"
        ]
        blocked = [
            {"code": c.code, "title": c.title, "message": c.message}
            for c in verification.checks
            if str(c.severity) == "blocked" or getattr(c.severity, "value", None) == "blocked"
        ]
        raise HTTPException(
            409,
            detail={
                "message": (
                    "Verificación no elegible para aprobación. "
                    "Reconozca WARNING explícitamente o resuelva BLOCKED."
                ),
                "status": verification.status.value
                if hasattr(verification.status, "value")
                else verification.status,
                "summary": verification.summary,
                "warnings": warn_checks,
                "blocked": blocked,
                "requires_acknowledge_warnings": bool(warn_checks)
                and not blocked
                and not acknowledge_warnings,
            },
        )
    try:
        schedule = mark_schedule_approved(
            draft,
            reviewed_by=reviewer,
            verification=verification,
            reconciliation=report,
            interpretation=session.interpretation,
            review=session.review,
            approved=approved,
        )
    except ReconciliationBlocked as exc:
        session.schedule = draft
        store.save(session)
        raise HTTPException(409, detail=exc.detail()) from exc
    except GateError as exc:
        text = str(exc)
        if text.startswith("RECONCILIATION_"):
            raise HTTPException(
                409,
                detail={
                    "code": "RECONCILIATION_TAMPERED",
                    "message": text,
                    "pending_specs": [],
                    "requires_acknowledge_warnings": False,
                },
            ) from exc
        raise HTTPException(400, detail=text) from exc
    session.approved_schedule = schedule
    verify_path = session.dir() / "verificacion_aprobacion.json"
    verify_path.write_text(verification.model_dump_json(indent=2), encoding="utf-8")
    session.files["verificacion_aprobacion"] = str(verify_path)

    try:
        excel = export_schedule_excel(schedule, session.dir() / "aprobada.xlsx")
        json_path = export_schedule_json(schedule, session.dir() / "aprobada.json")
        bundle = export_supplier_bundle(
            schedule,
            session.dir(),
            stem="pedido",
            supplier_name=schedule.supplier,
        )
    except GateError as exc:
        raise HTTPException(400, detail=f"Exportación de aprobada bloqueada: {exc}") from exc

    from despiece.validation.artifacts import bind_approval_artifacts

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
    session.approved_schedule = schedule
    record_version(session, schedule, "aprobada")

    save_interpretation(approved, session.dir() / "aprobada_interpretacion.json")

    session.files.update(
        {
            "aprobada_xlsx": str(excel),
            "aprobada_json": str(json_path),
            "proveedor_xlsx": str(bundle["excel"]),
            "proveedor_csv": str(bundle["csv"]),
            "proveedor_json": str(bundle["json"]),
        }
    )
    save_review(session.review, session.dir() / "revision.json")
    store.save(session)
    return _session_payload(session)


@app.post("/api/sessions/{session_id}/verificar")
def verificar_session(session_id: str) -> dict:
    """Verificar cartilla: informe PASS / WARNING / BLOCKED (núcleo de validación)."""
    from despiece.validation import verify_schedule

    try:
        session = store.load(session_id)
    except KeyError as exc:
        raise HTTPException(404, "Sesión no encontrada") from exc

    schedule = session.approved_schedule or session.schedule
    if schedule is None:
        raise HTTPException(400, "No hay cartilla para verificar")
    # No informar sobre una «aprobada» alterada como si el sello siguiera vigente
    _assert_schedule_integrity(schedule)

    report = verify_schedule(schedule)
    report_path = session.dir() / "verificacion.json"
    report_path.write_text(
        report.model_dump_json(indent=2),
        encoding="utf-8",
    )
    session.files["verificacion"] = str(report_path)
    store.save(session)
    payload = _session_payload(session)
    payload["verification"] = report.model_dump(mode="json")
    return payload


@app.post("/api/sessions/{session_id}/plan-corte")
def plan_corte_session(session_id: str) -> dict:
    """Plan de corte solo si la sesión tiene cartilla approved con hash vigente."""
    from despiece.optimization.constraints import PlantProfile
    from despiece.optimization.plan import PlanRejected, build_cut_plan
    from despiece.optimization.plan_export import export_plan_bundle

    try:
        session = store.load(session_id)
    except KeyError as exc:
        raise HTTPException(404, "Sesión no encontrada") from exc

    schedule = session.approved_schedule
    if schedule is None:
        raise HTTPException(409, detail="No hay cartilla aprobada para plan de corte")
    _assert_schedule_integrity(schedule)

    try:
        plan = build_cut_plan(schedule, PlantProfile())
    except PlanRejected as exc:
        status = 409 if exc.exit_code == 2 else 422
        raise HTTPException(status, detail=str(exc)) from exc

    from despiece.validation.artifacts import bind_approval_artifacts

    files = export_plan_bundle(plan, session.dir(), stem="Plan_de_Corte")
    bound = {f"plan_corte_{kind}": path for kind, path in files.items()}
    session.files.update({key: str(path) for key, path in bound.items()})
    bind_approval_artifacts(schedule, bound, merge=True)
    session.approved_schedule = schedule
    store.save(session)
    payload = _session_payload(session)
    payload["cut_plan"] = plan.model_dump(mode="json")
    return payload


@app.get("/api/sessions/{session_id}/download/{kind}")
def download(session_id: str, kind: str):
    from despiece.models.review import ReviewValidationError
    from despiece.validation.artifacts import (
        APPROVED_DOWNLOAD_KEYS,
        assert_approval_artifact_file,
    )

    try:
        session = store.load(session_id)
    except KeyError as exc:
        raise HTTPException(404, "Sesión no encontrada") from exc

    mapping = {
        "propuesta": "propuesta_xlsx",
        "aprobada": "aprobada_xlsx",
        "proveedor": "proveedor_xlsx",
        "proveedor-csv": "proveedor_csv",
        "proveedor-json": "proveedor_json",
        "plan-corte": "plan_corte_excel",
        "plan-corte-pdf": "plan_corte_pdf",
        "plan-corte-csv": "plan_corte_csv",
        "plan-corte-json": "plan_corte_json",
    }
    key = mapping.get(kind)
    if not key or key not in session.files:
        raise HTTPException(404, "Archivo no disponible aún")
    path = Path(session.files[key])
    if not path.exists():
        raise HTTPException(404, "Archivo faltante")

    if key in APPROVED_DOWNLOAD_KEYS:
        schedule = session.approved_schedule or session.schedule
        if schedule is None:
            raise HTTPException(400, "No hay cartilla para validar la descarga")
        try:
            assert_approval_artifact_file(schedule, file_key=key, path=path)
        except ReviewValidationError as exc:
            raise HTTPException(
                400,
                detail=(
                    "Descarga de artefacto aprobado bloqueada: "
                    f"integridad inválida. {exc}"
                ),
            ) from exc

    return FileResponse(path, filename=path.name)


class SelectionPayload(BaseModel):
    mark: str | None = None  # link_id o marca comercial
    handle: str | None = None
    x: float | None = None
    y: float | None = None


def _assert_schedule_integrity(schedule) -> None:
    """Si status=approved, exige sello HMAC vigente (cualquier ruta de lectura)."""
    from despiece.models.review import ReviewValidationError
    from despiece.validation.approval_seal import assert_approved_export_integrity

    if schedule is None:
        return
    if (schedule.status or "").strip().lower() != "approved":
        return
    try:
        assert_approved_export_integrity(schedule)
    except ReviewValidationError as exc:
        raise HTTPException(
            400,
            detail=(
                "Cartilla marcada approved con evidencia inválida o alterada. "
                f"No se presenta como aprobada. {exc}"
            ),
        ) from exc


def _viewer_schedule(session):
    """
    Cartilla para el viewer. Si está approved, exige sello HMAC vigente
    (misma garantía que export); si no, no se presenta como aprobada.
    """
    schedule = session.approved_schedule or session.schedule
    if schedule is None:
        raise HTTPException(400, "La sesión no tiene cartilla")
    _assert_schedule_integrity(schedule)
    return schedule


@app.get("/api/sessions/{session_id}/view-model")
def get_view_model(
    session_id: str,
    mark: str | None = None,
    handle: str | None = None,
    x: float | None = None,
    y: float | None = None,
    layers: str | None = None,
    include_svg: bool = True,
) -> dict:
    """View-model CAD ↔ cartilla (`schema_version: 1`)."""
    from despiece.visualization.api import build_view_model

    try:
        session = store.load(session_id)
    except KeyError as exc:
        raise HTTPException(404, "Sesión no encontrada") from exc

    schedule = _viewer_schedule(session)
    drawing = _load_session_drawing(session)
    verification = _load_session_verification(session)
    xy = (x, y) if x is not None and y is not None else None
    # El plan solo se lee cuando hay una marca seleccionada: la traza lo necesita.
    plan_load = None
    if mark or handle or xy is not None:
        from despiece.visualization.session_plan import load_verified_plan

        plan_load = load_verified_plan(session.dir(), session.files, schedule)
    layer_overrides = None
    if layers is not None:
        # CSV de capas visibles; vacío = ninguna. Omitir param = sin override.
        wanted = {n.strip() for n in layers.split(",") if n.strip()}
        if drawing is not None:
            names = {L.name for L in drawing.layers} | {
                e.layer for e in drawing.entities
            }
            layer_overrides = {name: name in wanted for name in names}
    return build_view_model(
        drawing,
        schedule,
        verification=verification,
        review=session.review,
        mark=mark,
        handle=handle,
        xy=xy,
        layer_overrides=layer_overrides,
        include_svg=include_svg,
        plan_load=plan_load,
        versions=session.versions,
    )


@app.post("/api/sessions/{session_id}/selection")
def post_selection(session_id: str, payload: SelectionPayload) -> dict:
    """Echo de selección mark/handle/xy (stateless) + highlight."""
    from despiece.visualization.linking.index import build_link_index
    from despiece.visualization.overlays.highlight import highlight_payload
    from despiece.visualization.schedule_viewer.detail_panel import mark_detail
    from despiece.visualization.selection.sync import apply_selection

    try:
        session = store.load(session_id)
    except KeyError as exc:
        raise HTTPException(404, "Sesión no encontrada") from exc

    schedule = _viewer_schedule(session)
    drawing = _load_session_drawing(session)
    link_index = build_link_index(schedule, drawing)
    xy = (
        (payload.x, payload.y)
        if payload.x is not None and payload.y is not None
        else None
    )
    selection = apply_selection(
        link_index,
        mark=payload.mark,
        handle=payload.handle,
        xy=xy,
    )
    detail_key = selection.link_id or selection.mark
    return {
        "schema_version": 1,
        "selection": selection.to_dict(),
        "highlight": highlight_payload(link_index, selection),
        "detail": mark_detail(schedule, detail_key, link_index),
        "read_only": (schedule.status or "").lower() == "approved",
    }


@app.post("/api/sessions/{session_id}/draft-revision")
def create_session_draft_revision(session_id: str) -> dict:
    """Clona cartilla aprobada a borrador (limpia huellas / approval_seal)."""
    from despiece.visualization.read_only_guard.policy import (
        create_draft_revision,
        is_read_only,
    )

    try:
        session = store.load(session_id)
    except KeyError as exc:
        raise HTTPException(404, "Sesión no encontrada") from exc

    # Exige integridad: no clonar una «aprobada» alterada
    source = _viewer_schedule(session)
    if not is_read_only(source):
        raise HTTPException(400, "Solo aplica a cartillas approved")

    draft = create_draft_revision(source)
    session.schedule = draft
    session.approved_schedule = None
    record_version(session, draft, "borrador_desde_aprobada")
    draft_path = export_schedule_json(draft, session.dir() / "borrador.json")
    session.files["borrador_json"] = str(draft_path)
    store.save(session)
    payload = _session_payload(session)
    payload["draft_created"] = True
    return payload


def _load_session_drawing(session):
    from despiece.cad.importer import import_drawing
    from despiece.models.drawing import DrawingSnapshot

    cached = session.files.get("drawing_json")
    if cached and Path(cached).exists():
        return DrawingSnapshot.model_validate_json(
            Path(cached).read_text(encoding="utf-8")
        )
    if session.drawing_path and Path(session.drawing_path).exists():
        return import_drawing(session.drawing_path)
    return None


def _load_session_verification(session) -> dict | None:
    for key in ("verificacion", "verificacion_aprobacion"):
        path_s = session.files.get(key)
        if not path_s:
            continue
        path = Path(path_s)
        if path.exists():
            import json

            return json.loads(path.read_text(encoding="utf-8"))
    return None


def _geometry_reviews(schedule) -> list[dict]:
    if schedule is None:
        return []
    from despiece.validation.geometry_review import pending_geometry_marks

    pending = set(pending_geometry_marks(schedule))
    return [
        {
            "mark": mark.mark,
            "notes": mark.notes,
            "cut_length_m": mark.cut_length_m,
        }
        for mark in schedule.marks
        if mark.mark in pending
    ]


def _session_payload(session) -> dict:
    interpretation = session.interpretation
    review = session.review
    schedule = session.approved_schedule or session.schedule
    # Toda ruta que exponga status/cartilla debe verificar el sello si approved
    _assert_schedule_integrity(schedule)

    proposals = []
    decisions = {d.proposal_id: d for d in (review.decisions if review else []) if d.proposal_id}
    if interpretation:
        for p in interpretation.proposals:
            decision = decisions.get(p.proposal_id)
            proposals.append(
                {
                    "proposal_id": p.proposal_id,
                    "element_id": p.element_id,
                    "source_handles": list(p.source_handles),
                    "location": p.location.model_dump(mode="json"),
                    "source_context": p.source_context.model_dump(mode="json"),
                    "element_type": p.element_type,
                    "confidence": p.confidence.value
                    if hasattr(p.confidence, "value")
                    else p.confidence,
                    "source_text": p.source_text,
                    "needs_review": p.needs_review,
                    "assumptions": list(p.assumptions),
                    "warnings": [w.model_dump(mode="json") for w in p.warnings],
                    "bar_count": sum(b.quantity for b in p.bars),
                    "status": decision.status.value if decision else "pending",
                    "reviewer_note": decision.reviewer_note if decision else "",
                    "acknowledge_assumptions": bool(
                        decision.acknowledge_assumptions if decision else False
                    ),
                }
            )

    rows = []
    totals = {"bars": 0, "weight_kg": 0.0, "status": "draft"}
    if schedule:
        rows = [r.model_dump(mode="json") for r in schedule.rows()]
        totals = {
            "bars": schedule.total_bars,
            "weight_kg": schedule.total_weight_kg,
            "status": schedule.status,
        }

    return {
        "id": session.id,
        "project_name": session.project_name,
        "source_filename": session.source_filename,
        "created_at": session.created_at,
        "proposals": proposals,
        "review_summary": review.summary() if review else None,
        "cartilla_rows": rows,
        "totals": totals,
        "files": {
            k: Path(v).name
            for k, v in session.files.items()
            if Path(v).exists()
        },
        "has_approved": session.approved_schedule is not None
        and (schedule is not None)
        and (schedule.status or "").strip().lower() == "approved",
        "origin_type": schedule.origin_type if schedule else "",
        "geometry_reviews": _geometry_reviews(schedule),
        "identity_status": review.identity_status if review else "resolved",
        "identity_notes": list(review.identity_notes) if review else [],
    }


def create_app() -> FastAPI:
    return app
