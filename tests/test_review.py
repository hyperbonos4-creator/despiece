from despiece.geometry.figures_factory import straight
from despiece.models.bar import BarInstance
from despiece.models.identity import assign_identities
from despiece.models.proposal import ElementProposal, InterpretationResult
from despiece.models.review import (
    BarCorrection,
    DecisionStatus,
    ElementDecision,
    ReviewSession,
    apply_review,
    session_from_interpretation,
)


def _sample_result() -> InterpretationResult:
    bars = [
        BarInstance(
            diameter_code="#5",
            figure=straight(5.8, hooks="both"),
            quantity=4,
            element_id="V-101",
            notes="inferior",
        )
    ]
    return InterpretationResult(
        project_name="Test",
        proposals=[
            ElementProposal(element_id="V-101", bars=bars, source_text="V-101"),
            ElementProposal(
                element_id="V-102",
                bars=[
                    BarInstance(
                        diameter_code="#4",
                        figure=straight(6.0),
                        quantity=2,
                        element_id="V-102",
                    )
                ],
                source_text="V-102",
            ),
        ],
    )


def test_session_and_apply_accept_reject():
    result = _sample_result()
    session = session_from_interpretation(result)
    assert session.pending_count == 2
    session.decisions[0].status = DecisionStatus.ACCEPTED
    session.decisions[1].status = DecisionStatus.REJECTED

    approved = apply_review(result, session)
    assert len(approved.proposals) == 1
    assert approved.proposals[0].element_id == "V-101"


def test_apply_bar_patch():
    result = _sample_result()
    assign_identities(result.proposals)
    session = ReviewSession(
        project_name="Test",
        decisions=[
            ElementDecision(
                proposal_id=result.proposals[0].proposal_id,
                element_id="V-101",
                status=DecisionStatus.CORRECTED,
                bar_patches=[BarCorrection(index=0, quantity=6)],
            )
        ],
    )
    approved = apply_review(result, session)
    assert approved.proposals[0].bars[0].quantity == 6
    assert approved.proposals[0].confidence.value == "manual"
