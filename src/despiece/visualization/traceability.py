"""Cadena de trazabilidad de una marca: plano → cartilla → control → aprobación → corte.

Cada etapa dice lo que se pudo comprobar y lo que no. No completa huecos:
una etapa sin dato queda `missing` o `pending`, nunca `ok` por defecto.
"""

from __future__ import annotations

from typing import Any

from despiece.models.drawing import DrawingSnapshot
from despiece.models.review import DecisionStatus, ReviewSession
from despiece.models.schedule import Schedule
from despiece.optimization.types import CutPlan
from despiece.visualization.linking.index import LinkIndex
from despiece.visualization.session_plan import PlanLoad
from despiece.visualization.versions import mark_history

# ok · warn (revisar) · conflict (contradicción) · pending (falta una decisión) ·
# missing (no existe el dato) · blocked (integridad inválida)
STATES = ("ok", "warn", "conflict", "pending", "missing", "blocked")


def build_trace(
    schedule: Schedule,
    link_index: LinkIndex,
    link_id: str | None,
    *,
    drawing: DrawingSnapshot | None,
    discrepancies: dict[str, Any] | None,
    verification: dict[str, Any] | None,
    review: ReviewSession | None,
    plan_load: PlanLoad | None,
    versions: list[dict] | None = None,
) -> dict[str, Any] | None:
    if not link_id or link_id not in link_index.by_mark:
        return None
    entry = link_index.by_mark[link_id]
    mark = next(
        (
            m
            for idx, m in enumerate(schedule.marks, start=1)
            if ((m.link_id or "").strip() or f"{m.mark}::{idx}") == link_id
        ),
        None,
    )
    if mark is None:
        return None

    stages = [
        _stage_cad(entry, drawing),
        _stage_schedule(mark),
        _stage_compare(link_id, entry, discrepancies),
        _stage_verification(entry.mark, link_id, verification),
        _stage_review(list(mark.element_ids), review),
        _stage_approval(schedule),
        _stage_plan(entry.mark, schedule, plan_load),
    ]
    first_open = next((s for s in stages if s["state"] != "ok"), None)
    return {
        "link_id": link_id,
        "mark": entry.mark,
        "stages": stages,
        "complete": first_open is None,
        "next": first_open["title"] if first_open else "",
        # Aparte de las etapas: es memoria de cambios, no un requisito de la cadena.
        "history": mark_history(versions, link_id),
    }


def _stage(stage_id: str, title: str, state: str, summary: str, facts=None) -> dict[str, Any]:
    return {
        "id": stage_id,
        "title": title,
        "state": state,
        "summary": summary,
        "facts": [[str(k), str(v)] for k, v in (facts or [])],
    }


def _stage_cad(entry, drawing: DrawingSnapshot | None) -> dict[str, Any]:
    title = "Plano CAD"
    if drawing is None:
        return _stage("cad", title, "missing", "La sesión no trae plano.")
    by_handle: dict[str, Any] = {}
    for entity in drawing.entities:
        handle = str((entity.attributes or {}).get("handle") or "").strip()
        if handle:
            by_handle[handle] = entity
    if not entry.handles and not entry.points:
        return _stage("cad", title, "missing", "La marca no está vinculada al plano.")
    if not entry.handles:
        xy = ", ".join(f"({p[0]:.2f}, {p[1]:.2f})" for p in entry.points[:3])
        return _stage(
            "cad",
            title,
            "warn",
            "Solo hay coordenada; ningún bloque del plano la respalda.",
            [("Coordenada", xy)],
        )
    facts: list[tuple[str, str]] = []
    gone: list[str] = []
    for handle in entry.handles:
        entity = by_handle.get(handle)
        if entity is None:
            gone.append(handle)
            continue
        name = str((entity.attributes or {}).get("name") or "")
        facts.append(("Handle", handle))
        facts.append(("Capa", entity.layer))
        if name:
            facts.append(("Bloque", name))
    if gone and not by_handle:
        return _stage(
            "cad",
            title,
            "warn",
            "El plano no trae handles; la referencia no se puede comprobar.",
            [("Handle", ", ".join(gone))],
        )
    if gone:
        return _stage(
            "cad",
            title,
            "conflict",
            f"El handle {', '.join(gone)} ya no existe en el plano.",
            facts,
        )
    return _stage(
        "cad", title, "ok", f"{len(entry.handles)} bloque(s) del plano respaldan la marca.", facts
    )


def _stage_schedule(mark) -> dict[str, Any]:
    facts = [
        ("Marca", mark.mark),
        ("Elemento", ", ".join(mark.element_ids) or "—"),
        ("Ø", mark.diameter_code),
        ("Cantidad", mark.quantity),
        ("Corte", f"{mark.cut_length_m:.3f} m"),
        ("Peso calculado", f"{mark.total_weight_kg:.2f} kg"),
    ]
    if mark.declared_weight_kg is not None:
        facts.append(("Peso declarado", f"{mark.declared_weight_kg:.2f} kg"))
    facts.append(("Procedencia", "; ".join(mark.source_refs) or "—"))
    if mark.source_refs:
        return _stage("schedule", "Fila de cartilla", "ok", "Fila con procedencia declarada.", facts)  # noqa: E501  # el enunciado no cabe en 100 sin cortar una palabra
    return _stage("schedule", "Fila de cartilla", "warn", "Fila sin procedencia declarada.", facts)


def _stage_compare(link_id: str, entry, discrepancies: dict[str, Any] | None) -> dict[str, Any]:
    title = "Comparación CAD ↔ cartilla"
    if discrepancies is None:
        return _stage("compare", title, "missing", "No hay informe de comparación.")
    if not entry.handles:
        return _stage(
            "compare", title, "pending", "Sin vínculo no hay valores del plano que comparar."
        )
    items = [i for i in discrepancies.get("items", []) if i.get("link_id") == link_id]
    if not items:
        return _stage("compare", title, "ok", "Sin diferencias en los valores que el plano declara.")  # noqa: E501  # el enunciado no cabe en 100 sin cortar una palabra
    conflicts = [i for i in items if i.get("severity") == "conflict"]
    reviews = [i for i in items if i.get("severity") != "conflict"]
    told = " ".join(i.get("detail") or "" for i in (conflicts or reviews))
    if conflicts:
        summary = (
            f"{len(conflicts)} contradicción(es) entre plano y cartilla. {told} "
            "El vínculo puede existir y, aun así, los valores no coinciden."
        )
    else:
        summary = (
            f"{len(reviews)} punto(s) por revisar, sin contradicción de valores. {told}"
        )
    return _stage(
        "compare",
        title,
        "conflict" if conflicts else "warn",
        summary.strip(),
        [(i["code"], i["detail"]) for i in items],
    )


def _mentions(value: Any, *needles: str) -> bool:
    if isinstance(value, str):
        return value in needles
    if isinstance(value, dict):
        return any(_mentions(v, *needles) for v in value.values())
    if isinstance(value, (list, tuple, set)):
        return any(_mentions(v, *needles) for v in value)
    return False


def _stage_verification(mark: str, link_id: str, verification: dict[str, Any] | None) -> dict[str, Any]:  # noqa: E501  # el enunciado no cabe en 100 sin cortar una palabra
    title = "Verificación"
    if not verification:
        return _stage("verification", title, "missing", "Esta sesión no tiene informe de verificación.")  # noqa: E501  # el enunciado no cabe en 100 sin cortar una palabra
    checks = verification.get("checks") or []
    open_checks = [c for c in checks if c.get("severity") != "pass"]
    own = [c for c in open_checks if _mentions(c.get("details") or {}, mark, link_id)]
    others = [c for c in open_checks if c not in own]
    status = str(verification.get("status") or "")
    facts: list[tuple[str, str]] = [("Estado global", status or "—")]
    facts.extend((str(c.get("code")), str(c.get("message"))) for c in own)
    if others:
        facts.append(("Otros avisos de la cartilla", str(len(others))))
    if any(c.get("severity") == "blocked" for c in own):
        return _stage("verification", title, "conflict", "La marca figura en un bloqueo.", facts)
    if own:
        return _stage("verification", title, "warn", "La marca figura en avisos de verificación.", facts)  # noqa: E501  # el enunciado no cabe en 100 sin cortar una palabra
    if status == "blocked":
        return _stage(
            "verification", title, "warn", "La cartilla tiene bloqueos; no son de esta marca.", facts  # noqa: E501  # el enunciado no cabe en 100 sin cortar una palabra
        )
    if others:
        return _stage(
            "verification", title, "ok", "Sin avisos de esta marca; hay avisos de otras.", facts
        )
    return _stage("verification", title, "ok", "Todas las comprobaciones pasaron.", facts)


def _stage_review(elements: list[str], review: ReviewSession | None) -> dict[str, Any]:
    title = "Revisión del ingeniero"
    if review is None:
        return _stage("review", title, "missing", "Esta sesión no tiene decisiones de revisión.")
    wanted = {e for e in elements if e}
    decisions = [d for d in review.decisions if d.element_id in wanted]
    if not decisions:
        return _stage(
            "review", title, "missing", "Ninguna decisión corresponde al elemento de la marca."
        )
    facts = [
        (
            d.proposal_id or d.element_id,
            d.status.value if hasattr(d.status, "value") else str(d.status),
        )
        for d in decisions
    ]
    if len(decisions) > 1 and (
        any(not d.proposal_id for d in decisions)
        or len({d.status for d in decisions}) > 1
    ):
        return _stage(
            "review",
            title,
            "conflict",
            "Varias decisiones comparten el element_id. No se resuelven por ese id.",
            facts,
        )
    if any(d.status == DecisionStatus.REJECTED for d in decisions):
        return _stage("review", title, "conflict", "El elemento fue rechazado.", facts)
    if any(d.status == DecisionStatus.PENDING for d in decisions):
        return _stage("review", title, "pending", "El elemento espera decisión.", facts)
    return _stage("review", title, "ok", "El elemento fue aceptado o corregido.", facts)


def _stage_approval(schedule: Schedule) -> dict[str, Any]:
    title = "Aprobación"
    status = (schedule.status or "").strip().lower()
    facts = [("Estado", status or "—")]
    if status != "approved":
        return _stage("approval", title, "pending", "La cartilla aún no está aprobada.", facts)
    if schedule.reviewed_by:
        facts.append(("Aprobó", schedule.reviewed_by))
    if schedule.approved_at:
        facts.append(("Fecha", schedule.approved_at.isoformat(timespec="seconds")))
    # La lectura del visor ya exigió el sello HMAC vigente; aquí solo se informa.
    return _stage("approval", title, "ok", "Aprobada, con sello HMAC vigente.", facts)


def _stage_plan(mark: str, schedule: Schedule, plan_load: PlanLoad | None) -> dict[str, Any]:
    title = "Plan de corte"
    if plan_load is None or plan_load.state == "none":
        not_approved = (schedule.status or "").strip().lower() != "approved"
        if not_approved:
            return _stage("plan", title, "pending", "El plan se genera solo con la cartilla aprobada.")  # noqa: E501  # el enunciado no cabe en 100 sin cortar una palabra
        return _stage("plan", title, "missing", "La cartilla está aprobada pero la sesión aún no tiene plan.")  # noqa: E501  # el enunciado no cabe en 100 sin cortar una palabra
    if plan_load.state != "ok" or plan_load.plan is None:
        return _stage("plan", title, "blocked", plan_load.message or "Plan sin integridad verificada.")  # noqa: E501  # el enunciado no cabe en 100 sin cortar una palabra
    return _plan_usage(mark, plan_load.plan)


def _plan_usage(mark: str, plan: CutPlan) -> dict[str, Any]:
    title = "Plan de corte"
    bars = 0
    pieces = 0
    facts: list[tuple[str, str]] = []
    for diam in plan.per_diameter:
        used = [p for p in diam.patterns if any(c.mark == mark for c in p.cuts)]
        if not used:
            continue
        d_bars = sum(p.bar_count for p in used)
        d_pieces = sum(c.count * p.bar_count for p in used for c in p.cuts if c.mark == mark)
        bars += d_bars
        pieces += d_pieces
        facts.append(
            (
                f"Ø {diam.diameter_code}",
                f"{d_pieces} piezas en {d_bars} varillas de {diam.stock_length_m:g} m "
                f"({diam.solver}, {diam.utilization_pct:.1f} %)",
            )
        )
    if not pieces:
        return _stage("plan", title, "missing", "La marca no aparece en el plan guardado.")
    return _stage(
        "plan",
        title,
        "ok",
        f"{pieces} piezas repartidas en {bars} varillas (plan con sello y huella verificados).",
        facts,
    )
