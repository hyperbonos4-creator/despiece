"""Pipeline: DrawingSnapshot → propuestas de despiece → cartilla."""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from pathlib import Path

from despiece.cad.importer import import_drawing
from despiece.cad.units import (
    ASSOCIATION_RADIUS_MM,
    GEOMETRY_CONTACT_MM,
    LEADER_LANDING_TOLERANCE_MM,
    LENGTH_TOLERANCE_MM,
    SPAN_MAX_MM,
    SPAN_MIN_MM,
    resolve_unit_scale,
    text_length_to_mm,
    to_mm,
)
from despiece.intelligence.annotations import (
    ParsedAnnotation,
    parse_annotation,
    reinforcement_records,
)
from despiece.intelligence.association import attach_detail_notes
from despiece.intelligence.beam import BeamDefaults, dedupe_warnings, propose_beam_despiece
from despiece.intelligence.column import ColumnDefaults, propose_column_despiece
from despiece.intelligence.foundation import FoundationDefaults, propose_footing_despiece
from despiece.intelligence.safety import resolve_confidence
from despiece.intelligence.slab import SlabDefaults, propose_slab_despiece
from despiece.models.drawing import DrawingEntity, DrawingSnapshot, UnitScale
from despiece.models.identity import assign_identities, stamp_proposal
from despiece.models.proposal import (
    Confidence,
    ElementProposal,
    InterpretationResult,
    ProposalWarning,
    WarningCode,
)
from despiece.models.reconciliation import stamp_inventory_hash
from despiece.models.schedule import Schedule
from despiece.schedule.builder import build_schedule

_LENGTH_NEAR_RE = re.compile(
    r"(?:L\s*=\s*|H\s*=\s*|LONG(?:ITUD)?\s*=?\s*|ALTURA\s*=?\s*)(\d+(?:[.,]\d+)?)\s*(m|cm|mm)?",
    re.IGNORECASE,
)

# Capas donde una luz puede ser candidata. La capa no demuestra pertenencia.
_SPAN_LAYERS = frozenset({"ESTRUCTURA", "ACERO", "VIGAS", "COLUMNAS", "0"})


@dataclass
class _Anchor:
    points: list[tuple[float, float, float]]
    length_mm: float
    entity_id: str
    layer: str
    block: str


@dataclass
class _Leader:
    points: list[tuple[float, float, float]]
    entity_id: str


@dataclass
class _Note:
    entity: DrawingEntity
    element_id: str


@dataclass
class _SpanDecision:
    span_m: float | None
    length_source: str
    ambiguous: bool
    length_link: str
    candidate_length_m: float | None = None
    candidate_count: int = 0
    candidate_distance_mm: float | None = None
    candidate_entities: str = ""
    candidate_layers: str = ""
    link_evidence: str = ""
    linked_entity: str = ""
    claimed_by: str = ""
    overlap: bool = False


def interpret_drawing(
    drawing: DrawingSnapshot,
    *,
    project_name: str | None = None,
    beam_defaults: BeamDefaults | None = None,
    column_defaults: ColumnDefaults | None = None,
    slab_defaults: SlabDefaults | None = None,
    footing_defaults: FoundationDefaults | None = None,
    defaults: BeamDefaults | None = None,  # compat
) -> InterpretationResult:
    """
    Interpreta textos del plano y propone despiece de vigas, columnas, losas y zapatas.
    """
    if defaults is not None and beam_defaults is None:
        beam_defaults = defaults

    texts = _all_texts(drawing)
    record = resolve_unit_scale(drawing)
    anchors = _collect_anchors(drawing, record)
    leaders = _collect_leaders(drawing)

    proposals = []
    unmatched: list[str] = []
    notes: list[tuple[_Note, ParsedAnnotation]] = []

    for entity in texts:
        text = entity.text or ""
        parsed = parse_annotation(text)

        if _LENGTH_NEAR_RE.fullmatch(text.strip()) or (
            _LENGTH_NEAR_RE.search(text)
            and not parsed.element_id
            and not parsed.stirrups
            and not parsed.bottom_bars
            and not parsed.top_bars
            and not parsed.other_bars
        ):
            continue

        if not parsed.is_structural_like:
            unmatched.append(text)
            continue
        notes.append((_Note(entity, parsed.element_id or entity.id), parsed))

    absorbed, extras, association_evidence, pending = attach_detail_notes(
        notes, drawing, record
    )
    note_by_id = {item.entity.id: item for item, _parsed in notes}
    proposed = {
        item.entity.id: _proposed_links(item.entity, anchors, leaders, record)
        for item, _parsed in notes
    }
    owners: dict[str, set[str]] = {}
    for text_id, linked in proposed.items():
        for anchor in linked:
            owners.setdefault(anchor.entity_id, set()).add(text_id)

    for item, parsed in notes:
        if item.entity.id in absorbed:
            continue
        if not parsed.element_id and _has_reinforcement(parsed):
            unmatched.append(item.entity.text or "")
            continue
        decision = _decide_span(
            item,
            parsed.length_m,
            anchors,
            record,
            proposed.get(item.entity.id, []),
            owners,
            note_by_id,
        )
        # El parser de anotaciones no decide la unidad del archivo.
        parsed.length_m = decision.span_m
        entity = item.entity

        attached = extras.get(entity.id, [])
        source_refs = [entity.id, *[note.entity.id for note in attached]]
        if attached:
            parsed.raw = " | ".join(
                [parsed.raw, *[note.entity.text or "" for note in attached]]
            )
        if parsed.element_type == "columna":
            proposal = propose_column_despiece(
                parsed,
                height_m=decision.span_m,
                source_refs=source_refs,
                defaults=column_defaults,
            )
        elif parsed.element_type == "losa":
            proposal = propose_slab_despiece(
                parsed,
                source_refs=source_refs,
                defaults=slab_defaults,
            )
        elif parsed.element_type == "zapata":
            proposal = propose_footing_despiece(
                parsed,
                source_refs=source_refs,
                defaults=footing_defaults,
            )
        else:
            if parsed.element_type != "viga" and not parsed.bottom_bars and not parsed.top_bars:
                parsed.element_type = "viga"
            proposal = propose_beam_despiece(
                parsed,
                length_m=decision.span_m,
                source_refs=source_refs,
                defaults=beam_defaults,
            )
        handles = [
            str(ref.attributes.get("handle") or "")
            for ref in [entity, *[note.entity for note in attached]]
        ]
        proposal.metadata["source_handles"] = [handle for handle in handles if handle]
        proposal.source_handles = list(proposal.metadata["source_handles"])
        proposal.metadata["recognized"] = reinforcement_records(parsed)
        proposal.metadata["associations"] = association_evidence.get(entity.id, [])

        stamp_proposal(proposal, entity, record, drawing)
        _stamp_units(proposal, record, decision)
        proposal.warnings = dedupe_warnings(proposal.warnings)
        if not proposal.bars and not parsed.element_id:
            unmatched.append(entity.text or "")
            continue
        proposals.append(proposal)

    assign_identities(proposals)
    name = project_name or Path(drawing.source_path).stem
    factor = "sin factor" if record.factor_to_mm is None else f"{record.factor_to_mm:g}"
    result = InterpretationResult(
        project_name=name,
        proposals=proposals,
        unmatched_texts=unmatched,
        pending_associations=pending,
        notes=(
            "Interpretación asistida (vigas/columnas/losas/zapatas) a partir de textos CAD. "
            "Requiere revisión del ingeniero. "
            f"Unidad original: {record.original_unit}; factor a mm: {factor}; "
            f"origen: {record.source}; fiable: {'sí' if record.reliable else 'no'}."
        ),
    )
    stamp_inventory_hash(result)
    return result


def interpret_file(
    path: str | Path,
    *,
    project_name: str | None = None,
    beam_defaults: BeamDefaults | None = None,
    column_defaults: ColumnDefaults | None = None,
    slab_defaults: SlabDefaults | None = None,
    footing_defaults: FoundationDefaults | None = None,
    defaults: BeamDefaults | None = None,
) -> tuple[DrawingSnapshot, InterpretationResult]:
    drawing = import_drawing(path)
    result = interpret_drawing(
        drawing,
        project_name=project_name,
        beam_defaults=beam_defaults,
        column_defaults=column_defaults,
        slab_defaults=slab_defaults,
        footing_defaults=footing_defaults,
        defaults=defaults,
    )
    return drawing, result


class ScheduleBuildError(Exception):
    """La cartilla no se arma porque una barra no tiene un dato verificable."""

    def __init__(
        self,
        message: str,
        *,
        element_id: str = "",
        source_text: str = "",
        diameter_code: str = "",
    ) -> None:
        super().__init__(message)
        self.element_id = element_id
        self.source_text = source_text
        self.diameter_code = diameter_code


def schedule_from_interpretation(
    result: InterpretationResult,
    *,
    project_code: str = "",
    prepared_by: str = "despiece-engine",
    supplier: str = "",
    status: str = "draft",
    source_file: str | None = None,
) -> Schedule:
    for proposal in result.proposals:
        for bar in proposal.bars:
            try:
                bar.diameter()
            except ValueError as exc:
                raise ScheduleBuildError(
                    str(exc),
                    element_id=proposal.element_id,
                    source_text=proposal.source_text,
                    diameter_code=bar.diameter_code,
                ) from exc
    try:
        schedule = build_schedule(
            result.all_bars,
            project_name=result.project_name or "Interpretación CAD",
            project_code=project_code,
            prepared_by=prepared_by,
            supplier=supplier,
        )
    except ValueError as exc:
        raise ScheduleBuildError(str(exc)) from exc
    schedule.status = status
    schedule.notes = result.notes
    from despiece.models.reconciliation import inventory_hash
    from despiece.validation.origin import ORIGIN_DERIVED, attach_provenance

    cad_refs: list[str] = []
    for proposal in result.proposals:
        cad_refs.extend(str(item) for item in proposal.source_handles if item)
        cad_refs.extend(str(item) for item in proposal.source_refs if item)
    source_sha = ""
    source_name = ""
    if source_file:
        from despiece.validation.artifacts import sha256_file

        source_path = Path(source_file)
        if source_path.is_file():
            source_sha = sha256_file(source_path)
            source_name = source_path.name
    attach_provenance(
        schedule,
        origin_type=ORIGIN_DERIVED,
        source_interpretation_id=result.spec_inventory_hash or inventory_hash(result),
        project_id=project_code or result.project_name or "",
        cad_refs=cad_refs,
        reconciliation_required=True,
        source_file_sha256=source_sha,
        source_file_name=source_name,
    )
    return schedule


def _has_reinforcement(parsed: ParsedAnnotation) -> bool:
    return bool(parsed.bottom_bars or parsed.top_bars or parsed.other_bars or parsed.stirrups)


def _all_texts(drawing: DrawingSnapshot) -> list[DrawingEntity]:
    """Textos del espacio modelo y los que viven dentro de un bloque."""
    texts = [entity for entity in drawing.texts if entity.text and entity.text.strip()]
    for entity in drawing.entities:
        if entity.kind != "block_ref":
            continue
        block_name = str(entity.attributes.get("name") or "")
        for raw in entity.attributes.get("block_texts") or []:
            wording = str(raw.get("text") or "").strip()
            if not wording:
                continue
            points = _as_points(raw.get("points") or [])
            if not points:
                continue
            texts.append(
                DrawingEntity(
                    id=str(raw.get("id") or f"{entity.id}:text"),
                    kind="text",
                    layer=str(raw.get("layer") or "0"),
                    points=points,
                    text=wording,
                    attributes={
                        "block": str(raw.get("block") or block_name),
                        "height": raw.get("height") or 0,
                        "rotation": raw.get("rotation") or 0,
                    },
                )
            )
    return texts


def _collect_anchors(drawing: DrawingSnapshot, record: UnitScale) -> list[_Anchor]:
    """Luces geométricas en milímetros. Sin factor fiable no hay anclas."""
    if not record.reliable:
        return []
    anchors: list[_Anchor] = []
    for entity in drawing.entities:
        if entity.kind == "line" and entity.points and "length" in entity.attributes:
            anchor = _anchor_from(
                entity.points,
                float(entity.attributes["length"]),
                entity.layer,
                entity.id,
                "",
                record,
            )
            if anchor is not None:
                anchors.append(anchor)
        elif entity.kind == "polyline" and len(entity.points) >= 2:
            anchor = _anchor_from(
                entity.points,
                _bbox_span(entity.points),
                entity.layer,
                entity.id,
                "",
                record,
            )
            if anchor is not None:
                anchors.append(anchor)
        elif entity.kind == "block_ref":
            for raw in entity.attributes.get("members") or []:
                points = _as_points(raw.get("points") or [])
                if len(points) < 2 or "length" not in raw:
                    continue
                anchor = _anchor_from(
                    points,
                    float(raw["length"]),
                    str(raw.get("layer") or "0"),
                    str(raw.get("id") or entity.id),
                    str(raw.get("block") or entity.attributes.get("name") or ""),
                    record,
                )
                if anchor is not None:
                    anchors.append(anchor)
    return anchors


def _anchor_from(
    points: list[tuple[float, float, float]],
    length_drawing: float,
    layer: str,
    entity_id: str,
    block: str,
    record: UnitScale,
) -> _Anchor | None:
    if layer.upper() not in _SPAN_LAYERS:
        return None
    length_mm = to_mm(length_drawing, record)
    if length_mm is None or not (SPAN_MIN_MM <= length_mm <= SPAN_MAX_MM):
        return None
    return _Anchor(
        points=_as_points(points),
        length_mm=length_mm,
        entity_id=entity_id,
        layer=layer,
        block=block,
    )


def _collect_leaders(drawing: DrawingSnapshot) -> list[_Leader]:
    leaders: list[_Leader] = []
    for entity in drawing.entities:
        if entity.kind != "leader" or len(entity.points) < 2:
            continue
        leaders.append(_Leader(points=_as_points(entity.points), entity_id=entity.id))
    return leaders


def _token_to_mm(value: float, unit: str | None, record: UnitScale) -> float | None:
    """Unidad escrita en el texto, o unidad del dibujo si el número no la trae."""
    if unit:
        return text_length_to_mm(value, unit)
    return to_mm(value, record)


def _proposed_links(
    entity: DrawingEntity,
    anchors: list[_Anchor],
    leaders: list[_Leader],
    record: UnitScale,
) -> list[_Anchor]:
    """Vínculos con evidencia: líder que toca el trazo, o el mismo bloque.

    El radio de 5 m no entra aquí. Una distancia no es un vínculo.
    """
    if not record.reliable or not entity.points:
        return []
    found: list[_Anchor] = []
    seen: set[str] = set()
    text_point = entity.points[0]
    block = str(entity.attributes.get("block") or "")

    for leader in leaders:
        landing_mm = to_mm(math_dist(text_point, leader.points[-1]), record)
        if landing_mm is None or landing_mm > LEADER_LANDING_TOLERANCE_MM:
            continue
        arrow = leader.points[0]
        for anchor in anchors:
            gap_mm = to_mm(_closest_distance(arrow, anchor.points), record)
            if gap_mm is None or gap_mm > GEOMETRY_CONTACT_MM:
                continue
            if anchor.entity_id in seen:
                continue
            seen.add(anchor.entity_id)
            found.append(anchor)

    if block:
        block_hits = [anchor for anchor in anchors if anchor.block == block]
        lengths = [anchor.length_mm for anchor in block_hits]
        # Un bloque con varias luces distintas no elige una.
        if lengths and max(lengths) - min(lengths) <= LENGTH_TOLERANCE_MM:
            for anchor in block_hits:
                if anchor.entity_id in seen:
                    continue
                seen.add(anchor.entity_id)
                found.append(anchor)
    return found


def _decide_span(
    note: _Note,
    parsed_length_m: float | None,
    anchors: list[_Anchor],
    record: UnitScale,
    linked: list[_Anchor],
    owners: dict[str, set[str]],
    note_by_id: dict[str, _Note],
) -> _SpanDecision:
    """Adopta la luz solo si el propio texto la declara o si hay un vínculo.

    La geometría dentro del radio queda candidata. No pasa a las barras.
    """
    del parsed_length_m
    text = note.entity.text or ""
    match = _LENGTH_NEAR_RE.search(text)
    if match:
        length_mm = _token_to_mm(
            float(match.group(1).replace(",", ".")),
            match.group(2),
            record,
        )
        if length_mm is None:
            return _SpanDecision(None, "unreliable", False, "none")
        source = "text" if match.group(2) else "text_drawing_units"
        return _SpanDecision(
            length_mm / 1000.0,
            source,
            False,
            "text",
        )

    point = note.entity.points[0] if note.entity.points else None
    confirmed = [
        anchor
        for anchor in linked
        if owners.get(anchor.entity_id, set()) == {note.entity.id}
    ]
    contested = [
        anchor
        for anchor in linked
        if len(owners.get(anchor.entity_id, set())) > 1
    ]
    nearby = _nearby(point, anchors, record)
    evidence = ""
    if confirmed and not contested:
        evidence = _link_evidence(note.entity, confirmed)
        lengths = [anchor.length_mm for anchor in confirmed]
        if max(lengths) - min(lengths) <= LENGTH_TOLERANCE_MM:
            chosen = confirmed[0]
            return _candidate_fields(
                _SpanDecision(
                    span_m=chosen.length_mm / 1000.0,
                    length_source="geometry",
                    ambiguous=False,
                    length_link="linked",
                    link_evidence=evidence,
                    linked_entity=chosen.entity_id,
                ),
                nearby,
                note,
                owners,
                note_by_id,
                record,
            )
        return _candidate_fields(
            _SpanDecision(None, "ambiguous", True, "none"),
            nearby,
            note,
            owners,
            note_by_id,
            record,
        )

    if contested:
        return _candidate_fields(
            _SpanDecision(None, "ambiguous", True, "none"),
            nearby,
            note,
            owners,
            note_by_id,
            record,
        )

    if not nearby:
        return _SpanDecision(None, "missing", False, "none")

    lengths = [anchor.length_mm for anchor, _dist in nearby]
    if max(lengths) - min(lengths) > LENGTH_TOLERANCE_MM:
        return _candidate_fields(
            _SpanDecision(None, "ambiguous", True, "none"),
            nearby,
            note,
            owners,
            note_by_id,
            record,
        )

    return _candidate_fields(
        _SpanDecision(
            span_m=None,
            length_source="candidate",
            ambiguous=False,
            length_link="candidate",
            candidate_length_m=lengths[0] / 1000.0,
        ),
        nearby,
        note,
        owners,
        note_by_id,
        record,
    )


def _link_evidence(entity: DrawingEntity, confirmed: list[_Anchor]) -> str:
    block = str(entity.attributes.get("block") or "")
    if block and all(anchor.block == block for anchor in confirmed):
        return "block"
    return "leader"


def _candidate_fields(
    decision: _SpanDecision,
    nearby: list[tuple[_Anchor, float]],
    note: _Note,
    owners: dict[str, set[str]],
    note_by_id: dict[str, _Note],
    record: UnitScale,
) -> _SpanDecision:
    if not nearby:
        return decision
    ordered = sorted(nearby, key=lambda item: (item[1], item[0].entity_id))
    decision.candidate_count = len(ordered)
    decision.candidate_distance_mm = ordered[0][1]
    decision.candidate_entities = ",".join(anchor.entity_id for anchor, _dist in ordered)
    layers = []
    for anchor, _dist in ordered:
        if anchor.layer not in layers:
            layers.append(anchor.layer)
    decision.candidate_layers = ",".join(layers)
    decision.overlap = _any_overlap([anchor for anchor, _dist in ordered], record)
    if decision.length_link == "candidate" and decision.candidate_length_m is None:
        lengths = [anchor.length_mm for anchor, _dist in ordered]
        if max(lengths) - min(lengths) <= LENGTH_TOLERANCE_MM:
            decision.candidate_length_m = lengths[0] / 1000.0
    if decision.length_link != "linked":
        decision.claimed_by = _claimed_by(ordered, note, owners, note_by_id)
    return decision


def _claimed_by(
    ordered: list[tuple[_Anchor, float]],
    note: _Note,
    owners: dict[str, set[str]],
    note_by_id: dict[str, _Note],
) -> str:
    for anchor, _dist in ordered:
        others = owners.get(anchor.entity_id, set()) - {note.entity.id}
        if not others:
            continue
        names = sorted({note_by_id[item].element_id for item in others if item in note_by_id})
        if names:
            return ",".join(names)
    return ""


def _nearby(
    point: tuple[float, float, float] | None,
    anchors: list[_Anchor],
    record: UnitScale,
) -> list[tuple[_Anchor, float]]:
    """Geometría a menos del radio, medida al punto más cercano del trazo."""
    if point is None or not record.reliable:
        return []
    found: list[tuple[_Anchor, float]] = []
    for anchor in anchors:
        dist_mm = to_mm(_closest_distance(point, anchor.points), record)
        if dist_mm is None or dist_mm >= ASSOCIATION_RADIUS_MM:
            continue
        found.append((anchor, dist_mm))
    return found


def _any_overlap(anchors: list[_Anchor], record: UnitScale) -> bool:
    if not record.reliable:
        return False
    for index, left in enumerate(anchors):
        for right in anchors[index + 1 :]:
            gap_mm = to_mm(_geometry_gap(left.points, right.points), record)
            if gap_mm is not None and gap_mm <= GEOMETRY_CONTACT_MM:
                return True
    return False


def _stamp_units(
    proposal: ElementProposal,
    record: UnitScale,
    decision: _SpanDecision,
) -> None:
    proposal.metadata["length_source"] = decision.length_source
    proposal.metadata["length_link"] = decision.length_link
    proposal.metadata["link_evidence"] = decision.link_evidence
    proposal.metadata["linked_entity"] = decision.linked_entity
    proposal.metadata["unit_original"] = record.original_unit
    proposal.metadata["unit_factor_to_mm"] = record.factor_to_mm
    proposal.metadata["unit_source"] = record.source
    proposal.metadata["unit_reliable"] = record.reliable
    proposal.metadata["candidate_count"] = decision.candidate_count
    proposal.metadata["candidate_length_m"] = decision.candidate_length_m
    proposal.metadata["candidate_distance_mm"] = decision.candidate_distance_mm
    proposal.metadata["candidate_entities"] = decision.candidate_entities
    proposal.metadata["candidate_layers"] = decision.candidate_layers
    proposal.metadata["claimed_by"] = decision.claimed_by
    proposal.metadata["candidate_overlap"] = decision.overlap
    if decision.span_m is not None and decision.length_source in {
        "geometry",
        "text",
        "text_drawing_units",
    }:
        proposal.metadata["length_m"] = decision.span_m

    if decision.ambiguous:
        proposal.warnings.append(
            ProposalWarning(
                code=WarningCode.AMBIGUOUS_GEOMETRY,
                message=(
                    "Hay longitudes distintas cerca del texto; no se adopta ninguna "
                    "como medida del elemento."
                ),
                field="length_m",
            )
        )
        _clear_untrusted_length(proposal)

    if decision.length_link == "candidate":
        distance = decision.candidate_distance_mm
        distance_txt = "dentro del radio" if distance is None else f"a {distance:.0f} mm"
        owned = (
            f" Esa geometría está vinculada a {decision.claimed_by}."
            if decision.claimed_by
            else ""
        )
        piled = (
            " Hay trazos superpuestos; coincidir en el plano no vincula la luz al texto."
            if decision.overlap
            else ""
        )
        shown = ""
        if decision.candidate_length_m is not None:
            shown = f" Candidata: {decision.candidate_length_m:.3f} m."
        proposal.warnings.append(
            ProposalWarning(
                code=WarningCode.PROXIMITY_ONLY,
                message=(
                    f"La geometría está {distance_txt} "
                    f"(radio {ASSOCIATION_RADIUS_MM:.0f} mm) y solo hay proximidad. "
                    f"No se adopta como luz del elemento.{shown}{owned}{piled}"
                ),
                field="length_m",
            )
        )

    if not record.reliable:
        proposal.warnings.append(
            ProposalWarning(
                code=WarningCode.UNRELIABLE_UNITS,
                message=(
                    f"La unidad del plano no es fiable ({record.original_unit}, "
                    f"origen {record.source}). No se convierte la geometría a milímetros."
                ),
                field="units",
            )
        )
        if decision.length_source == "geometry":
            _clear_untrusted_length(proposal)

    if (
        decision.ambiguous
        or decision.length_link == "candidate"
        or not record.reliable
        or decision.length_source in {"unreliable", "ambiguous", "candidate"}
    ):
        proposal.confidence = resolve_confidence(
            assumptions=proposal.assumptions,
            warnings=proposal.warnings,
            data_complete=False,
        )
        if proposal.confidence == Confidence.HIGH:
            proposal.confidence = Confidence.MEDIUM
        proposal.metadata["needs_review"] = True


def _clear_untrusted_length(proposal: ElementProposal) -> None:
    """Quita una longitud que no puede aprobarse. No deja la barra con esa medida."""
    proposal.bars = [
        bar
        for bar in proposal.bars
        if bar.notes not in {"inferior", "superior"} and "estribos" not in (bar.notes or "")
    ]
    proposal.metadata["length_m"] = None
    if not any(
        (w.code == WarningCode.MISSING_LENGTH or w.code == "missing_length")
        for w in proposal.warnings
    ):
        proposal.warnings.append(
            ProposalWarning(
                code=WarningCode.MISSING_LENGTH,
                message="La longitud no es fiable; no queda una medida aprobable.",
                field="length_m",
            )
        )


def math_dist(a: tuple[float, float, float], b: tuple[float, float, float]) -> float:
    return ((a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2) ** 0.5


def _as_points(raw: list) -> list[tuple[float, float, float]]:
    points: list[tuple[float, float, float]] = []
    for point in raw:
        z = float(point[2]) if len(point) > 2 else 0.0
        points.append((float(point[0]), float(point[1]), z))
    return points


def _bbox_span(points: list[tuple[float, float, float]]) -> float:
    xs = [point[0] for point in points]
    ys = [point[1] for point in points]
    return max(max(xs) - min(xs), max(ys) - min(ys))


def _closest_distance(
    point: tuple[float, float, float],
    points: list[tuple[float, float, float]],
) -> float:
    if not points:
        return float("inf")
    if len(points) == 1:
        return math_dist(point, points[0])
    return min(
        _point_segment_distance(point, points[index], points[index + 1])
        for index in range(len(points) - 1)
    )


def _point_segment_distance(
    point: tuple[float, float, float],
    start: tuple[float, float, float],
    end: tuple[float, float, float],
) -> float:
    dx = end[0] - start[0]
    dy = end[1] - start[1]
    length_sq = dx * dx + dy * dy
    if length_sq <= 1e-18:
        return math.hypot(point[0] - start[0], point[1] - start[1])
    t = max(0.0, min(1.0, ((point[0] - start[0]) * dx + (point[1] - start[1]) * dy) / length_sq))
    return math.hypot(point[0] - (start[0] + t * dx), point[1] - (start[1] + t * dy))


def _geometry_gap(
    left: list[tuple[float, float, float]],
    right: list[tuple[float, float, float]],
) -> float:
    best = float("inf")
    left_segments = list(zip(left, left[1:], strict=False)) or [(left[0], left[0])] if left else []
    right_segments = list(zip(right, right[1:], strict=False)) or [(right[0], right[0])] if right else []  # noqa: E501  # el enunciado no cabe en 100 sin cortar una palabra
    for a, b in left_segments[:32]:
        for c, d in right_segments[:32]:
            best = min(best, _segment_distance(a, b, c, d))
    return best


def _segment_distance(
    a: tuple[float, float, float],
    b: tuple[float, float, float],
    c: tuple[float, float, float],
    d: tuple[float, float, float],
) -> float:
    if _segments_touch(a, b, c, d):
        return 0.0
    return min(
        _point_segment_distance(a, c, d),
        _point_segment_distance(b, c, d),
        _point_segment_distance(c, a, b),
        _point_segment_distance(d, a, b),
    )


def _segments_touch(
    a: tuple[float, float, float],
    b: tuple[float, float, float],
    c: tuple[float, float, float],
    d: tuple[float, float, float],
) -> bool:
    o1 = _orient(a, b, c)
    o2 = _orient(a, b, d)
    o3 = _orient(c, d, a)
    o4 = _orient(c, d, b)
    if o1 * o2 < 0 and o3 * o4 < 0:
        return True
    return any(
        abs(orient) <= 1e-9 and _on_segment(start, end, point)
        for orient, start, end, point in (
            (o1, a, b, c),
            (o2, a, b, d),
            (o3, c, d, a),
            (o4, c, d, b),
        )
    )


def _orient(
    a: tuple[float, float, float],
    b: tuple[float, float, float],
    c: tuple[float, float, float],
) -> float:
    return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])


def _on_segment(
    start: tuple[float, float, float],
    end: tuple[float, float, float],
    point: tuple[float, float, float],
) -> bool:
    return (
        min(start[0], end[0]) - 1e-9 <= point[0] <= max(start[0], end[0]) + 1e-9
        and min(start[1], end[1]) - 1e-9 <= point[1] <= max(start[1], end[1]) + 1e-9
    )
