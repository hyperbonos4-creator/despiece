"""P0: warnings explícitos en /apply + acknowledge_assumptions no se pierde."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from despiece.bbs.convert import schedule_from_rows
from despiece.bbs.sdi import load_sdi
from despiece.models.bar import BarInstance
from despiece.models.proposal import (
    Confidence,
    ElementProposal,
    InterpretationResult,
    ProposalWarning,
    WarningCode,
)
from despiece.models.review import DecisionStatus, session_from_interpretation
from despiece.web import session_store as session_store_mod
from despiece.web.app import app
from despiece.web.session_store import SessionStore

SDI = Path(__file__).resolve().parents[1] / "examples" / "real" / "1001.SDI"
ROOT = Path(__file__).resolve().parents[1]


def _seed_bbs_session(store: SessionStore, *, project_name: str, needs_review: bool = False):
    rows = load_sdi(SDI)
    schedule = schedule_from_rows(rows[:1], project_name=project_name, supplier="Acero SA")
    mark = schedule.marks[0]
    bar = BarInstance(
        diameter_code=mark.diameter_code,
        figure=mark.figure,
        quantity=mark.quantity,
        element_id=mark.element_ids[0] if mark.element_ids else "E1",
        cut_length_m=mark.cut_length_m,
        original_mark=mark.mark,
        notes=mark.notes,
        source_ref=mark.source_refs[0] if mark.source_refs else "sdi",
    )
    warnings = []
    assumptions = []
    if needs_review:
        assumptions = ["ASSUMED_COVER=0.04"]
        warnings = [
            ProposalWarning(code=WarningCode.ASSUMED_COVER, message="cover assumed")
        ]
    interpretation = InterpretationResult(
        project_name=project_name,
        proposals=[
            ElementProposal(
                element_id=bar.element_id,
                element_type="bbs",
                confidence=Confidence.HIGH,
                bars=[bar],
                assumptions=assumptions,
                warnings=warnings,
            )
        ],
    )
    session = store.create(project_name=project_name, source_filename="1001.SDI")
    review = session_from_interpretation(
        interpretation,
        interpretation_path=str(session.dir() / "interpretacion.json"),
    )
    session.interpretation = interpretation
    session.review = review
    session.schedule = schedule
    store.save(session)
    return session, bar.element_id


def test_apply_requires_explicit_acknowledge_warnings(tmp_path, monkeypatch):
    root = tmp_path / "p0_warn"
    monkeypatch.setattr(session_store_mod, "ROOT", root)
    store = SessionStore()
    import despiece.web.app as web_app

    monkeypatch.setattr(web_app, "store", store)
    session, eid = _seed_bbs_session(store, project_name="P0 Warn Gate")
    session.review.decisions[0].status = DecisionStatus.ACCEPTED
    session.review.reviewed_by = "Ing. Pérez"
    store.save(session)

    client = TestClient(app)
    denied = client.post(
        f"/api/sessions/{session.id}/apply",
        data={"reviewed_by": "Ing. Pérez"},
    )
    assert denied.status_code == 409, denied.text
    detail = denied.json()["detail"]
    assert detail["requires_acknowledge_warnings"] is True
    assert detail["warnings"]

    ok = client.post(
        f"/api/sessions/{session.id}/apply",
        data={"reviewed_by": "Ing. Pérez", "acknowledge_warnings": "true"},
    )
    assert ok.status_code == 200, ok.text
    assert ok.json()["has_approved"] is True


def test_accept_all_ack_survives_put_without_ack_field(tmp_path, monkeypatch):
    """accept-all marca ack; PUT sin acknowledge_assumptions no lo borra."""
    root = tmp_path / "p0_ack"
    monkeypatch.setattr(session_store_mod, "ROOT", root)
    store = SessionStore()
    import despiece.web.app as web_app

    monkeypatch.setattr(web_app, "store", store)
    session, eid = _seed_bbs_session(store, project_name="P0 Ack Gate", needs_review=True)
    client = TestClient(app)

    accepted = client.post(
        f"/api/sessions/{session.id}/accept-all?acknowledge_assumptions=true"
    )
    assert accepted.status_code == 200, accepted.text
    body = accepted.json()
    prop = next(p for p in body["proposals"] if p["element_id"] == eid)
    assert prop["acknowledge_assumptions"] is True
    assert prop["status"] == "accepted"

    # PUT solo status (sin campo ack) — contrato Optional: preservar
    put = client.put(
        f"/api/sessions/{session.id}/review",
        json={
            "reviewed_by": "Ing. Pérez",
            "decisions": [
                {
                    "proposal_id": prop["proposal_id"],
                    "element_id": eid,
                    "status": "accepted",
                    "reviewer_note": "",
                }
            ],
        },
    )
    assert put.status_code == 200, put.text
    prop2 = next(p for p in put.json()["proposals"] if p["element_id"] == eid)
    assert prop2["acknowledge_assumptions"] is True

    applied = client.post(
        f"/api/sessions/{session.id}/apply",
        data={"reviewed_by": "Ing. Pérez", "acknowledge_warnings": "true"},
    )
    assert applied.status_code == 200, applied.text
    assert applied.json()["has_approved"] is True


def test_explicit_false_ack_still_blocks(tmp_path, monkeypatch):
    root = tmp_path / "p0_false"
    monkeypatch.setattr(session_store_mod, "ROOT", root)
    store = SessionStore()
    import despiece.web.app as web_app

    monkeypatch.setattr(web_app, "store", store)
    session, eid = _seed_bbs_session(store, project_name="P0 False Ack", needs_review=True)
    client = TestClient(app)

    client.post(f"/api/sessions/{session.id}/accept-all?acknowledge_assumptions=true")
    wiped = client.put(
        f"/api/sessions/{session.id}/review",
        json={
            "reviewed_by": "Ing. Pérez",
            "decisions": [
                {
                    "proposal_id": session.review.decisions[0].proposal_id,
                    "element_id": eid,
                    "status": "accepted",
                    "acknowledge_assumptions": False,
                }
            ],
        },
    )
    assert wiped.status_code == 400


def test_app_js_persist_review_sends_acknowledge_assumptions():
    js = (ROOT / "src/despiece/web/static/app.js").read_text(encoding="utf-8")
    assert "acknowledge_assumptions" in js
    assert "requires_acknowledge_warnings" in js
    assert "acknowledge_warnings" in js
    block = js[js.index("async function persistReview") : js.index("function render(")]
    assert "acknowledge_assumptions" in block
    assert "proposal_id" in block
