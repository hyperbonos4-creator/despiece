"""La aprobación insegura no puede saltarse por API, JSON ni apply_review."""

from __future__ import annotations

import inspect
import json

import pytest
from fastapi.testclient import TestClient

from despiece.geometry.figures_factory import straight
from despiece.intelligence.annotations import parse_annotation
from despiece.intelligence.beam import propose_beam_despiece
from despiece.models.bar import BarInstance
from despiece.models.identity import assign_identities
from despiece.models.proposal import (
    ElementProposal,
    InterpretationResult,
    ProposalWarning,
    WarningCode,
)
from despiece.models.review import (
    BarCorrection,
    DecisionStatus,
    ElementDecision,
    ReviewSession,
    ReviewValidationError,
    apply_review,
    session_from_interpretation,
)


def _needs_review_result() -> InterpretationResult:
    parsed = parse_annotation("V-101 30x40 4#5 inf / 2#4 sup Estribos #3 @20")
    proposal = propose_beam_despiece(parsed, length_m=5.80)
    assert proposal.needs_review
    return InterpretationResult(project_name="Gate", proposals=[proposal])


def test_apply_review_has_no_strict_bypass():
    sig = inspect.signature(apply_review)
    assert "strict" not in sig.parameters


def test_apply_review_blocks_accepted_without_acknowledge():
    result = _needs_review_result()
    session = session_from_interpretation(result)
    session.decisions[0].status = DecisionStatus.ACCEPTED
    session.decisions[0].acknowledge_assumptions = False

    with pytest.raises(ReviewValidationError):
        apply_review(result, session)


def test_apply_review_allows_after_acknowledge():
    result = _needs_review_result()
    session = session_from_interpretation(result)
    session.decisions[0].status = DecisionStatus.ACCEPTED
    session.decisions[0].acknowledge_assumptions = True
    approved = apply_review(result, session)
    assert len(approved.proposals) == 1
    assert "engineer_acknowledged" in approved.proposals[0].assumptions


def _decision(result: InterpretationResult, **kwargs) -> ElementDecision:
    assign_identities(result.proposals)
    proposal = result.proposals[0]
    return ElementDecision(
        proposal_id=proposal.proposal_id,
        element_id=proposal.element_id,
        **kwargs,
    )


def test_corrected_without_real_change_is_blocked():
    """CORRECTED vacío no puede usarse como bypass de aceptación."""
    result = _needs_review_result()
    session = ReviewSession(
        project_name="Gate",
        decisions=[_decision(result, status=DecisionStatus.CORRECTED)],
    )
    with pytest.raises(ReviewValidationError, match="corrección real"):
        apply_review(result, session)


def test_corrected_with_invalid_index_is_blocked():
    result = _needs_review_result()
    n_bars = len(result.proposals[0].bars)
    session = ReviewSession(
        project_name="Gate",
        decisions=[
            _decision(
                result,
                status=DecisionStatus.CORRECTED,
                bar_patches=[BarCorrection(index=n_bars + 5, quantity=9)],
            )
        ],
    )
    with pytest.raises(ReviewValidationError, match="inexistente"):
        apply_review(result, session)


def test_corrected_with_real_patch_allowed():
    result = _needs_review_result()
    session = ReviewSession(
        project_name="Gate",
        decisions=[
            _decision(
                result,
                status=DecisionStatus.CORRECTED,
                bar_patches=[BarCorrection(index=0, quantity=9)],
            )
        ],
    )
    approved = apply_review(result, session)
    assert approved.proposals[0].bars[0].quantity == 9


def test_json_tampered_accept_without_acknowledge_is_blocked():
    """Simula JSON de revisión editado a mano saltándose la UI."""
    result = _needs_review_result()
    session = session_from_interpretation(result)
    raw = json.loads(session.model_dump_json())
    raw["decisions"][0]["status"] = "accepted"
    raw["decisions"][0]["acknowledge_assumptions"] = False
    tampered = ReviewSession.model_validate(raw)

    with pytest.raises(ReviewValidationError):
        apply_review(result, tampered)


def test_json_tampered_corrected_empty_is_blocked():
    result = _needs_review_result()
    session = session_from_interpretation(result)
    raw = json.loads(session.model_dump_json())
    raw["decisions"][0]["status"] = "corrected"
    raw["decisions"][0]["bar_patches"] = []
    raw["decisions"][0]["bars_override"] = None
    tampered = ReviewSession.model_validate(raw)

    with pytest.raises(ReviewValidationError, match="corrección real"):
        apply_review(result, tampered)


def test_api_put_and_apply_block_unacknowledged(tmp_path, monkeypatch):
    import despiece.web.app as web_app
    import despiece.web.session_store as session_store

    monkeypatch.setattr(session_store, "ROOT", tmp_path / "sessions")
    store = session_store.SessionStore()
    monkeypatch.setattr(web_app, "store", store)

    session = store.create(project_name="API Gate", source_filename="x.dxf")
    proposal = ElementProposal(
        element_id="V-9",
        bars=[
            BarInstance(
                diameter_code="#5",
                figure=straight(5.0),
                quantity=2,
                element_id="V-9",
            )
        ],
        assumptions=["ASSUMED_COVER=0.04"],
        warnings=[
            ProposalWarning(code=WarningCode.ASSUMED_COVER, message="cover assumed")
        ],
    )
    result = InterpretationResult(project_name="API Gate", proposals=[proposal])
    review = session_from_interpretation(result)
    session.interpretation = result
    session.review = review
    store.save(session)

    client = TestClient(web_app.app)
    resp = client.put(
        f"/api/sessions/{session.id}/review",
        json={
            "reviewed_by": "tester",
            "decisions": [
                {
                    "proposal_id": review.decisions[0].proposal_id,
                    "element_id": "V-9",
                    "status": "accepted",
                    "acknowledge_assumptions": False,
                }
            ],
        },
    )
    assert resp.status_code == 400

    # Simula bypass de UI: estado accepted en disco sin acknowledge
    review.decisions[0].status = DecisionStatus.ACCEPTED
    review.decisions[0].acknowledge_assumptions = False
    session.review = review
    store.save(session)
    apply_resp = client.post(f"/api/sessions/{session.id}/apply")
    assert apply_resp.status_code == 400
