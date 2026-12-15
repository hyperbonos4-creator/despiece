"""Ninguna especificación reconocida puede desaparecer antes del sello."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from typer.testing import CliRunner

from despiece.cli import app as cli_app
from despiece.geometry.figures_factory import straight, u_shape
from despiece.intelligence.annotations import parse_annotation, reinforcement_records
from despiece.intelligence.beam import propose_beam_despiece
from despiece.intelligence.pipeline import interpret_file, schedule_from_interpretation
from despiece.models.bar import BarInstance
from despiece.models.proposal import (
    Confidence,
    ElementProposal,
    InterpretationResult,
    ProposalLocation,
    ProposalWarning,
    WarningCode,
)
from despiece.models.reconciliation import (
    ReconciliationState,
    SpecCorrection,
    SpecExclusion,
    inventory_hash,
    spec_id,
)
from despiece.models.review import (
    DecisionStatus,
    ReviewValidationError,
    apply_review,
    session_from_interpretation,
)
from despiece.review.io import save_interpretation, save_review
from despiece.validation import mark_schedule_approved, verify_schedule
from despiece.validation.approval_seal import (
    SEAL_V3,
    approval_evidence_payload,
    assert_approval_seal_valid,
)
from despiece.validation.reconciliation import (
    ReconciliationBlocked,
    assert_can_seal,
    commit_reconciliation,
    reconcile,
)
from despiece.web.app import app

DETAIL = (
    Path(__file__).resolve().parents[1]
    / "examples"
    / "real"
    / "CASA_DESPIECE_TEST_001"
    / "02_ESTRUCTURA"
    / "detalles_refuerzo_sinteticos_mm.dxf"
)
REVIEWER = "Ing. Pérez"


def _bar(
    element_id: str,
    mark: str,
    quantity: int,
    diameter: str = "12mm",
    length: float = 1.2,
    figure=None,
) -> BarInstance:
    return BarInstance(
        diameter_code=diameter,
        figure=figure or straight(length),
        quantity=quantity,
        element_id=element_id,
        element_type="viga",
        notes="longitudinal",
        original_mark=mark,
        cut_length_m=length,
        source_ref=mark,
    )


def _cut_correction(proposal_id: str, mark: str, text: str, value: str = "1.2") -> SpecCorrection:
    return SpecCorrection(
        reinforcement_spec_id=spec_id(proposal_id, mark, "longitudinal", "12mm", text, 0),
        proposal_id=proposal_id,
        field="cut_length",
        previous="",
        value=value,
        unit="m",
        reviewer=REVIEWER,
        reason="Longitud medida en el detalle",
        timestamp="2026-12-13T00:00:00Z",
        source_evidence=f"correccion {proposal_id}",
    )


def _recognized(
    element_id: str,
    mark: str,
    quantity: int,
    *,
    proposal_id: str,
    per_direction: bool = False,
    bars: list[BarInstance] | None = None,
) -> ElementProposal:
    text = (
        f"{quantity} barras por dirección {mark} Ø12"
        if per_direction
        else f"{quantity} barras {mark} Ø12"
    )
    return ElementProposal(
        proposal_id=proposal_id,
        element_id=element_id,
        element_type="losa" if element_id.startswith("Z") else "columna",
        source_text=text,
        source_handles=[f"H-{element_id}"],
        location=ProposalLocation(x_mm=1000.0, y_mm=200.0),
        confidence=Confidence.HIGH if bars else Confidence.LOW,
        warnings=[]
        if bars
        else [
            ProposalWarning(
                code=WarningCode.MISSING_LENGTH,
                message="falta la longitud de corte",
                field="cut_length_m",
                evidence=text,
                condition="missing_length",
            )
        ],
        bars=list(bars or []),
        metadata={
            "recognized": [
                {
                    "mark": mark,
                    "quantity": quantity,
                    "diameter_code": "12mm",
                    "role": "longitudinal",
                    "spacing_m": None,
                    "per_direction": per_direction,
                    "source_text": text,
                }
            ]
        },
    )


def _scenario() -> InterpretationResult:
    return InterpretationResult(
        project_name="Integridad",
        proposals=[
            _recognized("C-1", "M001", 4, proposal_id="proposal-c1"),
            _recognized("V-1", "M003", 4, proposal_id="proposal-v1"),
            _recognized("Z-1", "M005", 9, proposal_id="proposal-z1", per_direction=True),
            _recognized(
                "L-1",
                "M010",
                4,
                proposal_id="proposal-l1",
                bars=[_bar("L-1", "M010", 4)],
            ),
        ],
    )


def _accept_incomplete(result: InterpretationResult):
    session = session_from_interpretation(result, reviewed_by=REVIEWER)
    for decision in session.decisions:
        decision.status = DecisionStatus.ACCEPTED
        if decision.proposal_id != "proposal-l1":
            decision.acknowledge_assumptions = True
    approved = apply_review(result, session)
    return session, approved


def _draft(result, session, approved):
    report = reconcile(result, approved, session)
    draft = schedule_from_interpretation(approved, prepared_by=REVIEWER, status="draft")
    commit_reconciliation(draft, report, result)
    verification = verify_schedule(draft, acknowledge_warnings=True)
    return report, draft, verification


def _ids(report, *marks: str) -> dict[str, object]:
    chosen = {}
    for spec in report.specs:
        if spec.mark in marks and spec.reinforcement_spec_id.startswith("spec-"):
            chosen[spec.mark] = spec
    return chosen


def test_acknowledged_incomplete_specs_block_the_seal():
    result = _scenario()
    session, approved = _accept_incomplete(result)
    report, draft, verification = _draft(result, session, approved)

    assert verification.approval_eligible
    assert draft.total_bars == 4
    assert draft.approval_seal == ""
    assert {mark.mark for mark in draft.marks} == {"M010"}
    pending = _ids(report, "M001", "M003", "M005")
    assert set(pending) == {"M001", "M003", "M005"}
    for spec in pending.values():
        assert spec.state == ReconciliationState.UNRESOLVED
        assert "cut_length" in spec.missing
    assert report.specs[_index(report, "M010")].state == ReconciliationState.MATERIALIZED
    assert any(item.code == "acknowledgement_does_not_resolve" for item in report.findings)
    assert not report.approvable
    assert "despiece.reconciliation.v1" in draft.notes
    assert "approvable=0" in draft.notes

    with pytest.raises(ReconciliationBlocked, match="RECONCILIATION_UNRESOLVED"):
        mark_schedule_approved(
            draft,
            reviewed_by=REVIEWER,
            verification=verification,
            reconciliation=report,
            interpretation=result,
            review=session,
            approved=approved,
        )
    assert draft.approval_seal == ""


def _index(report, mark: str) -> int:
    return next(i for i, spec in enumerate(report.specs) if spec.mark == mark)


def test_three_bars_do_not_reconcile_a_quantity_of_four():
    result = _scenario()
    column = result.proposals[0]
    column.bars = [_bar("C-1", "M001", 3)]
    session, approved = _accept_incomplete(result)
    report, _draft_schedule, _verification = _draft(result, session, approved)
    spec = _ids(report, "M001")["M001"]
    assert spec.materialized_quantity == 3
    assert spec.required_quantity == 4
    assert spec.state == ReconciliationState.UNRESOLVED
    assert "quantity" in spec.missing
    neighbour = _ids(report, "M003")["M003"]
    assert neighbour.materialized_quantity == 0


def test_bars_of_one_element_do_not_fill_another_with_the_same_mark():
    result = _scenario()
    result.proposals[1].metadata["recognized"][0]["mark"] = "M001"
    result.proposals[1].source_text = "4 barras M001 Ø12"
    result.proposals[0].bars = [_bar("C-1", "M001", 4)]
    session, approved = _accept_incomplete(result)
    report, _draft_schedule, _verification = _draft(result, session, approved)
    by_element = {spec.element_id: spec for spec in report.specs if spec.mark == "M001"}
    assert by_element["C-1"].state == ReconciliationState.MATERIALIZED
    assert by_element["V-1"].state == ReconciliationState.UNRESOLVED
    assert by_element["V-1"].materialized_quantity == 0


def test_documented_correction_materializes_and_seals():
    result = _scenario()
    session = session_from_interpretation(result, reviewed_by=REVIEWER)
    overrides = {
        "proposal-c1": ("C-1", "M001", 4, False),
        "proposal-v1": ("V-1", "M003", 4, False),
        "proposal-z1": ("Z-1", "M005", 18, True),
    }
    for decision in session.decisions:
        if decision.proposal_id == "proposal-l1":
            decision.status = DecisionStatus.ACCEPTED
            continue
        element_id, mark, quantity, per_direction = overrides[decision.proposal_id]
        text = result.proposals[
            ["proposal-c1", "proposal-v1", "proposal-z1", "proposal-l1"].index(
                decision.proposal_id
            )
        ].source_text
        decision.status = DecisionStatus.CORRECTED
        decision.bars_override = [_bar(element_id, mark, quantity)]
        decision.corrections = [_cut_correction(decision.proposal_id, mark, text)]
    approved = apply_review(result, session)
    report, draft, verification = _draft(result, session, approved)
    assert verification.approval_eligible
    states = {
        spec.mark: spec.state
        for spec in report.specs
        if spec.mark in {"M001", "M003", "M005", "M010"}
    }
    assert states == {
        "M001": ReconciliationState.CORRECTED,
        "M003": ReconciliationState.CORRECTED,
        "M005": ReconciliationState.CORRECTED,
        "M010": ReconciliationState.MATERIALIZED,
    }
    assert report.approvable
    sealed = mark_schedule_approved(
        draft,
        reviewed_by=REVIEWER,
        verification=verification,
        reconciliation=report,
        interpretation=result,
        review=session,
        approved=approved,
    )
    assert sealed.status == "approved"
    assert sealed.approval_seal
    assert sealed.approval_seal_schema == SEAL_V3
    assert approval_evidence_payload(sealed)["schema"] == SEAL_V3
    assert_approval_seal_valid(sealed)
    assert "digest=" in sealed.notes
    assert sealed.reconciliation_manifest["reconciliation_digest"] == report.digest
    assert sealed.total_bars == 4 + 4 + 18 + 4
    altered = sealed.model_copy(deep=True)
    altered.reconciliation_manifest["corrections"][0]["corrected_value"] = "9.00"
    with pytest.raises(ReviewValidationError, match="evidencia alterada"):
        assert_approval_seal_valid(altered)


def test_nine_bars_do_not_cover_nine_per_direction():
    result = _scenario()
    session = session_from_interpretation(result, reviewed_by=REVIEWER)
    for decision in session.decisions:
        if decision.proposal_id != "proposal-z1":
            decision.status = DecisionStatus.ACCEPTED
            if decision.proposal_id != "proposal-l1":
                decision.acknowledge_assumptions = True
            continue
        decision.status = DecisionStatus.CORRECTED
        decision.bars_override = [_bar("Z-1", "M005", 9)]
        decision.corrections = [
            _cut_correction("proposal-z1", "M005", result.proposals[2].source_text)
        ]
    approved = apply_review(result, session)
    report, _draft_schedule, _verification = _draft(result, session, approved)
    spec = _ids(report, "M005")["M005"]
    assert spec.required_quantity == 18
    assert spec.materialized_quantity == 9
    assert spec.state == ReconciliationState.UNRESOLVED


def test_correction_without_a_length_note_stays_unresolved():
    result = _scenario()
    session = session_from_interpretation(result, reviewed_by=REVIEWER)
    decision = next(item for item in session.decisions if item.proposal_id == "proposal-c1")
    decision.status = DecisionStatus.CORRECTED
    decision.bars_override = [_bar("C-1", "M001", 4)]
    for item in session.decisions:
        if item.proposal_id == "proposal-l1":
            item.status = DecisionStatus.ACCEPTED
        elif item.proposal_id != "proposal-c1":
            item.status = DecisionStatus.ACCEPTED
            item.acknowledge_assumptions = True
    approved = apply_review(result, session)
    report, _draft_schedule, _verification = _draft(result, session, approved)
    spec = _ids(report, "M001")["M001"]
    assert spec.state == ReconciliationState.UNRESOLVED
    assert "correction_undocumented" in spec.missing


def test_explicit_exclusion_stays_visible_and_can_seal():
    result = _scenario()
    session = session_from_interpretation(result, reviewed_by=REVIEWER)
    for decision in session.decisions:
        if decision.proposal_id == "proposal-l1":
            decision.status = DecisionStatus.ACCEPTED
            continue
        proposal = next(
            item for item in result.proposals if item.proposal_id == decision.proposal_id
        )
        record = proposal.metadata["recognized"][0]
        decision.status = DecisionStatus.REJECTED
        decision.exclusions = [
            SpecExclusion(
                reinforcement_spec_id=spec_id(
                    decision.proposal_id,
                    str(record["mark"]),
                    "longitudinal",
                    "12mm",
                    str(record["source_text"]),
                    0,
                ),
                justification="El detalle no trae longitud y queda fuera de esta cartilla.",
                reviewer=REVIEWER,
                evidence=f"nota {proposal.source_handles[0]}",
            )
        ]
    approved = apply_review(result, session)
    report, draft, verification = _draft(result, session, approved)
    assert verification.approval_eligible
    assert report.approvable
    assert report.excluded_count == 3
    assert "no incorpora todo el acero reconocido" in draft.notes
    assert "EXCLUIDA C-1 M001" in draft.notes
    assert "EXCLUIDA V-1 M003" in draft.notes
    assert "EXCLUIDA Z-1 M005" in draft.notes
    sealed = mark_schedule_approved(
        draft,
        reviewed_by=REVIEWER,
        verification=verification,
        reconciliation=report,
        interpretation=result,
        review=session,
        approved=approved,
    )
    assert sealed.approval_seal
    assert sealed.approval_seal_schema == SEAL_V3
    assert_approval_seal_valid(sealed)
    excluded = [
        item
        for item in sealed.reconciliation_manifest["specs"]
        if item["state"] == "EXCLUDED"
    ]
    assert len(excluded) == 3
    assert all(item["justification"] and item["reviewer"] and item["evidence"] for item in excluded)
    assert {mark.mark for mark in sealed.marks} == {"M010"}
    assert "M001" not in {mark.mark for mark in sealed.marks}


def test_exclusion_without_justification_does_not_drop_the_spec():
    result = _scenario()
    session, _approved = _accept_incomplete(result)
    decision = next(item for item in session.decisions if item.proposal_id == "proposal-c1")
    decision.status = DecisionStatus.REJECTED
    decision.exclusions = [
        SpecExclusion(
            reinforcement_spec_id=spec_id(
                "proposal-c1",
                "M001",
                "longitudinal",
                "12mm",
                result.proposals[0].source_text,
                0,
            ),
            justification="",
            reviewer=REVIEWER,
            evidence="nota",
        )
    ]
    approved = apply_review(result, session)
    report, _draft_schedule, _verification = _draft(result, session, approved)
    spec = _ids(report, "M001")["M001"]
    assert spec.state == ReconciliationState.UNRESOLVED
    assert any(item.code == "exclusion_incomplete" for item in report.findings)


def test_direct_approval_cannot_skip_a_pending_reconciliation():
    result = _scenario()
    session, approved = _accept_incomplete(result)
    report, draft, verification = _draft(result, session, approved)
    with pytest.raises(ReviewValidationError, match="RECONCILIATION_UNRESOLVED"):
        mark_schedule_approved(draft, reviewed_by=REVIEWER, verification=verification)
    forged = report.model_copy(deep=True)
    forged.approvable = True
    forged.unresolved_count = 0
    with pytest.raises(ReviewValidationError, match="RECONCILIATION_TAMPERED"):
        mark_schedule_approved(
            draft,
            reviewed_by=REVIEWER,
            verification=verification,
            reconciliation=forged,
        )
    with pytest.raises(ReconciliationBlocked):
        mark_schedule_approved(
            draft,
            reviewed_by=REVIEWER,
            verification=verification,
            reconciliation=forged,
            interpretation=result,
            review=session,
            approved=approved,
        )


def test_previous_verification_and_later_edits_do_not_seal():
    result = _scenario()
    session, approved = _accept_incomplete(result)
    report, draft, verification = _draft(result, session, approved)
    changed = draft.model_copy(deep=True)
    changed.marks[0].quantity += 1
    with pytest.raises(ReviewValidationError, match="no corresponde"):
        mark_schedule_approved(
            changed,
            reviewed_by=REVIEWER,
            verification=verification,
            reconciliation=report,
            interpretation=result,
            review=session,
            approved=approved,
        )
    result.proposals[0].metadata["recognized"][0]["quantity"] = 8
    with pytest.raises(ReconciliationBlocked, match="RECONCILIATION_TAMPERED"):
        mark_schedule_approved(
            draft,
            reviewed_by=REVIEWER,
            verification=verification,
            reconciliation=report,
            interpretation=result,
            review=session,
            approved=approved,
        )
    result.proposals[0].metadata["recognized"] = []
    with pytest.raises(ReconciliationBlocked, match="RECONCILIATION_TAMPERED"):
        mark_schedule_approved(
            draft,
            reviewed_by=REVIEWER,
            verification=verification,
            interpretation=result,
            review=session,
            approved=approved,
        )


def test_duplicate_spec_does_not_absorb_the_bars():
    result = _scenario()
    record = dict(result.proposals[0].metadata["recognized"][0])
    result.proposals[0].metadata["recognized"].append(record)
    result.proposals[0].bars = [_bar("C-1", "M001", 4)]
    session, approved = _accept_incomplete(result)
    report, _draft_schedule, _verification = _draft(result, session, approved)
    copies = [
        spec
        for spec in report.specs
        if spec.reinforcement_spec_id.startswith("spec-")
        and spec.element_id == "C-1"
        and spec.mark == "M001"
    ]
    assert len(copies) == 2
    assert all(spec.state == ReconciliationState.UNRESOLVED for spec in copies)
    assert any(item.code == "duplicate_spec" for item in report.findings)


def test_stirrup_spacing_does_not_become_a_quantity():
    parsed = parse_annotation("V-101 30x40 4#5 inf / 2#4 sup Estribos #3 @20")
    proposal = propose_beam_despiece(parsed, length_m=5.80)
    proposal.metadata["recognized"] = reinforcement_records(parsed)
    result = InterpretationResult(project_name="Viga completa", proposals=[proposal])
    session = session_from_interpretation(result, reviewed_by=REVIEWER)
    session.decisions[0].status = DecisionStatus.ACCEPTED
    session.decisions[0].acknowledge_assumptions = True
    approved = apply_review(result, session)
    report, draft, _verification = _draft(result, session, approved)
    by_role = {spec.role: spec for spec in report.specs}
    assert by_role["inferior"].state == ReconciliationState.MATERIALIZED
    assert by_role["superior"].state == ReconciliationState.MATERIALIZED
    stirrup = by_role["estribo"]
    assert stirrup.spacing_m is not None
    assert stirrup.required_quantity is None
    assert stirrup.materialized_quantity == 0
    assert stirrup.state == ReconciliationState.UNRESOLVED
    assert "quantity" in stirrup.missing
    assert not report.approvable
    assert draft.approval_seal == ""


def test_house_detail_cannot_be_approved_while_lengths_are_missing():
    _drawing, result = interpret_file(DETAIL, project_name="detalle")
    session = session_from_interpretation(result, reviewed_by=REVIEWER)
    for decision in session.decisions:
        decision.status = DecisionStatus.ACCEPTED
        decision.acknowledge_assumptions = True
    approved = apply_review(result, session)
    report, draft, _verification = _draft(result, session, approved)
    marks = {spec.mark for spec in report.pending_specs()}
    assert {"M001", "M003", "M005"} <= marks
    assert not report.approvable
    assert draft.approval_seal == ""
    verified = verify_schedule(draft, acknowledge_warnings=True)
    with pytest.raises(ReconciliationBlocked):
        assert_can_seal(
            draft,
            reconciliation=report,
            interpretation=result,
            review=session,
            approved=approved,
        )
    with pytest.raises(ReviewValidationError):
        mark_schedule_approved(
            draft,
            reviewed_by=REVIEWER,
            verification=verified,
            reconciliation=report,
            interpretation=result,
            review=session,
            approved=approved,
        )
    assert draft.approval_seal == ""


def _web_session(tmp_path, monkeypatch, result):
    import despiece.web.app as web_app
    import despiece.web.session_store as session_store

    monkeypatch.setattr(session_store, "ROOT", tmp_path / "sessions")
    store = session_store.SessionStore()
    monkeypatch.setattr(web_app, "store", store)
    review = session_from_interpretation(result, reviewed_by=REVIEWER)
    session = store.create(project_name=result.project_name, source_filename="integridad.json")
    session.interpretation = result
    session.review = review
    store.save(session)
    return store, session, TestClient(app)


def test_api_accept_all_and_apply_do_not_seal(tmp_path, monkeypatch):
    result = _scenario()
    store, session, client = _web_session(tmp_path, monkeypatch, result)
    accepted = client.post(
        f"/api/sessions/{session.id}/accept-all?acknowledge_assumptions=true"
    )
    assert accepted.status_code == 200, accepted.text
    applied = client.post(
        f"/api/sessions/{session.id}/apply",
        data={"reviewed_by": REVIEWER, "acknowledge_warnings": "true"},
    )
    assert applied.status_code == 409, applied.text
    body = applied.json()["detail"]
    assert body["code"] == "RECONCILIATION_UNRESOLVED"
    assert body["requires_acknowledge_warnings"] is False
    pending = {item["mark"] for item in body["pending_specs"]}
    assert {"M001", "M003", "M005"} <= pending
    saved = store.load(session.id)
    assert saved.approved_schedule is None
    assert saved.schedule is not None
    assert saved.schedule.total_bars == 4
    assert saved.schedule.approval_seal == ""
    assert saved.schedule.status == "draft"


def test_api_corrected_schedule_seals_and_keeps_the_digest(tmp_path, monkeypatch):
    result = _scenario()
    _store, session, client = _web_session(tmp_path, monkeypatch, result)
    decisions = []
    for proposal in result.proposals:
        record = proposal.metadata["recognized"][0]
        if proposal.proposal_id == "proposal-l1":
            decisions.append(
                {
                    "proposal_id": proposal.proposal_id,
                    "element_id": proposal.element_id,
                    "status": "accepted",
                }
            )
            continue
        quantity = 18 if proposal.proposal_id == "proposal-z1" else int(record["quantity"])
        bar = _bar(proposal.element_id, str(record["mark"]), quantity)
        decisions.append(
            {
                "proposal_id": proposal.proposal_id,
                "element_id": proposal.element_id,
                "status": "corrected",
                "bars_override": [bar.model_dump(mode="json")],
                "corrections": [
                    {
                        "reinforcement_spec_id": spec_id(
                            proposal.proposal_id,
                            str(record["mark"]),
                            "longitudinal",
                            "12mm",
                            str(record["source_text"]),
                            0,
                        ),
                        "field": "cut_length",
                        "previous": "",
                        "value": "1.2",
                        "unit": "m",
                        "reviewer": REVIEWER,
                        "reason": "Longitud medida en el detalle",
                        "timestamp": "2026-12-13T00:00:00Z",
                        "source_evidence": f"correccion {proposal.proposal_id}",
                        "proposal_id": proposal.proposal_id,
                    }
                ],
            }
        )
    saved = client.put(
        f"/api/sessions/{session.id}/review",
        json={"reviewed_by": REVIEWER, "decisions": decisions},
    )
    assert saved.status_code == 200, saved.text
    applied = client.post(
        f"/api/sessions/{session.id}/apply",
        data={"reviewed_by": REVIEWER, "acknowledge_warnings": "true"},
    )
    assert applied.status_code == 200, applied.text
    body = applied.json()
    assert body["has_approved"] is True
    assert body["totals"]["status"] == "approved"


def test_cli_review_apply_blocks_without_writing_a_seal(tmp_path: Path):
    result = _scenario()
    session, _approved = _accept_incomplete(result)
    interpretation = tmp_path / "interpretacion.json"
    review = tmp_path / "revision.json"
    save_interpretation(result, interpretation)
    save_review(session, review)
    out = tmp_path / "out"
    result_cli = CliRunner().invoke(
        cli_app,
        [
            "review-apply",
            str(interpretation),
            str(review),
            "--out",
            str(out),
            "--by",
            REVIEWER,
            "--acknowledge-warnings",
        ],
    )
    assert result_cli.exit_code == 1, result_cli.output
    assert "RECONCILIATION_UNRESOLVED" in result_cli.output
    assert "M001" in result_cli.output
    assert not list(out.glob("*aprobada*"))
    draft = json.loads((out / "integridad_borrador.json").read_text(encoding="utf-8"))
    assert draft["status"] == "draft"
    assert draft["approval_seal"] == ""
    assert sum(mark["quantity"] for mark in draft["marks"]) == 4
    report = json.loads((out / "integridad_conciliacion.json").read_text(encoding="utf-8"))
    assert report["approvable"] is False
    assert report["unresolved_count"] >= 3


def test_cli_rejects_a_length_correction_that_does_not_match(tmp_path: Path):
    result = _scenario()
    session = session_from_interpretation(result, reviewed_by=REVIEWER)
    for decision in session.decisions:
        decision.status = DecisionStatus.ACCEPTED
        if decision.proposal_id != "proposal-l1":
            decision.acknowledge_assumptions = True
    decision = next(item for item in session.decisions if item.proposal_id == "proposal-c1")
    decision.status = DecisionStatus.CORRECTED
    decision.bars_override = [_bar("C-1", "M001", 4, length=9.0)]
    decision.corrections = [
        _cut_correction("proposal-c1", "M001", result.proposals[0].source_text, value="1.20")
    ]
    interpretation = tmp_path / "interpretacion.json"
    review = tmp_path / "revision.json"
    save_interpretation(result, interpretation)
    save_review(session, review)
    out = tmp_path / "out"
    result_cli = CliRunner().invoke(
        cli_app,
        [
            "review-apply",
            str(interpretation),
            str(review),
            "--out",
            str(out),
            "--by",
            REVIEWER,
            "--acknowledge-warnings",
        ],
    )
    assert result_cli.exit_code == 1, result_cli.output
    assert "RECONCILIATION_UNRESOLVED" in result_cli.output
    assert not list(out.glob("*aprobada*"))
    saved = json.loads((out / "integridad_conciliacion.json").read_text(encoding="utf-8"))
    pending = next(item for item in saved["specs"] if item["mark"] == "M001")
    assert "correction_mismatch" in pending["missing"]


def test_unknown_diameter_is_not_a_wildcard():
    result = _scenario()
    record = result.proposals[0].metadata["recognized"][0]
    record["diameter_code"] = "unknown"
    result.proposals[0].bars = [_bar("C-1", "M001", 4)]
    session, approved = _accept_incomplete(result)
    report, _draft_schedule, _verification = _draft(result, session, approved)
    spec = _ids(report, "M001")["M001"]
    assert spec.diameter_code == "unknown"
    assert spec.state == ReconciliationState.UNRESOLVED
    assert "diameter" in spec.missing
    assert spec.materialized_quantity == 0
    assert not any(
        item.reinforcement_spec_id == spec.reinforcement_spec_id for item in report.allocations
    )
    assert not report.approvable


def test_wrong_diameter_does_not_satisfy_the_spec():
    result = _scenario()
    result.proposals[0].bars = [_bar("C-1", "M001", 4, diameter="#4")]
    session, approved = _accept_incomplete(result)
    report, _draft_schedule, _verification = _draft(result, session, approved)
    spec = _ids(report, "M001")["M001"]
    assert spec.diameter_code == "12mm"
    assert spec.state == ReconciliationState.UNRESOLVED
    assert spec.materialized_quantity == 0
    assert not any(
        item.reinforcement_spec_id == spec.reinforcement_spec_id for item in report.allocations
    )


def test_incompatible_figure_is_not_the_same_bar():
    result = _scenario()
    result.proposals[3].metadata["recognized"][0]["figure_code"] = "01"
    result.proposals[3].bars = [
        _bar("L-1", "M010", 4, figure=u_shape(0.4, 0.4, 0.4), length=1.2)
    ]
    session, approved = _accept_incomplete(result)
    report, _draft_schedule, _verification = _draft(result, session, approved)
    spec = _ids(report, "M010")["M010"]
    assert spec.figure_code == "01"
    assert spec.state == ReconciliationState.UNRESOLVED
    assert spec.materialized_quantity == 0


def test_length_correction_must_match_the_materialized_bars():
    result = _scenario()
    session = session_from_interpretation(result, reviewed_by=REVIEWER)
    for decision in session.decisions:
        if decision.proposal_id == "proposal-l1":
            decision.status = DecisionStatus.ACCEPTED
            continue
        decision.status = DecisionStatus.ACCEPTED
        decision.acknowledge_assumptions = True
    decision = next(item for item in session.decisions if item.proposal_id == "proposal-c1")
    decision.status = DecisionStatus.CORRECTED
    decision.bars_override = [_bar("C-1", "M001", 4, length=9.0)]
    decision.corrections = [
        _cut_correction("proposal-c1", "M001", result.proposals[0].source_text, value="1.20")
    ]
    approved = apply_review(result, session)
    report, draft, verification = _draft(result, session, approved)
    spec = _ids(report, "M001")["M001"]
    assert spec.state == ReconciliationState.UNRESOLVED
    assert "correction_mismatch" in spec.missing
    assert not report.approvable
    with pytest.raises(ReconciliationBlocked):
        mark_schedule_approved(
            draft,
            reviewed_by=REVIEWER,
            verification=verification,
            reconciliation=report,
            interpretation=result,
            review=session,
            approved=approved,
        )
    assert draft.approval_seal == ""


def test_straight_to_u_changes_the_inventory_hash():
    result = _scenario()
    session = session_from_interpretation(result, reviewed_by=REVIEWER)
    straight_hash = session.spec_inventory_hash
    result.proposals[3].bars[0].figure = u_shape(0.4, 0.4, 0.4)
    bent_hash = inventory_hash(result)
    assert bent_hash != straight_hash
    hooked = result.model_copy(deep=True)
    hooked.proposals[3].bars[0].figure.hook_start_deg = 90
    assert inventory_hash(hooked) != bent_hash
    angled = result.model_copy(deep=True)
    angled.proposals[3].bars[0].figure.bend_angles_deg = [90.0]
    assert inventory_hash(angled) != bent_hash
    for decision in session.decisions:
        decision.status = DecisionStatus.ACCEPTED
        if decision.proposal_id != "proposal-l1":
            decision.acknowledge_assumptions = True
    approved = apply_review(result, session)
    report = reconcile(result, approved, session)
    assert report.tampered
    assert not report.approvable


def test_one_bar_is_not_assigned_to_two_specs():
    result = _scenario()
    record = dict(result.proposals[0].metadata["recognized"][0])
    record["source_text"] = str(record["source_text"]) + " (copia)"
    result.proposals[0].metadata["recognized"].append(record)
    result.proposals[0].bars = [_bar("C-1", "M001", 4)]
    session, approved = _accept_incomplete(result)
    report, _draft_schedule, _verification = _draft(result, session, approved)
    assert not any(item.element_id == "C-1" for item in report.allocations)
    copies = [
        spec
        for spec in report.specs
        if spec.element_id == "C-1"
        and spec.mark == "M001"
        and spec.reinforcement_spec_id.startswith("spec-")
    ]
    assert len(copies) == 2
    assert all(spec.state == ReconciliationState.UNRESOLVED for spec in copies)


def test_geometry_edits_and_a_later_correction_invalidate_the_seal():
    from despiece.schedule.builder import build_schedule

    bare = build_schedule([_bar("L-1", "M010", 4)], project_name="Historico")
    verification = verify_schedule(bare, acknowledge_warnings=True)
    # Un documento sin registro firmado no se sella. No es un BBS histórico:
    # ese camino solo existe si la procedencia se grabó al importar.
    with pytest.raises(ReviewValidationError, match="PROVENANCE_REQUIRED"):
        mark_schedule_approved(bare, reviewed_by=REVIEWER, verification=verification)

    result = _scenario()
    session, approved = _accept_incomplete(result)
    report, draft, verified = _draft(result, session, approved)
    changed = draft.model_copy(deep=True)
    changed.marks[0].figure = u_shape(0.4, 0.4, 0.4)
    with pytest.raises(ReviewValidationError, match="no corresponde"):
        mark_schedule_approved(
            changed,
            reviewed_by=REVIEWER,
            verification=verified,
            reconciliation=report,
            interpretation=result,
            review=session,
            approved=approved,
        )
    decision = next(item for item in session.decisions if item.proposal_id == "proposal-c1")
    decision.corrections = [
        _cut_correction("proposal-c1", "M001", result.proposals[0].source_text, value="9")
    ]
    with pytest.raises(ReconciliationBlocked):
        mark_schedule_approved(
            draft,
            reviewed_by=REVIEWER,
            verification=verified,
            reconciliation=report,
            interpretation=result,
            review=session,
            approved=approved,
        )


def test_api_rejects_an_unknown_diameter(tmp_path, monkeypatch):
    result = _scenario()
    result.proposals[0].metadata["recognized"][0]["diameter_code"] = "unknown"
    result.proposals[0].bars = [_bar("C-1", "M001", 4)]
    store, session, client = _web_session(tmp_path, monkeypatch, result)
    for decision in session.review.decisions:
        decision.status = DecisionStatus.ACCEPTED
        if decision.proposal_id != "proposal-l1":
            decision.acknowledge_assumptions = True
    store.save(session)
    applied = client.post(
        f"/api/sessions/{session.id}/apply",
        data={"reviewed_by": REVIEWER, "acknowledge_warnings": "true"},
    )
    assert applied.status_code == 409, applied.text
    assert applied.json()["detail"]["code"] == "RECONCILIATION_UNRESOLVED"
    pending = applied.json()["detail"]["pending_specs"]
    unknown = next(item for item in pending if item["mark"] == "M001")
    assert "diameter" in unknown["missing"]
    assert store.load(session.id).approved_schedule is None


def test_station_shows_pending_specs_and_does_not_approve(browser_server):
    page = browser_server["browser"].new_page()
    page.on("dialog", lambda dialog: dialog.accept())
    page.goto(browser_server["base"] + "/", wait_until="networkidle")
    page.set_input_files("#fileInput", str(DETAIL))
    page.fill("#projectName", "detalle integridad")
    page.fill("#reviewer", REVIEWER)
    with page.expect_response(
        lambda response: response.url.endswith("/api/sessions")
        and response.request.method == "POST"
    ):
        page.click("#btnInterpret")
    page.wait_for_selector("select.status-select")
    page.click("#btnAcceptAll")
    page.wait_for_function(
        "() => document.querySelector('#statusMsg').textContent.includes('confirmados')"
    )
    with page.expect_response(
        lambda response: response.url.endswith("/apply") and response.request.method == "POST"
    ):
        page.click("#btnApply")
    page.wait_for_function(
        "() => document.querySelector('#statusMsg').textContent"
        ".includes('RECONCILIATION_UNRESOLVED')"
    )
    status = page.locator("#statusMsg").inner_text()
    assert "M001" in status
    assert "Pedido generado" not in status
    session_id = page.locator("#sessionMeta").inner_text().split("·")[-1].strip()
    payload = page.evaluate(
        """async (sessionId) => {
          const response = await fetch(`/api/sessions/${sessionId}`);
          return await response.json();
        }""",
        session_id,
    )
    assert payload["has_approved"] is False
    page.close()
