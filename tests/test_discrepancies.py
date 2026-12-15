"""Discrepancias comprobables. Un atributo CAD vacío no es un conflicto."""

from __future__ import annotations

from despiece.geometry.figures_factory import straight
from despiece.models.bar import BarInstance
from despiece.models.drawing import DrawingEntity, DrawingSnapshot
from despiece.models.review import DecisionStatus, ElementDecision, ReviewSession
from despiece.schedule.builder import build_schedule
from despiece.visualization.api import build_view_model
from despiece.visualization.discrepancies import build_discrepancies
from despiece.visualization.linking.index import build_link_index


def _bar(mark: str, element: str, handle: str, *, diameter: str = "#4", quantity: int = 4) -> BarInstance:  # noqa: E501  # el enunciado no cabe en 100 sin cortar una palabra
    return BarInstance(
        diameter_code=diameter,
        figure=straight(1.2),
        quantity=quantity,
        element_id=element,
        original_mark=mark,
        cad_handle=handle,
    )


def _block(handle: str, attribs: dict[str, str]) -> DrawingEntity:
    return DrawingEntity(
        id=f"INSERT-{handle}",
        kind="block_ref",
        points=[(1.0, 1.0, 0.0)],
        attributes={"handle": handle, "name": "BBS_ROW", "attribs": attribs},
    )


def test_discrepancies_compare_only_stated_cad_values():
    schedule = build_schedule(
        [
            _bar("N1", "VIGA-01", "H1"),
            _bar("N2", "E2", "H2"),
            _bar("NQ", "E-Q", "HQ", quantity=4),
            _bar("N3", "E3", "HX"),
            _bar("N4", "E4", "HX"),
            _bar("REP", "E-A", "HA"),
            _bar("REP", "E-B", "HB"),
            BarInstance(
                diameter_code="#4",
                figure=straight(1.2),
                quantity=2,
                element_id="SUELTA",
                original_mark="N0",
            ),
        ],
        project_name="Comparación",
    )
    drawing = DrawingSnapshot(
        source_path="plano.dxf",
        source_format="dxf",
        units_hint="m",
        entities=[
            _block(
                "H1",
                {
                    "Bar_Mark": "N1",
                    "Element_mark": "VIGA-99",
                    "Bar_Type_and_Size": "#5",
                    "Total_No._of_bars": "9",
                },
            ),
            _block(
                "H2",
                {
                    "Bar_Mark": "N2",
                    "Element_mark": "E2",
                    "Total_No._of_bars": "4",
                },
            ),
            _block(
                "HQ",
                {
                    "Bar_Mark": "NQ",
                    "Element_mark": "E-Q",
                    "No._of_Members": "2",
                    "Quantity": "3",
                },
            ),
            _block("H9", {"Bar_Mark": "Z9", "Element_mark": "OTRO"}),
        ],
    )
    index = build_link_index(schedule, drawing)
    report = build_discrepancies(schedule, drawing, index, review=None)
    by_code: dict[str, list[dict[str, str]]] = {}
    for item in report["items"]:
        by_code.setdefault(item["code"], []).append(item)

    assert report["counts"]["unlinked_mark"] == 1
    assert report["counts"]["cad_unassociated"] == 1
    assert {item["subject"] for item in by_code["quantity"]} == {"N1", "NQ"}
    assert by_code["diameter"][0]["subject"] == "N1"
    assert by_code["element_mismatch"][0]["subject"] == "N1"
    assert len(by_code["duplicate_link"]) == 1
    assert by_code["duplicate_link"][0]["subject"] == "HX"
    assert "pending_review" not in by_code
    assert report["counts"]["pending_review"] == 0
    assert {item["severity"] for item in by_code["quantity"]} == {"conflict"}
    assert by_code["unlinked_mark"][0]["severity"] == "review"
    # HX, HA y HB están en la cartilla pero no en el plano: referencias rotas.
    assert report["counts"]["handle_missing"] == 4
    assert {item["subject"] for item in by_code["handle_missing"]} == {"N3", "N4", "REP"}
    assert "N1" not in {item["subject"] for item in by_code["handle_missing"]}
    assert report["conflicts"] == 9
    assert report["to_review"] == 2
    assert "no tiene decisiones" in report["review_note"]
    assert "N2" not in {item["subject"] for item in report["items"] if item["code"] != "unlinked_mark"}  # noqa: E501  # el enunciado no cabe en 100 sin cortar una palabra

    reviewed = build_discrepancies(
        schedule,
        drawing,
        index,
        review=ReviewSession(
            project_name="Comparación",
            decisions=[
                ElementDecision(element_id="VIGA-01", status=DecisionStatus.PENDING),
                ElementDecision(element_id="NO-EXISTE", status=DecisionStatus.PENDING),
                ElementDecision(element_id="E2", status=DecisionStatus.ACCEPTED),
            ],
        ),
    )
    pending = [item for item in reviewed["items"] if item["code"] == "pending_review"]
    assert [item["subject"] for item in pending] == ["VIGA-01"]
    assert reviewed["review_note"] == ""

    model = build_view_model(drawing, schedule, include_svg=False)
    assert model["discrepancies"]["counts"]["diameter"] == 1
    assert model["discrepancies"]["counts"]["pending_review"] == 0


def test_handle_missing_needs_a_drawing_with_handles():
    schedule = build_schedule(
        [_bar("N1", "E1", "H1"), _bar("N2", "E2", "GONE")],
        project_name="Obsoletos",
    )
    drawing = DrawingSnapshot(
        source_path="plano.dxf",
        source_format="dxf",
        units_hint="m",
        entities=[_block("H1", {"Bar_Mark": "N1", "Element_mark": "E1"})],
    )
    report = build_discrepancies(schedule, drawing, build_link_index(schedule, drawing))
    missing = [i for i in report["items"] if i["code"] == "handle_missing"]
    assert [i["subject"] for i in missing] == ["N2"]
    assert missing[0]["severity"] == "conflict"
    assert "GONE" in missing[0]["detail"]

    # Sin plano, o con un plano sin handles, no es verificable: no se acusa nada.
    none = build_discrepancies(schedule, None, build_link_index(schedule, None))
    assert none["counts"]["handle_missing"] == 0
    bare = DrawingSnapshot(source_path="p.dxf", source_format="dxf", units_hint="m", entities=[])
    empty = build_discrepancies(schedule, bare, build_link_index(schedule, bare))
    assert empty["counts"]["handle_missing"] == 0
