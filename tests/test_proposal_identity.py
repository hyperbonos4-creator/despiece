"""Dos propuestas con el mismo element_id no comparten la decisión."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from typer.testing import CliRunner

from despiece.cli import app as cli_app
from despiece.geometry.figures_factory import straight
from despiece.models.bar import BarInstance
from despiece.models.proposal import (
    Confidence,
    ElementProposal,
    InterpretationResult,
    ProposalWarning,
    WarningCode,
)
from despiece.models.review import (
    DecisionStatus,
    ReviewValidationError,
    apply_review,
    session_from_interpretation,
)
from despiece.review.io import load_review, save_interpretation, save_review
from despiece.web.app import app


def _pair() -> InterpretationResult:
    bar = BarInstance(
        diameter_code="#5",
        figure=straight(1.2),
        quantity=4,
        element_id="C-1",
        notes="longitudinal",
    )
    return InterpretationResult(
        project_name="Dos columnas",
        proposals=[
            ElementProposal(
                proposal_id="proposal-A",
                element_id="C-1",
                element_type="columna",
                confidence=Confidence.HIGH,
                bars=[bar],
                source_text="columna izquierda",
                source_handles=["AA"],
            ),
            ElementProposal(
                proposal_id="proposal-B",
                element_id="C-1",
                element_type="columna",
                confidence=Confidence.LOW,
                warnings=[
                    ProposalWarning(
                        code=WarningCode.MISSING_LENGTH,
                        message="Sin longitud.",
                        field="height_m",
                        evidence="columna derecha",
                        condition="missing_height",
                    )
                ],
                source_text="columna derecha",
                source_handles=["BB"],
            ),
        ],
    )


def test_accept_and_reject_survive_reload_and_only_one_enters(tmp_path: Path):
    result = _pair()
    session = session_from_interpretation(result)
    by_pid = {item.proposal_id: item for item in session.decisions}
    by_pid["proposal-A"].status = DecisionStatus.ACCEPTED
    by_pid["proposal-B"].status = DecisionStatus.REJECTED
    path = save_review(session, tmp_path / "revision.json")

    loaded = load_review(path)
    assert loaded.identity_status == "resolved"
    status = {item.proposal_id: item.status for item in loaded.decisions}
    assert status == {
        "proposal-A": DecisionStatus.ACCEPTED,
        "proposal-B": DecisionStatus.REJECTED,
    }
    approved = apply_review(result, loaded)
    assert [item.proposal_id for item in approved.proposals] == ["proposal-A"]


def test_legacy_duplicate_element_id_is_not_migrated(tmp_path: Path):
    raw = {
        "project_name": "vieja",
        "decisions": [
            {"element_id": "C-1", "status": "accepted"},
            {"element_id": "C-1", "status": "rejected"},
        ],
    }
    path = tmp_path / "vieja.json"
    path.write_text(json.dumps(raw), encoding="utf-8")
    loaded = load_review(path)
    assert loaded.identity_status == "ambiguous"
    assert loaded.decisions[0].proposal_id == ""
    assert loaded.decisions[1].proposal_id == ""
    with pytest.raises(ReviewValidationError, match="IDENTITY_UNRESOLVED"):
        apply_review(_pair(), loaded)
    again = json.loads(path.read_text(encoding="utf-8"))
    assert "proposal_id" not in again["decisions"][0]
    assert again["decisions"][0]["status"] == "accepted"
    assert again["decisions"][1]["status"] == "rejected"


def test_cli_sets_each_proposal_without_using_element_id(tmp_path: Path):
    result = _pair()
    interp = save_interpretation(result, tmp_path / "interpretacion.json")
    review = tmp_path / "revision.json"
    runner = CliRunner()
    created = runner.invoke(cli_app, ["review-init", str(interp), "--out", str(review)])
    assert created.exit_code == 0, created.output
    accepted = runner.invoke(
        cli_app,
        ["review-decide", str(review), "proposal-A", "--status", "accepted"],
    )
    rejected = runner.invoke(
        cli_app,
        ["review-decide", str(review), "proposal-B", "--status", "rejected"],
    )
    assert accepted.exit_code == 0, accepted.output
    assert rejected.exit_code == 0, rejected.output
    loaded = load_review(review)
    status = {item.proposal_id: item.status for item in loaded.decisions}
    assert status["proposal-A"] == DecisionStatus.ACCEPTED
    assert status["proposal-B"] == DecisionStatus.REJECTED
    approved = apply_review(result, loaded)
    assert [item.proposal_id for item in approved.proposals] == ["proposal-A"]


def test_api_roundtrip_and_accept_all_skips_the_incomplete(tmp_path, monkeypatch):
    import despiece.web.app as web_app
    import despiece.web.session_store as session_store

    monkeypatch.setattr(session_store, "ROOT", tmp_path / "sessions")
    store = session_store.SessionStore()
    monkeypatch.setattr(web_app, "store", store)
    result = _pair()
    review = session_from_interpretation(result)
    session = store.create(project_name="Dos columnas", source_filename="dos.dxf")
    session.interpretation = result
    session.review = review
    store.save(session)
    client = TestClient(app)

    saved = client.put(
        f"/api/sessions/{session.id}/review",
        json={
            "reviewed_by": "Ing. Pérez",
            "decisions": [
                {"proposal_id": "proposal-A", "element_id": "C-1", "status": "accepted"},
                {"proposal_id": "proposal-B", "element_id": "C-1", "status": "rejected"},
            ],
        },
    )
    assert saved.status_code == 200, saved.text
    store.load(session.id)
    again = client.get(f"/api/sessions/{session.id}")
    rows = {row["proposal_id"]: row for row in again.json()["proposals"]}
    assert rows["proposal-A"]["status"] == "accepted"
    assert rows["proposal-B"]["status"] == "rejected"
    assert rows["proposal-A"]["element_id"] == rows["proposal-B"]["element_id"] == "C-1"

    fresh = store.create(project_name="Pendientes", source_filename="dos.dxf")
    fresh.interpretation = result
    fresh.review = session_from_interpretation(_pair())
    store.save(fresh)
    skipped = client.post(f"/api/sessions/{fresh.id}/accept-all")
    assert skipped.status_code == 200, skipped.text
    body = skipped.json()
    by_pid = {row["proposal_id"]: row for row in body["proposals"]}
    assert by_pid["proposal-A"]["status"] == "accepted"
    assert by_pid["proposal-B"]["status"] == "pending"
    assert body["accept_all_skipped"] == ["proposal-B"]


def test_station_keeps_both_columns(browser_server, tmp_path: Path):
    import ezdxf

    path = tmp_path / "dos.dxf"
    doc = ezdxf.new("R2010")
    doc.header["$INSUNITS"] = 4
    space = doc.modelspace()
    space.add_text(
        "DETALLE COLUMNA C1 - 250x250 mm",
        dxfattribs={"height": 20, "layer": "0"},
    ).set_placement((0, 400))
    space.add_text(
        "4 barras longitudinales M001 Ø12",
        dxfattribs={"height": 20, "layer": "0"},
    ).set_placement((0, 200))
    space.add_text(
        "DETALLE COLUMNA C1 - 250x250 mm",
        dxfattribs={"height": 20, "layer": "0"},
    ).set_placement((2500, 400))
    space.add_text(
        "8 barras longitudinales M008 Ø10",
        dxfattribs={"height": 20, "layer": "0"},
    ).set_placement((2500, 200))
    doc.saveas(path)

    page = browser_server["browser"].new_page()
    page.goto(browser_server["base"] + "/", wait_until="networkidle")
    page.set_input_files("#fileInput", str(path))
    page.fill("#projectName", "dos C1")
    with page.expect_response(
        lambda response: response.url.endswith("/api/sessions")
        and response.request.method == "POST"
    ):
        page.click("#btnInterpret")
    page.wait_for_selector("select.status-select >> nth=1")
    labels = page.locator("#proposalsBody strong").all_text_contents()
    ids = page.eval_on_selector_all(
        "select.status-select",
        "elements => elements.map((item) => item.dataset.proposalId)",
    )
    assert labels == ["C-1", "C-1"]
    assert len(ids) == 2
    assert len(set(ids)) == 2
    page.click("#btnAcceptSafe")
    page.wait_for_function(
        "() => document.querySelector('#statusMsg').textContent.includes('Pendientes')"
    )
    assert page.locator("select.status-select").nth(0).input_value() == "pending"
    assert page.locator("select.status-select").nth(1).input_value() == "pending"
    session_id = page.locator("#sessionMeta").inner_text().split("·")[-1].strip()
    decided = page.evaluate(
        """async ({ sessionId, first, second }) => {
          const response = await fetch(`/api/sessions/${sessionId}/review`, {
            method: "PUT",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
              reviewed_by: "Ing. Pérez",
              decisions: [
                {
                  proposal_id: first,
                  element_id: "C-1",
                  status: "accepted",
                  acknowledge_assumptions: true,
                },
                {
                  proposal_id: second,
                  element_id: "C-1",
                  status: "rejected",
                  acknowledge_assumptions: false,
                },
              ],
            }),
          });
          const saved = await response.json();
          const again = await fetch(`/api/sessions/${sessionId}`);
          const loaded = await again.json();
          return { status: response.status, saved, loaded };
        }""",
        {"sessionId": session_id, "first": ids[0], "second": ids[1]},
    )
    assert decided["status"] == 200
    rows = {row["proposal_id"]: row["status"] for row in decided["loaded"]["proposals"]}
    assert rows[ids[0]] == "accepted"
    assert rows[ids[1]] == "rejected"
    page.close()
