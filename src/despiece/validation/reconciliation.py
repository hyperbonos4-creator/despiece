"""Concilia el acero reconocido con la cartilla que se pretende aprobar.

Aprobable solo si ninguna especificación sigue en UNRESOLVED.
Una exclusión queda escrita en la cartilla; no cuenta como barra.
"""

from __future__ import annotations

import hashlib
import json

from despiece.cad.units import LENGTH_TOLERANCE_MM
from despiece.models.bar import BarInstance
from despiece.models.proposal import ElementProposal, InterpretationResult
from despiece.models.reconciliation import (
    BarAllocation,
    ReconciliationFinding,
    ReconciliationReport,
    ReconciliationState,
    ReinforcementSpec,
    SpecCorrection,
    canonical_geometry,
    diameter_is_known,
    inventory_hash,
    specs_from_proposal,
)
from despiece.models.review import (
    DecisionStatus,
    ElementDecision,
    ReviewSession,
    ReviewValidationError,
)
from despiece.models.schedule import Schedule

TOKEN = "despiece.reconciliation.v1"
_LENGTH_FIELDS = {"cut_length", "length", "geometry"}
_DIAMETER_FIELDS = {"diameter", "diameter_code"}


class ReconciliationBlocked(ReviewValidationError):
    """Hay acero reconocido sin destino. No se firma."""

    def __init__(self, report: ReconciliationReport) -> None:
        self.report = report
        pending = ", ".join(
            f"{spec.element_id} {spec.mark or spec.role} ({spec.reinforcement_spec_id})"
            for spec in report.pending_specs()
        )
        if report.tampered:
            message = (
                "RECONCILIATION_TAMPERED: el inventario de acero no coincide "
                "con el que quedó congelado al abrir la revisión."
            )
        else:
            message = (
                "RECONCILIATION_UNRESOLVED: hay especificaciones reconocidas "
                "sin materializar, corregir ni excluir."
            )
        if pending:
            message = f"{message} Pendientes: {pending}."
        super().__init__(message)

    def detail(self) -> dict[str, object]:
        code = (
            "RECONCILIATION_TAMPERED"
            if self.report.tampered
            else "RECONCILIATION_UNRESOLVED"
        )
        return {
            "code": code,
            "message": str(self),
            "pending_specs": [
                {
                    "reinforcement_spec_id": spec.reinforcement_spec_id,
                    "proposal_id": spec.proposal_id,
                    "element_id": spec.element_id,
                    "mark": spec.mark,
                    "missing": list(spec.missing),
                    "quantity": spec.quantity,
                    "required_quantity": spec.required_quantity,
                    "materialized_quantity": spec.materialized_quantity,
                    "diameter_code": spec.diameter_code,
                }
                for spec in self.report.pending_specs()
            ],
            "reconciliation": self.report.model_dump(mode="json"),
            "requires_acknowledge_warnings": False,
        }


def _roles_compatible(spec_role: str, bar_notes: str) -> bool:
    role = spec_role.strip().lower()
    notes = bar_notes.strip().lower()
    if not role or not notes:
        return True
    if role in notes or notes in role:
        return True
    groups = {
        "estribo": {"estribo", "estribos", "stirrup"},
        "longitudinal": {"longitudinal", "inferior", "superior"},
        "inferior": {"inferior"},
        "superior": {"superior"},
    }
    tokens = set(notes.replace("@", " ").replace("/", " ").split())
    return bool(groups.get(role, {role}) & tokens)


def _figure_code(bar: BarInstance) -> str:
    code = bar.figure.code
    return str(code.value if hasattr(code, "value") else code)


def _matches(spec: ReinforcementSpec, bar: BarInstance, owner_id: str) -> bool:
    if spec.proposal_id != owner_id:
        return False
    if spec.element_id and bar.element_id and spec.element_id != bar.element_id:
        return False
    if not diameter_is_known(spec.diameter_code) or not diameter_is_known(bar.diameter_code):
        return False
    if bar.diameter_code != spec.diameter_code:
        return False
    if spec.figure_code and _figure_code(bar) != spec.figure_code:
        return False
    if spec.mark and bar.original_mark and spec.mark != bar.original_mark:
        return False
    return _roles_compatible(spec.role, bar.notes)


def _positive_length(bar: BarInstance) -> bool:
    try:
        return bar.resolved_cut_length_m() > 0
    except (ValueError, TypeError):
        return False


def _allocation_id(spec_id: str, proposal_id: str, bar_index: int) -> str:
    raw = f"{spec_id}|{proposal_id}|{bar_index}"
    return "alloc-" + hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


def _bar_geometry(bar: BarInstance) -> dict[str, object]:
    try:
        length = round(float(bar.resolved_cut_length_m()), 6)
    except (TypeError, ValueError):
        length = None
    geometry = canonical_geometry(bar.figure)
    geometry["cut_length_m"] = length
    return geometry


def _allocate(
    specs: list[ReinforcementSpec],
    bars: list[tuple[str, BarInstance]],
) -> tuple[
    dict[str, int],
    dict[str, bool],
    list[tuple[str, BarInstance, int]],
    list[BarAllocation],
]:
    """Asigna cada barra a una sola especificación. No reparte el sobrante a otra."""
    open_specs = [spec for spec in specs if spec.state != ReconciliationState.EXCLUDED]
    assigned = {spec.reinforcement_spec_id: 0 for spec in specs}
    bad_length = {spec.reinforcement_spec_id: False for spec in specs}
    leftovers: list[tuple[str, BarInstance, int]] = []
    allocations: list[BarAllocation] = []
    used: set[tuple[str, int]] = set()
    for bar_index, (owner_id, bar) in enumerate(bars):
        if (owner_id, bar_index) in used:
            continue
        hits = [spec for spec in open_specs if _matches(spec, bar, owner_id)]
        if len(hits) != 1:
            leftovers.append((owner_id, bar, bar.quantity))
            continue
        spec = hits[0]
        if spec.required_quantity is None or not diameter_is_known(spec.diameter_code):
            leftovers.append((owner_id, bar, bar.quantity))
            continue
        spec_id = spec.reinforcement_spec_id
        room = spec.required_quantity - assigned[spec_id]
        take = max(0, min(bar.quantity, room))
        if take <= 0:
            leftovers.append((owner_id, bar, bar.quantity))
            continue
        used.add((owner_id, bar_index))
        assigned[spec_id] += take
        if not _positive_length(bar):
            bad_length[spec_id] = True
        allocations.append(
            BarAllocation(
                allocation_id=_allocation_id(spec_id, owner_id, bar_index),
                reinforcement_spec_id=spec_id,
                proposal_id=owner_id,
                element_id=bar.element_id,
                bar_index=bar_index,
                quantity=take,
                diameter_code=bar.diameter_code,
                cut_length_m=bar.resolved_cut_length_m() if _positive_length(bar) else 0.0,
                geometry=_bar_geometry(bar),
            )
        )
        if take < bar.quantity:
            leftovers.append((owner_id, bar, bar.quantity - take))
    length_ok = {
        spec_id: assigned[spec_id] > 0 and not bad_length[spec_id] for spec_id in assigned
    }
    return assigned, length_ok, leftovers, allocations


def _satisfied(spec: ReinforcementSpec) -> bool:
    if not diameter_is_known(spec.diameter_code):
        return False
    if spec.required_quantity is None:
        return False
    if spec.materialized_quantity != spec.required_quantity or not spec.length_ok:
        return False
    return spec.materialized_quantity > 0


def _gaps(spec: ReinforcementSpec) -> list[str]:
    missing: list[str] = []
    if not diameter_is_known(spec.diameter_code):
        missing.append("diameter")
    if spec.required_quantity is None or spec.materialized_quantity != spec.required_quantity:
        missing.append("quantity")
    if spec.materialized_quantity <= 0 or not spec.length_ok:
        missing.append("cut_length")
    return missing


def _length_mm(correction: SpecCorrection) -> float | None:
    raw = (correction.corrected_value or correction.value or "").strip().replace(",", ".")
    if not raw:
        return None
    try:
        number = float(raw)
    except ValueError:
        return None
    unit = (correction.unit or "m").strip().lower()
    if unit in {"m", "metro", "metros"}:
        return number * 1000.0
    if unit == "cm":
        return number * 10.0
    if unit == "mm":
        return number
    return None


def _active_history(
    notes: list[SpecCorrection],
) -> tuple[list[SpecCorrection], list[SpecCorrection]]:
    """Una corrección que declara a quién reemplaza deja a esa en el historial."""
    superseded = {
        item.supersedes.strip()
        for item in notes
        if (item.supersedes or "").strip()
    }
    active: list[SpecCorrection] = []
    history: list[SpecCorrection] = []
    for item in notes:
        status = (item.status or "active").strip().lower()
        if item.correction_id and item.correction_id in superseded:
            status = "superseded"
        if status in {"superseded", "inactive", "void"}:
            item.status = "superseded"
            history.append(item)
            continue
        item.status = "active"
        active.append(item)
        history.append(item)
    return active, history


def _documented(note: SpecCorrection, reviewer: str) -> bool:
    who = (note.reviewer or reviewer or "").strip()
    evidence = (note.source_evidence or note.evidence or "").strip()
    return bool(who and evidence)


def _length_matches(
    note: SpecCorrection,
    spec: ReinforcementSpec,
    own: list[BarAllocation],
) -> bool:
    expected_mm = _length_mm(note)
    if expected_mm is None or not own:
        return False
    note.normalized_value = f"{expected_mm:.3f} mm"
    for item in own:
        if item.diameter_code != spec.diameter_code:
            return False
        actual_mm = item.cut_length_m * 1000.0
        if abs(actual_mm - expected_mm) > LENGTH_TOLERANCE_MM:
            return False
        if spec.figure_code and str(item.geometry.get("figure") or "") != spec.figure_code:
            return False
    return True


def _diameter_key(value: str) -> str:
    return (value or "").replace(" ", "").lower()


def _diameter_matches(
    note: SpecCorrection,
    spec: ReinforcementSpec,
    own: list[BarAllocation],
) -> bool:
    expected = _diameter_key(note.corrected_value or note.value)
    if not expected or not own:
        return False
    note.normalized_value = expected
    spec_code = _diameter_key(spec.diameter_code)
    if spec_code and expected != spec_code:
        return False
    return all(_diameter_key(item.diameter_code) == expected for item in own)


def _correction_status(
    decision: ElementDecision,
    spec: ReinforcementSpec,
    allocations: list[BarAllocation],
    reviewer: str,
) -> tuple[str, list[SpecCorrection]]:
    """ok, mismatch o incomplete.

    Dos correcciones activas del mismo campo con valores distintos quedan
    sin resolver. No gana ni la primera ni la última. Campos distintos
    conviven. El historial, incluidas las reemplazadas, se conserva.
    """
    notes = [
        item
        for item in decision.corrections
        if item.reinforcement_spec_id == spec.reinforcement_spec_id
    ]
    if not notes:
        return "incomplete", []
    active, history = _active_history(notes)
    if not active:
        return "incomplete", history
    own = [
        item
        for item in allocations
        if item.reinforcement_spec_id == spec.reinforcement_spec_id
    ]
    by_field: dict[str, list[SpecCorrection]] = {}
    for note in active:
        if note.proposal_id and note.proposal_id != spec.proposal_id:
            return "mismatch", history
        by_field.setdefault(note.field.strip(), []).append(note)
    for field, group in by_field.items():
        if not all(_documented(item, reviewer) for item in group):
            return "incomplete", history
        if field in _LENGTH_FIELDS:
            norms = {_length_mm(item) for item in group}
            if None in norms or len({None if item is None else round(item, 3) for item in norms}) != 1:  # noqa: E501  # el enunciado no cabe en 100 sin cortar una palabra
                return "mismatch", history
            chosen = group[0]
            if not _length_matches(chosen, spec, own):
                return "mismatch", history
            for extra in group:
                extra.normalized_value = chosen.normalized_value
            continue
        if field in _DIAMETER_FIELDS:
            norms = {_diameter_key(item.corrected_value or item.value) for item in group}
            if "" in norms or len(norms) != 1:
                return "mismatch", history
            chosen = group[0]
            if not _diameter_matches(chosen, spec, own):
                return "mismatch", history
            for extra in group:
                extra.normalized_value = chosen.normalized_value
            continue
        return "incomplete", history
    return "ok", history


def _valid_exclusion(decision: ElementDecision | None, spec_id: str):
    if decision is None:
        return None
    for item in decision.exclusions:
        if item.reinforcement_spec_id != spec_id:
            continue
        if item.justification.strip() and item.reviewer.strip() and item.evidence.strip():
            return item
    return None


def _has_incomplete_exclusion(decision: ElementDecision | None, spec_id: str) -> bool:
    if decision is None:
        return False
    for item in decision.exclusions:
        if item.reinforcement_spec_id != spec_id:
            continue
        if not (item.justification.strip() and item.reviewer.strip() and item.evidence.strip()):
            return True
    return False


def _apply_assignment(
    specs: list[ReinforcementSpec],
    assigned: dict[str, int],
    length_ok: dict[str, bool],
) -> None:
    for spec in specs:
        if spec.state == ReconciliationState.EXCLUDED:
            continue
        spec.materialized_quantity = assigned.get(spec.reinforcement_spec_id, 0)
        spec.length_ok = length_ok.get(spec.reinforcement_spec_id, False)


def _original_geometry(
    proposal: ElementProposal,
    specs: list[ReinforcementSpec],
) -> dict[str, list[dict[str, object]]]:
    owned = [spec for spec in specs if spec.proposal_id == proposal.proposal_id]
    if not owned:
        return {}
    snapshot = [spec.model_copy(deep=True) for spec in owned]
    for spec in snapshot:
        if spec.state == ReconciliationState.EXCLUDED:
            spec.state = ReconciliationState.UNRESOLVED
    assigned, length_ok, _leftovers, allocations = _allocate(
        snapshot, [(proposal.proposal_id, bar) for bar in proposal.bars]
    )
    _apply_assignment(snapshot, assigned, length_ok)
    geometries: dict[str, list[dict[str, object]]] = {}
    for spec in snapshot:
        if not _satisfied(spec):
            continue
        geometries[spec.reinforcement_spec_id] = [
            item.geometry
            for item in allocations
            if item.reinforcement_spec_id == spec.reinforcement_spec_id
        ]
    return geometries


def _extra_spec(
    owner_id: str,
    bar: BarInstance,
    quantity: int,
    index: int,
) -> ReinforcementSpec:
    return ReinforcementSpec(
        reinforcement_spec_id=f"extra-{owner_id}-{index}",
        proposal_id=owner_id,
        element_id=bar.element_id,
        mark=bar.original_mark,
        quantity=None,
        materialized_quantity=quantity,
        diameter_code=bar.diameter_code,
        role=bar.notes,
        source_text="barra sin especificación reconocida",
        missing=["unrecognized_bar"],
        state=ReconciliationState.UNRESOLVED,
        length_ok=_positive_length(bar),
    )


def _bar_spec(proposal: ElementProposal, bar: BarInstance, index: int) -> ReinforcementSpec:
    length_ok = _positive_length(bar)
    missing: list[str] = []
    if not bar.diameter_code:
        missing.append("diameter")
    if not length_ok:
        missing.append("cut_length")
    state = (
        ReconciliationState.MATERIALIZED
        if length_ok and diameter_is_known(bar.diameter_code) and bar.quantity > 0
        else ReconciliationState.UNRESOLVED
    )
    return ReinforcementSpec(
        reinforcement_spec_id=f"bar-{proposal.proposal_id}-{index}",
        proposal_id=proposal.proposal_id,
        element_id=bar.element_id,
        mark=bar.original_mark,
        quantity=bar.quantity,
        required_quantity=bar.quantity,
        materialized_quantity=bar.quantity,
        diameter_code=bar.diameter_code,
        role=bar.notes,
        source_text=bar.notes or proposal.source_text,
        source_handles=list(proposal.source_handles),
        location={
            "x_mm": proposal.location.x_mm,
            "y_mm": proposal.location.y_mm,
            "rotation_deg": proposal.location.rotation_deg,
        },
        missing=missing,
        state=state,
        length_ok=length_ok,
    )


def _digest(report: ReconciliationReport) -> str:
    payload = {
        "tampered": report.tampered,
        "specs": [spec.model_dump(mode="json") for spec in report.specs],
        "allocations": [item.model_dump(mode="json") for item in report.allocations],
        "corrections": report.corrections,
        "findings": [item.model_dump(mode="json") for item in report.findings],
    }
    raw = json.dumps(payload, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _finalize(report: ReconciliationReport) -> ReconciliationReport:
    report.unresolved_count = sum(
        1 for spec in report.specs if spec.state == ReconciliationState.UNRESOLVED
    )
    report.excluded_count = sum(
        1 for spec in report.specs if spec.state == ReconciliationState.EXCLUDED
    )
    report.materialized_count = sum(
        1 for spec in report.specs if spec.state == ReconciliationState.MATERIALIZED
    )
    report.corrected_count = sum(
        1 for spec in report.specs if spec.state == ReconciliationState.CORRECTED
    )
    report.approvable = report.unresolved_count == 0 and not report.tampered
    report.digest = _digest(report)
    return report


def reconcile(
    interpretation: InterpretationResult,
    approved: InterpretationResult,
    review: ReviewSession | None = None,
) -> ReconciliationReport:
    """Compara todo el acero reconocido con las barras que entrarían a la cartilla."""
    decisions = {
        decision.proposal_id: decision
        for decision in (review.decisions if review else [])
        if decision.proposal_id
    }
    reviewer = (review.reviewed_by if review else "") or ""
    recognized_ids = {
        proposal.proposal_id
        for proposal in interpretation.proposals
        if proposal.metadata.get("recognized")
    }
    specs: list[ReinforcementSpec] = []
    findings: list[ReconciliationFinding] = []
    for proposal in interpretation.proposals:
        specs.extend(specs_from_proposal(proposal))

    keys: dict[tuple[str, str, str, str, str], list[str]] = {}
    for spec in specs:
        key = (
            spec.proposal_id,
            spec.mark,
            spec.role,
            spec.diameter_code,
            spec.source_text,
        )
        keys.setdefault(key, []).append(spec.reinforcement_spec_id)
    duplicated = {spec_id for group in keys.values() if len(group) > 1 for spec_id in group}
    if duplicated:
        findings.append(
            ReconciliationFinding(
                code="duplicate_spec",
                message=(
                    "Hay especificaciones repetidas en el mismo elemento. "
                    "Ninguna absorbe las barras de la otra."
                ),
            )
        )

    for spec in specs:
        decision = decisions.get(spec.proposal_id)
        exclusion = _valid_exclusion(decision, spec.reinforcement_spec_id)
        if exclusion is not None:
            spec.state = ReconciliationState.EXCLUDED
            spec.missing = []
            spec.justification = exclusion.justification.strip()
            spec.reviewer = exclusion.reviewer.strip()
            spec.evidence = exclusion.evidence.strip()
            continue
        if _has_incomplete_exclusion(decision, spec.reinforcement_spec_id):
            findings.append(
                ReconciliationFinding(
                    code="exclusion_incomplete",
                    message=(
                        "La exclusión no tiene justificación, responsable y evidencia."
                    ),
                    reinforcement_spec_id=spec.reinforcement_spec_id,
                    element_id=spec.element_id,
                    proposal_id=spec.proposal_id,
                )
            )

    approved_by_id = {proposal.proposal_id: proposal for proposal in approved.proposals}
    pooled: list[tuple[str, BarInstance]] = []
    for proposal in approved.proposals:
        if proposal.proposal_id not in recognized_ids:
            continue
        for bar in proposal.bars:
            pooled.append((proposal.proposal_id, bar))
    assigned, length_ok, leftovers, allocations = _allocate(specs, pooled)
    _apply_assignment(specs, assigned, length_ok)

    original_geometry: dict[str, list[dict[str, object]]] = {}
    for proposal in interpretation.proposals:
        original_geometry.update(_original_geometry(proposal, specs))
    applied_corrections: list[dict[str, object]] = []

    for spec in specs:
        if spec.state == ReconciliationState.EXCLUDED:
            if spec.materialized_quantity > 0:
                spec.state = ReconciliationState.UNRESOLVED
                spec.missing = ["exclusion_contradicts_bars"]
                findings.append(
                    ReconciliationFinding(
                        code="exclusion_contradicts_bars",
                        message=(
                            "La especificación está excluida y aun así tiene barras "
                            "en la cartilla."
                        ),
                        reinforcement_spec_id=spec.reinforcement_spec_id,
                        element_id=spec.element_id,
                        proposal_id=spec.proposal_id,
                    )
                )
            continue
        decision = decisions.get(spec.proposal_id)
        if spec.reinforcement_spec_id in duplicated:
            spec.state = ReconciliationState.UNRESOLVED
            spec.missing = ["duplicate_spec"]
            continue
        satisfied = _satisfied(spec)
        approved_geometry = [
            item.geometry
            for item in allocations
            if item.reinforcement_spec_id == spec.reinforcement_spec_id
        ]
        was_complete = spec.reinforcement_spec_id in original_geometry
        same_geometry = approved_geometry == original_geometry.get(
            spec.reinforcement_spec_id
        )
        if satisfied and was_complete and same_geometry:
            spec.state = ReconciliationState.MATERIALIZED
            spec.missing = []
            continue
        if (
            satisfied
            and decision is not None
            and decision.status == DecisionStatus.CORRECTED
        ):
            status, history = _correction_status(decision, spec, allocations, reviewer)
            if status == "ok" and history:
                spec.state = ReconciliationState.CORRECTED
                spec.missing = []
                active_ids = [
                    item.correction_id
                    for item in history
                    if item.status == "active" and item.correction_id
                ]
                for item in allocations:
                    if item.reinforcement_spec_id == spec.reinforcement_spec_id and active_ids:
                        item.correction_id = active_ids[0]
                for item in history:
                    applied_corrections.append(item.model_dump(mode="json"))
                findings.append(
                    ReconciliationFinding(
                        code="correction_verified",
                        message=(
                            "La corrección coincide con el diámetro, la cantidad "
                            "y la longitud de las barras asignadas."
                        ),
                        reinforcement_spec_id=spec.reinforcement_spec_id,
                        element_id=spec.element_id,
                        proposal_id=spec.proposal_id,
                    )
                )
                continue
            code = (
                "correction_mismatch" if status == "mismatch" else "correction_undocumented"
            )
            spec.state = ReconciliationState.UNRESOLVED
            spec.missing = [code]
            findings.append(
                ReconciliationFinding(
                    code=code,
                    message=(
                        "La corrección no coincide con las barras materializadas."
                        if status == "mismatch"
                        else "La corrección no documenta responsable, evidencia y longitud."
                    ),
                    reinforcement_spec_id=spec.reinforcement_spec_id,
                    element_id=spec.element_id,
                    proposal_id=spec.proposal_id,
                )
            )
            continue
        spec.state = ReconciliationState.UNRESOLVED
        spec.missing = _gaps(spec)
        if decision is not None and decision.acknowledge_assumptions:
            findings.append(
                ReconciliationFinding(
                    code="acknowledgement_does_not_resolve",
                    message=(
                        "Reconocer el supuesto no completa la longitud, la cantidad "
                        "ni el diámetro."
                    ),
                    reinforcement_spec_id=spec.reinforcement_spec_id,
                    element_id=spec.element_id,
                    proposal_id=spec.proposal_id,
                )
            )

    for index, (owner_id, bar, quantity) in enumerate(leftovers):
        if owner_id not in recognized_ids:
            continue
        specs.append(_extra_spec(owner_id, bar, quantity, index))
        findings.append(
            ReconciliationFinding(
                code="extra_bar",
                message="Hay barras que no pertenecen a ninguna especificación reconocida.",
                element_id=bar.element_id,
                proposal_id=owner_id,
            )
        )

    for proposal in approved.proposals:
        if proposal.proposal_id in recognized_ids:
            continue
        for index, bar in enumerate(proposal.bars):
            specs.append(_bar_spec(proposal, bar, index))

    # Una propuesta reconocida que no está en el conjunto aprobado y no fue
    # excluida sigue pendiente, aunque arriba ya haya quedado UNRESOLVED.
    for spec in specs:
        if spec.proposal_id in approved_by_id:
            continue
        if spec.state == ReconciliationState.EXCLUDED:
            continue
        if spec.state == ReconciliationState.MATERIALIZED:
            spec.state = ReconciliationState.UNRESOLVED
            spec.materialized_quantity = 0
            spec.length_ok = False
            spec.missing = _gaps(spec)

    report = ReconciliationReport(
        specs=specs,
        findings=findings,
        allocations=allocations,
        corrections=applied_corrections,
    )
    stored = [
        value
        for value in (
            interpretation.spec_inventory_hash,
            review.spec_inventory_hash if review else "",
        )
        if value
    ]
    live = inventory_hash(interpretation)
    if stored and any(value != live for value in stored):
        report.tampered = True
        report.findings.append(
            ReconciliationFinding(
                code="inventory_tampered",
                message=(
                    "El inventario actual no coincide con la huella guardada "
                    "al abrir la revisión."
                ),
            )
        )
    return _finalize(report)


def render_reconciliation_note(report: ReconciliationReport) -> str:
    lines = [
        (
            f"{TOKEN} digest={report.digest} "
            f"approvable={'1' if report.approvable else '0'} "
            f"unresolved={report.unresolved_count} "
            f"excluded={report.excluded_count} "
            f"materialized={report.materialized_count} "
            f"corrected={report.corrected_count}"
        )
    ]
    if report.excluded_count:
        lines.append(
            "Alcance de la cartilla: no incorpora todo el acero reconocido. "
            "Las exclusiones siguientes están autorizadas y no equivalen a barras."
        )
        for spec in report.specs:
            if spec.state != ReconciliationState.EXCLUDED:
                continue
            lines.append(
                "EXCLUIDA "
                f"{spec.element_id} {spec.mark} ({spec.reinforcement_spec_id}): "
                f"{spec.justification} Responsable: {spec.reviewer}. "
                f"Evidencia: {spec.evidence}."
            )
    elif report.approvable:
        lines.append(
            "Alcance de la cartilla: cada especificación reconocida quedó "
            "materializada o corregida."
        )
    else:
        lines.append(
            "Alcance de la cartilla: incompleto. Hay especificaciones reconocidas "
            "sin destino. No autoriza fabricación."
        )
        for spec in report.specs:
            if spec.state != ReconciliationState.UNRESOLVED:
                continue
            detail = ", ".join(spec.missing) or "sin destino"
            lines.append(
                "PENDIENTE "
                f"{spec.element_id} {spec.mark} ({spec.reinforcement_spec_id}): {detail}."
            )
    return "\n".join(lines)


def reconciliation_manifest(
    report: ReconciliationReport,
    interpretation: InterpretationResult | None = None,
    schedule: Schedule | None = None,
) -> dict[str, object]:
    """Manifiesto canónico. No sustituye al HMAC: entra en la huella y en el sello v3."""
    provenance = dict(schedule.provenance or {}) if schedule is not None else {}
    return {
        "schema": "despiece.reconciliation_manifest.v1",
        "inventory_hash": inventory_hash(interpretation) if interpretation is not None else "",
        "reconciliation_digest": report.digest,
        "schedule_id": str(provenance.get("original_schedule_id") or ""),
        "session_id": str(provenance.get("source_session_id") or ""),
        "project_id": str(
            provenance.get("project_id")
            or (schedule.project_code if schedule is not None else "")
            or (schedule.project_name if schedule is not None else "")
        ),
        "origin_type": str(
            (schedule.origin_type if schedule is not None else "")
            or provenance.get("origin_type")
            or ""
        ),
        "approvable": report.approvable,
        "tampered": report.tampered,
        "specs": [
            {
                "reinforcement_spec_id": spec.reinforcement_spec_id,
                "proposal_id": spec.proposal_id,
                "element_id": spec.element_id,
                "mark": spec.mark,
                "state": spec.state.value,
                "diameter_code": spec.diameter_code,
                "figure_code": spec.figure_code,
                "role": spec.role,
                "quantity": spec.quantity,
                "required_quantity": spec.required_quantity,
                "materialized_quantity": spec.materialized_quantity,
                "spacing_m": spec.spacing_m,
                "missing": list(spec.missing),
                "source_handles": list(spec.source_handles),
                "justification": spec.justification,
                "reviewer": spec.reviewer,
                "evidence": spec.evidence,
            }
            for spec in report.specs
        ],
        "allocations": [item.model_dump(mode="json") for item in report.allocations],
        "corrections": list(report.corrections),
    }


def manifest_hash(manifest: dict[str, object]) -> str:
    raw = json.dumps(manifest, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def commit_reconciliation(
    schedule: Schedule,
    report: ReconciliationReport,
    interpretation: InterpretationResult | None = None,
) -> None:
    """Guarda el manifiesto estructurado y un resumen legible en las notas."""
    schedule.reconciliation_manifest = reconciliation_manifest(
        report, interpretation, schedule
    )
    note = render_reconciliation_note(report)
    previous = schedule.notes or ""
    if TOKEN in previous:
        head = previous.split(TOKEN)[0].rstrip()
        schedule.notes = f"{head}\n{note}".strip() if head else note
        return
    schedule.notes = f"{previous.rstrip()}\n{note}".strip() if previous.strip() else note


def _manifest_unresolved(manifest: dict[str, object]) -> bool:
    if manifest.get("approvable") is False:
        return True
    specs = manifest.get("specs") or []
    if isinstance(specs, list):
        for spec in specs:
            if isinstance(spec, dict) and spec.get("state") == ReconciliationState.UNRESOLVED.value:
                return True
    return False


def _assert_report_consistent(reconciliation: ReconciliationReport) -> None:
    if reconciliation.digest != _digest(reconciliation):
        raise ReviewValidationError(
            "RECONCILIATION_TAMPERED: el informe de conciliación fue alterado."
        )
    actual = sum(
        1 for spec in reconciliation.specs if spec.state == ReconciliationState.UNRESOLVED
    )
    if reconciliation.unresolved_count != actual or reconciliation.approvable != (
        actual == 0 and not reconciliation.tampered
    ):
        raise ReviewValidationError(
            "RECONCILIATION_TAMPERED: el informe no coincide con sus especificaciones."
        )
    if not reconciliation.approvable or actual:
        raise ReconciliationBlocked(reconciliation)


def _assert_manifest_matches(
    schedule: Schedule,
    reconciliation: ReconciliationReport,
    interpretation: InterpretationResult | None,
) -> None:
    stored = schedule.reconciliation_manifest or {}
    if not stored:
        raise ReviewValidationError(
            "RECONCILIATION_REQUIRED: falta el manifiesto de conciliación de esta cartilla."
        )
    if _manifest_unresolved(stored):
        raise ReviewValidationError(
            "RECONCILIATION_UNRESOLVED: el manifiesto declara especificaciones pendientes. "
            "Las notas no autorizan el sello."
        )
    if stored.get("reconciliation_digest") != reconciliation.digest:
        raise ReviewValidationError(
            "RECONCILIATION_TAMPERED: el manifiesto no corresponde a la conciliación actual."
        )
    if interpretation is not None and stored.get("inventory_hash") != inventory_hash(
        interpretation
    ):
        raise ReviewValidationError(
            "RECONCILIATION_TAMPERED: el manifiesto no corresponde al inventario actual."
        )
    provenance = dict(schedule.provenance or {})
    schedule_id = str(provenance.get("original_schedule_id") or "")
    stored_schedule = str(stored.get("schedule_id") or "")
    if schedule_id and stored_schedule and schedule_id != stored_schedule:
        raise ReviewValidationError(
            "RECONCILIATION_TAMPERED: el manifiesto pertenece a otra cartilla."
        )
    session_id = str(provenance.get("source_session_id") or "")
    stored_session = str(stored.get("session_id") or "")
    if session_id and stored_session and session_id != stored_session:
        raise ReviewValidationError(
            "RECONCILIATION_TAMPERED: el manifiesto pertenece a otra sesión."
        )
    stored_origin = str(stored.get("origin_type") or "")
    if stored_origin and schedule.origin_type and stored_origin != schedule.origin_type:
        raise ReviewValidationError(
            "RECONCILIATION_TAMPERED: el manifiesto no corresponde al origen de la cartilla."
        )


def assert_can_seal(
    schedule: Schedule,
    *,
    reconciliation: ReconciliationReport | None = None,
    interpretation: InterpretationResult | None = None,
    review: ReviewSession | None = None,
    approved: InterpretationResult | None = None,
) -> None:
    """Se ejecuta antes del HMAC. Las notas no autorizan. Un pendiente no firma."""
    from despiece.validation.origin import (
        assert_provenance,
        is_derived,
        provenance_authorizes_approval,
    )

    assert_provenance(schedule)
    if not provenance_authorizes_approval(schedule):
        raise ReviewValidationError(
            "PROVENANCE_REQUIRED: la cartilla no tiene un origen firmado al crearla. "
            "No se aprueba un documento sin procedencia verificable, ni se migra en silencio. "
            "Quitar origin_type y el registro no lo convierte en un BBS histórico. "
            "Vuelva a importar el archivo de origen o la interpretación."
        )
    derived = is_derived(schedule)
    stored = schedule.reconciliation_manifest or {}

    if derived and interpretation is None:
        if reconciliation is not None:
            _assert_report_consistent(reconciliation)
            if stored and stored.get("reconciliation_digest") != reconciliation.digest:
                raise ReviewValidationError(
                    "RECONCILIATION_TAMPERED: el informe no corresponde "
                    "al manifiesto de esta cartilla."
                )
            if stored and _manifest_unresolved(stored):
                raise ReviewValidationError(
                    "RECONCILIATION_TAMPERED: el manifiesto declara pendientes "
                    "y el informe presentado no."
                )
        if _manifest_unresolved(stored):
            raise ReviewValidationError(
                "RECONCILIATION_UNRESOLVED: el manifiesto declara especificaciones "
                "pendientes. Las notas no autorizan el sello."
            )
        raise ReviewValidationError(
            "RECONCILIATION_REQUIRED: la cartilla deriva de una interpretación "
            "y la aprobación no recibió la interpretación y la conciliación vigentes."
        )

    if derived:
        fresh = reconcile(
            interpretation,
            approved if approved is not None else interpretation,
            review,
        )
        if reconciliation is not None and reconciliation.digest != fresh.digest:
            raise ReconciliationBlocked(fresh)
        _assert_report_consistent(fresh)
        _assert_manifest_matches(schedule, fresh, interpretation)
        return

    if interpretation is not None:
        fresh = reconcile(
            interpretation,
            approved if approved is not None else interpretation,
            review,
        )
        if reconciliation is not None and reconciliation.digest != fresh.digest:
            raise ReconciliationBlocked(fresh)
        reconciliation = fresh

    if reconciliation is None:
        if stored and _manifest_unresolved(stored):
            raise ReviewValidationError(
                "RECONCILIATION_UNRESOLVED: el manifiesto declara especificaciones "
                "pendientes. Las notas no autorizan el sello."
            )
        if stored:
            raise ReviewValidationError(
                "RECONCILIATION_REQUIRED: hay un manifiesto y la aprobación "
                "no reconstruyó la conciliación."
            )
        return

    _assert_report_consistent(reconciliation)
    if stored:
        _assert_manifest_matches(schedule, reconciliation, interpretation)
