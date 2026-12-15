"""Orquestador: Verificar cartilla — informe de auditoría."""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime
from typing import Any

from pydantic import BaseModel, Field

from despiece import __version__
from despiece.bbs.convert import schedule_from_rows
from despiece.bbs.rows import BbsRow
from despiece.models.proposal import InterpretationResult
from despiece.models.reconciliation import ReconciliationReport
from despiece.models.review import ReviewSession
from despiece.models.schedule import Schedule
from despiece.validation.dimensions import check_dimensions
from despiece.validation.geometry import check_geometry
from despiece.validation.marks import check_marks_and_elements
from despiece.validation.provenance import check_provenance
from despiece.validation.quantities import check_quantities
from despiece.validation.types import (
    CheckResult,
    CheckSeverity,
    ValidationProfile,
    VerificationStatus,
)
from despiece.validation.weights import check_weights


class VerificationReport(BaseModel):
    """Resultado de «Verificar cartilla»: qué se pudo verificar y qué falta."""

    project_name: str = ""
    verified_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    engine_version: str = __version__
    profile_name: str = "default"
    checks: list[CheckResult] = Field(default_factory=list)
    summary: dict[str, int] = Field(default_factory=dict)
    totals: dict[str, Any] = Field(default_factory=dict)
    status: VerificationStatus = VerificationStatus.BLOCKED
    warnings_acknowledged: bool = False
    approval_eligible: bool = False
    content_hash: str = Field(
        default="",
        description="SHA-256 completo del contenido de la cartilla verificada",
    )
    report_hash: str = Field(
        default="",
        description="SHA-256 completo del informe (checks+status+content_hash)",
    )
    notes: str = ""

    @property
    def blocked_count(self) -> int:
        return int(self.summary.get("blocked", 0))

    @property
    def warning_count(self) -> int:
        return int(self.summary.get("warning", 0))

    @property
    def pass_count(self) -> int:
        return int(self.summary.get("pass", 0))

    # Compatibilidad temporal con consumidores que leían can_approve
    @property
    def can_approve(self) -> bool:
        return self.approval_eligible

    def acknowledge_warnings(self) -> VerificationReport:
        """
        El ingeniero confirma explícitamente las WARNING.
        No convierte BLOCKED en elegible; no marca APPROVED.
        """
        data = self.model_dump(mode="python")
        data["warnings_acknowledged"] = True
        report = VerificationReport.model_validate(data)
        report.status = _aggregate_status(report.summary, warnings_acknowledged=True)
        report.approval_eligible = _approval_eligible(report.status, True)
        report.notes = _notes(report.summary, report.status, True)
        report.report_hash = verification_report_hash(report)
        return report


def verify_bbs(
    rows: list[BbsRow],
    *,
    project_name: str = "",
    profile: ValidationProfile | None = None,
    schedule: Schedule | None = None,
    acknowledge_warnings: bool = False,
) -> VerificationReport:
    """
    Verifica filas BBS normalizadas + cartilla derivada.

    Independiente del importador: no interpreta planos, solo audita datos.
    """
    profile = profile or ValidationProfile()
    schedule = schedule or schedule_from_rows(
        rows, project_name=project_name or "Verificación"
    )

    checks: list[CheckResult] = []
    checks.extend(check_quantities(rows, profile))
    checks.extend(check_dimensions(rows, profile))
    checks.extend(check_geometry(rows, profile))
    checks.extend(check_marks_and_elements(rows, profile))
    checks.extend(check_provenance(rows, profile))
    checks.extend(check_weights(schedule, profile))

    total_bars = sum(int(r.total or 0) for r in rows)
    elements = sorted({r.element for r in rows if r.element})
    checks.append(
        CheckResult(
            code="meta.inventory",
            title="Inventario",
            severity=CheckSeverity.PASS,
            message=(
                f"{len(rows)} marcas, {total_bars} barras, "
                f"{len(elements)} elemento(s)."
            ),
            details={
                "marks": len(rows),
                "bars": total_bars,
                "elements": elements,
            },
        )
    )

    return _finalize(
        checks,
        project_name=project_name or schedule.project_name,
        profile=profile,
        schedule=schedule,
        row_count=len(rows),
        acknowledge_warnings=acknowledge_warnings,
    )


def verify_schedule(
    schedule: Schedule,
    *,
    profile: ValidationProfile | None = None,
    acknowledge_warnings: bool = False,
) -> VerificationReport:
    """
    Verifica una cartilla ya construida con la **misma profundidad** que verify_bbs.

    Proyecta marcas → BbsRow y reutiliza quantities/dimensions/geometry/marks/
    provenance/weights. Añade `approval.stale` si aplica.
    """
    from despiece.bbs.schedule_rows import rows_from_schedule

    profile = profile or ValidationProfile()
    if not schedule.marks:
        checks = [
            CheckResult(
                code="meta.empty",
                title="Cartilla vacía",
                severity=CheckSeverity.BLOCKED,
                message="La cartilla no tiene marcas.",
            )
        ]
        return _finalize(
            checks,
            project_name=schedule.project_name,
            profile=profile,
            schedule=schedule,
            row_count=0,
            acknowledge_warnings=acknowledge_warnings,
        )

    rows = rows_from_schedule(schedule)
    checks: list[CheckResult] = []
    checks.extend(check_quantities(rows, profile))
    checks.extend(check_dimensions(rows, profile))
    checks.extend(check_geometry(rows, profile))
    checks.extend(check_marks_and_elements(rows, profile))
    checks.extend(check_provenance(rows, profile))
    checks.extend(check_weights(schedule, profile))

    checks.append(
        CheckResult(
            code="meta.inventory",
            title="Inventario",
            severity=CheckSeverity.PASS,
            message=(
                f"{len(rows)} marcas, {schedule.total_bars} barras, "
                f"fuente=schedule."
            ),
            details={"marks": len(rows), "bars": schedule.total_bars, "path": "schedule"},
        )
    )

    if schedule.status == "approved":
        current = schedule_content_hash(schedule)
        if not schedule.approval_content_hash:
            checks.append(
                CheckResult(
                    code="approval.stale",
                    title="Cambio tras aprobación",
                    severity=CheckSeverity.BLOCKED,
                    message=(
                        "Cartilla marcada approved sin approval_content_hash. "
                        "Huella ausente: aprobación inválida."
                    ),
                )
            )
        elif current != schedule.approval_content_hash:
            checks.append(
                CheckResult(
                    code="approval.stale",
                    title="Cambio tras aprobación",
                    severity=CheckSeverity.BLOCKED,
                    message=(
                        "La cartilla cambió después de aprobarse. "
                        "Queda invalidada: se requiere nueva revisión."
                    ),
                    details={
                        "approved_hash": schedule.approval_content_hash,
                        "current_hash": current,
                        "reviewed_by": schedule.reviewed_by,
                        "approval_report_hash": schedule.approval_verification_hash,
                    },
                )
            )
        else:
            checks.append(
                CheckResult(
                    code="approval.stale",
                    title="Cambio tras aprobación",
                    severity=CheckSeverity.PASS,
                    message=(
                        f"Contenido coincide con la versión aprobada "
                        f"(revisor={schedule.reviewed_by or 'N/D'}, "
                        f"report={schedule.approval_verification_hash[:16] or 'N/D'}…)."
                    ),
                )
            )

    return _finalize(
        checks,
        project_name=schedule.project_name,
        profile=profile,
        schedule=schedule,
        row_count=len(schedule.marks),
        acknowledge_warnings=acknowledge_warnings,
    )


_ANON_TOKENS = {
    "ingeniero",
    "engineer",
    "n/d",
    "nd",
    "n/a",
    "na",
    "unknown",
    "anonymous",
    "anónimo",
    "anonimo",
    "none",
    "null",
    "usuario",
    "user",
    "reviewer",
    "revisor",
    "test",
    "admin",
    "system",
}


def validate_reviewer_identity(reviewed_by: str) -> str:
    """
    Exige identidad usable (no lista negra + reglas de forma).

    Nota: sin autenticación de plataforma (Fase 4) esto no es firma criptográfica;
    sí evita placeholders triviales en el MVP.
    """
    from despiece.models.review import ReviewValidationError

    reviewer = (reviewed_by or "").strip()
    if not reviewer:
        raise ReviewValidationError("Se requiere un revisor identificado.")
    lowered = reviewer.lower().strip()
    if lowered in _ANON_TOKENS:
        raise ReviewValidationError(
            f"Identidad de revisor no válida: {reviewed_by!r}."
        )
    # Tokens genéricos contenidos
    for token in ("anonymous", "unknown", "n/a", "usuario", "placeholder"):
        if token in lowered:
            raise ReviewValidationError(
                f"Identidad de revisor no válida: {reviewed_by!r}."
            )
    if len(reviewer) < 3:
        raise ReviewValidationError(
            "El revisor debe tener al menos 3 caracteres identificables."
        )
    if not any(ch.isalpha() for ch in reviewer):
        raise ReviewValidationError(
            "El revisor debe incluir letras (no solo símbolos/números)."
        )
    # Un solo carácter repetido / basura
    letters = [ch.lower() for ch in reviewer if ch.isalpha()]
    if letters and len(set(letters)) == 1 and len(letters) <= 3:
        raise ReviewValidationError(
            f"Identidad de revisor no válida: {reviewed_by!r}."
        )
    return reviewer


def schedule_content_hash(schedule: Schedule) -> str:
    """
    SHA-256 del documento de pedido/fabricación.

    Incluye metadatos de proyecto exportables, observaciones de marca y
    geometría completa (tramos, ganchos, ángulos). No es firma criptográfica.
    """
    payload = {
        "project_name": schedule.project_name or "",
        "project_code": schedule.project_code or "",
        "building": schedule.building or "",
        "level_or_zone": schedule.level_or_zone or "",
        "supplier": schedule.supplier or "",
        "prepared_by": schedule.prepared_by or "",
        "reviewed_by": schedule.reviewed_by or "",
        "notes": schedule.notes or "",
        "marks": [
            {
                "mark": mark.mark,
                "link_id": mark.link_id or mark.mark,
                "diameter": mark.diameter_code,
                "figure": str(
                    mark.figure.code.value
                    if hasattr(mark.figure.code, "value")
                    else mark.figure.code
                ),
                "legs": {k: round(v, 6) for k, v in sorted(mark.figure.legs.items())},
                "hook_start_deg": mark.figure.hook_start_deg,
                "hook_end_deg": mark.figure.hook_end_deg,
                "bend_angles_deg": [
                    round(a, 4) for a in mark.figure.bend_angles_deg
                ],
                "cut_length_m": round(mark.cut_length_m, 6),
                "quantity": mark.quantity,
                "elements": list(mark.element_ids),
                "source_refs": list(mark.source_refs),
                "cad_handles": list(mark.cad_handles),
                "locations_xy": [
                    [round(float(x), 6), round(float(y), 6)]
                    for x, y in mark.locations_xy
                ],
                "declared_weight_kg": mark.declared_weight_kg,
                "notes": mark.notes or "",
            }
            for mark in schedule.marks
        ],
        "source_file_weight_kg": schedule.source_file_weight_kg,
    }
    if schedule.origin_type or schedule.provenance:
        payload["origin_type"] = schedule.origin_type or ""
        payload["provenance"] = schedule.provenance or {}
    if schedule.geometry_resolutions:
        payload["geometry_resolutions"] = list(schedule.geometry_resolutions)
    if schedule.geometry_corrections:
        payload["geometry_corrections"] = list(schedule.geometry_corrections)
    if schedule.reconciliation_manifest:
        payload["reconciliation_manifest"] = schedule.reconciliation_manifest
    raw = json.dumps(payload, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def verification_report_hash(report: VerificationReport) -> str:
    """SHA-256 del informe completo (checks + verified_at + metadatos)."""
    verified_at = report.verified_at
    if hasattr(verified_at, "isoformat"):
        verified_at_s = verified_at.isoformat()
    else:
        verified_at_s = str(verified_at)
    payload = {
        "engine_version": report.engine_version,
        "profile_name": report.profile_name,
        "project_name": report.project_name,
        "verified_at": verified_at_s,
        "status": report.status.value,
        "warnings_acknowledged": report.warnings_acknowledged,
        "approval_eligible": report.approval_eligible,
        "content_hash": report.content_hash,
        "summary": report.summary,
        "checks": [
            {
                "code": c.code,
                "title": c.title,
                "severity": c.severity.value,
                "message": c.message,
                "details": c.details,
            }
            for c in report.checks
        ],
        "totals": report.totals,
        "notes": report.notes,
    }
    raw = json.dumps(payload, sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def assert_verification_integrity(verification: VerificationReport) -> str:
    """
    Revalida coherencia interna del informe y su report_hash.

    Impide aprobar con approval_eligible=True tras inyectar BLOCKED,
    o con report_hash manipulado/desactualizado.
    """
    from despiece.models.review import ReviewValidationError

    blocked = sum(1 for c in verification.checks if c.severity == CheckSeverity.BLOCKED)
    warnings = sum(1 for c in verification.checks if c.severity == CheckSeverity.WARNING)
    passes = sum(1 for c in verification.checks if c.severity == CheckSeverity.PASS)
    expected_summary = {
        "pass": passes,
        "warning": warnings,
        "blocked": blocked,
        "total": len(verification.checks),
    }
    if verification.summary != expected_summary:
        raise ReviewValidationError(
            "Informe de verificación inconsistente: summary no coincide con checks."
        )

    expected_status = _aggregate_status(
        expected_summary, warnings_acknowledged=verification.warnings_acknowledged
    )
    if verification.status != expected_status:
        raise ReviewValidationError(
            f"Informe inconsistente: status={verification.status.value} "
            f"pero checks implican {expected_status.value}."
        )

    expected_eligible = _approval_eligible(
        expected_status, verification.warnings_acknowledged
    )
    if verification.approval_eligible != expected_eligible:
        raise ReviewValidationError(
            "Informe inconsistente: approval_eligible no corresponde a status/checks."
        )

    if not expected_eligible:
        raise ReviewValidationError(
            f"Verificación no elegible (status={expected_status.value}). "
            "Reconozca WARNING o corrija BLOCKED antes de aprobar."
        )

    recomputed = verification_report_hash(verification)
    stored = (verification.report_hash or "").strip()
    if not stored or stored != recomputed:
        raise ReviewValidationError(
            "Integridad del informe rota: report_hash no coincide con el contenido "
            "actual del VerificationReport."
        )
    return recomputed


def mark_schedule_approved(
    schedule: Schedule,
    *,
    reviewed_by: str,
    verification: VerificationReport,
    reconciliation: ReconciliationReport | None = None,
    interpretation: InterpretationResult | None = None,
    review: ReviewSession | None = None,
    approved: InterpretationResult | None = None,
) -> Schedule:
    """
    Aprueba solo con:
    - revisor validado
    - VerificationReport obligatorio e íntegro
    - content_hash del informe == hash de la cartilla
    - conciliación aprobable cuando la cartilla viene de una interpretación
    """
    from despiece.models.review import ReviewValidationError

    reviewer = validate_reviewer_identity(reviewed_by or schedule.reviewed_by)
    # Hash previo a fijar revisor: debe coincidir con el informe verificado.
    content_before = schedule_content_hash(schedule)

    report_digest = assert_verification_integrity(verification)
    if not _is_sha256_hex(report_digest):
        raise ReviewValidationError(
            "approval_verification_hash inválido (se espera SHA-256 hex de 64)."
        )

    sched_project = (schedule.project_name or "").strip()
    report_project = (verification.project_name or "").strip()
    if sched_project != report_project:
        raise ReviewValidationError(
            "El informe de verificación no corresponde a este proyecto "
            f"(report.project_name={report_project!r} ≠ "
            f"schedule.project_name={sched_project!r})."
        )

    if verification.content_hash != content_before:
        raise ReviewValidationError(
            "El informe de verificación no corresponde a esta cartilla "
            f"(report.content_hash={verification.content_hash[:16]}… ≠ "
            f"schedule={content_before[:16]}…). "
            "Verifique de nuevo el documento exacto que va a aprobar."
        )

    from despiece.validation.geometry_review import assert_geometry_resolved
    from despiece.validation.reconciliation import assert_can_seal

    assert_geometry_resolved(schedule)
    assert_can_seal(
        schedule,
        reconciliation=reconciliation,
        interpretation=interpretation,
        review=review,
        approved=approved,
    )

    from despiece.validation.approval_seal import sign_approval_evidence

    copy = schedule.model_copy(deep=True)
    copy.status = "approved"
    copy.reviewed_by = reviewer
    copy.approved_at = datetime.now(UTC)
    copy.approval_engine_version = __version__
    # Congela el documento aprobado (incluye reviewed_by).
    copy.approval_content_hash = schedule_content_hash(copy)
    copy.approval_verification_hash = report_digest
    copy.approval_verification_status = verification.status.value
    if copy.reconciliation_manifest:
        copy.approval_seal_schema = "despiece.approval_seal.v3"
    # Sello HMAC: no falsificable solo recalculando hashes públicos.
    copy.approval_seal = sign_approval_evidence(copy)
    return copy


def _is_sha256_hex(value: str) -> bool:
    v = (value or "").strip().lower()
    return len(v) == 64 and all(c in "0123456789abcdef" for c in v)


def _duplicate_schedule_marks(schedule: Schedule) -> list[str]:
    seen: set[str] = set()
    dups: list[str] = []
    for mark in schedule.marks:
        if mark.mark in seen:
            dups.append(mark.mark)
        seen.add(mark.mark)
    return sorted(set(dups))


def _aggregate_status(
    summary: dict[str, int], *, warnings_acknowledged: bool
) -> VerificationStatus:
    if summary.get("blocked", 0) > 0:
        return VerificationStatus.BLOCKED
    if summary.get("warning", 0) > 0 and not warnings_acknowledged:
        return VerificationStatus.REVIEW_REQUIRED
    return VerificationStatus.PASS


def _approval_eligible(status: VerificationStatus, warnings_acknowledged: bool) -> bool:
    if status == VerificationStatus.BLOCKED:
        return False
    if status == VerificationStatus.REVIEW_REQUIRED:
        return False
    if status == VerificationStatus.PASS:
        return True
    # APPROVED no lo produce verify
    return warnings_acknowledged and status == VerificationStatus.PASS


def _notes(
    summary: dict[str, int], status: VerificationStatus, warnings_acknowledged: bool
) -> str:
    parts = [
        f"Verificación Despiece {__version__}.",
        f"PASS={summary.get('pass', 0)} WARNING={summary.get('warning', 0)} "
        f"BLOCKED={summary.get('blocked', 0)}.",
        f"Estado={status.value}.",
    ]
    if status == VerificationStatus.BLOCKED:
        parts.append("Hay bloqueos: no exportar como aprobada.")
    elif status == VerificationStatus.REVIEW_REQUIRED:
        parts.append(
            "Advertencias pendientes: no confundir con aprobada. "
            "El ingeniero debe reconocerlas explícitamente."
        )
    elif warnings_acknowledged:
        parts.append("Advertencias reconocidas por el ingeniero; elegible para aprobación.")
    else:
        parts.append("Comprobaciones disponibles en PASS.")
    return " ".join(parts)


def _finalize(
    checks: list[CheckResult],
    *,
    project_name: str,
    profile: ValidationProfile,
    schedule: Schedule,
    row_count: int,
    acknowledge_warnings: bool,
) -> VerificationReport:
    summary = {
        "pass": sum(1 for c in checks if c.severity == CheckSeverity.PASS),
        "warning": sum(1 for c in checks if c.severity == CheckSeverity.WARNING),
        "blocked": sum(1 for c in checks if c.severity == CheckSeverity.BLOCKED),
        "total": len(checks),
    }
    status = _aggregate_status(summary, warnings_acknowledged=acknowledge_warnings)
    # Si había warnings y se reconocieron, el estado agregado pasa a PASS
    # (las WARNING siguen visibles en checks).
    eligible = _approval_eligible(status, acknowledge_warnings)

    recon = schedule.weight_reconciliation()
    declared = schedule.total_declared_weight_kg
    file_w = schedule.source_file_weight_kg
    if declared is not None:
        coverage = "per_mark"
        if file_w is not None:
            coverage = "per_mark+file"
    elif file_w is not None:
        coverage = "file_only"
    else:
        coverage = "none"

    report = VerificationReport(
        project_name=project_name,
        profile_name=profile.name,
        checks=checks,
        summary=summary,
        totals={
            "marks": row_count,
            "bars": schedule.total_bars,
            "calculated_weight_kg": schedule.total_weight_kg,
            "declared_weight_kg": declared,
            "source_file_weight_kg": file_w,
            "weight_coverage": coverage,
            "weight_delta_declared_minus_calc_kg": recon.get(
                "delta_declared_minus_calculated_kg"
            ),
            "weight_delta_file_minus_calc_kg": recon.get("delta_file_minus_calculated_kg"),
            "weight_by_diameter": recon.get("by_diameter", []),
            "weight_by_mark": recon.get("by_mark", []),
        },
        content_hash=schedule_content_hash(schedule),
        report_hash="",
        status=status,
        warnings_acknowledged=acknowledge_warnings,
        approval_eligible=eligible,
        notes=_notes(summary, status, acknowledge_warnings),
    )
    report.report_hash = verification_report_hash(report)
    return report
