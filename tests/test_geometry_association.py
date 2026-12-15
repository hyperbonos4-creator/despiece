"""La proximidad no vincula una luz. El radio de 5 m solo busca candidatas.

Un líder que toca el trazo, o el mismo bloque, sí vinculan. El radio no se
acorta para hacer pasar estos casos.
"""

from __future__ import annotations

from pathlib import Path

import ezdxf

from despiece.cad.importer import import_drawing
from despiece.cad.units import ASSOCIATION_RADIUS_MM, GEOMETRY_CONTACT_MM
from despiece.intelligence.pipeline import interpret_file, schedule_from_interpretation
from despiece.models.proposal import WarningCode
from despiece.models.schedule import Schedule

BEAM = "V-101 30x40 4#5 inf / 2#4 sup Estribos #3 @20"


def _note(mark: str) -> str:
    return f"{mark} 30x40 4#5 inf / 2#4 sup Estribos #3 @20"


def _drawing(path: Path):
    doc = ezdxf.new("R2010")
    doc.header["$INSUNITS"] = 6
    for name in ("VIGAS", "COLUMNAS", "MUROS", "TEXTOS"):
        doc.layers.add(name)
    return doc, doc.modelspace()


def _interpret(doc, path: Path):
    doc.saveas(path)
    return interpret_file(path, project_name="asociacion")


def _by_id(result):
    return {item.element_id: item for item in result.proposals}


def _legs_near(proposal, meters: float) -> bool:
    for bar in proposal.bars:
        for length in bar.figure.legs.values():
            if abs(length - meters) <= 0.001:
                return True
    return False


def test_search_radius_stays_five_meters():
    assert ASSOCIATION_RADIUS_MM == 5000.0
    assert GEOMETRY_CONTACT_MM == 50.0
    assert GEOMETRY_CONTACT_MM < ASSOCIATION_RADIUS_MM


def test_unique_line_of_another_element_is_not_adopted(tmp_path: Path):
    doc, msp = _drawing(tmp_path / "otro.dxf")
    msp.add_line((0, 0), (5.8, 0), dxfattribs={"layer": "VIGAS"})
    msp.add_text(_note("V-102"), dxfattribs={"layer": "TEXTOS", "height": 0.1}).set_placement(
        (2.9, 0.8)
    )
    msp.add_leader([(2.9, 0.0), (2.9, 0.8)])
    msp.add_text(BEAM, dxfattribs={"layer": "TEXTOS", "height": 0.1}).set_placement((2.9, 4.0))

    _drawing_snapshot, result = _interpret(doc, tmp_path / "otro.dxf")
    proposals = _by_id(result)
    owner = proposals["V-102"]
    stranger = proposals["V-101"]

    assert owner.metadata["length_link"] == "linked"
    assert owner.metadata["link_evidence"] == "leader"
    assert abs(float(owner.metadata["length_m"]) - 5.8) < 0.001
    assert _legs_near(owner, 5.8)

    assert stranger.metadata["length_link"] == "candidate"
    assert stranger.metadata["claimed_by"] == "V-102"
    assert stranger.metadata["length_m"] is None
    assert stranger.needs_review is True
    assert any(w.code == WarningCode.PROXIMITY_ONLY for w in stranger.warnings)
    assert not _legs_near(stranger, 5.8)


def test_two_nearby_elements_keep_their_own_candidates(tmp_path: Path):
    doc, msp = _drawing(tmp_path / "dos.dxf")
    msp.add_line((0, 0), (5.8, 0), dxfattribs={"layer": "VIGAS"})
    msp.add_text(_note("V-101"), dxfattribs={"layer": "TEXTOS", "height": 0.1}).set_placement(
        (2.9, 1.0)
    )
    msp.add_line((30, 0), (37.2, 0), dxfattribs={"layer": "VIGAS"})
    msp.add_text(_note("V-102"), dxfattribs={"layer": "TEXTOS", "height": 0.1}).set_placement(
        (33.6, 1.0)
    )

    _snapshot, result = _interpret(doc, tmp_path / "dos.dxf")
    proposals = _by_id(result)
    first, second = proposals["V-101"], proposals["V-102"]
    assert first.metadata["candidate_count"] == 1
    assert second.metadata["candidate_count"] == 1
    assert abs(float(first.metadata["candidate_length_m"]) - 5.8) < 0.001
    assert abs(float(second.metadata["candidate_length_m"]) - 7.2) < 0.001
    assert first.metadata["length_m"] is None
    assert second.metadata["length_m"] is None
    assert first.metadata["claimed_by"] == ""
    assert second.metadata["claimed_by"] == ""
    assert not _legs_near(first, 5.8)
    assert not _legs_near(second, 7.2)
    assert not _legs_near(first, 7.2)
    assert not _legs_near(second, 5.8)


def test_leader_links_its_geometry_and_ignores_a_nearby_decoy(tmp_path: Path):
    doc, msp = _drawing(tmp_path / "lider.dxf")
    msp.add_line((0, 0), (5.8, 0), dxfattribs={"layer": "VIGAS"})
    msp.add_line((0, 2), (7.2, 2), dxfattribs={"layer": "VIGAS"})
    msp.add_text(BEAM, dxfattribs={"layer": "TEXTOS", "height": 0.1}).set_placement((2.9, 1.0))
    msp.add_leader([(2.9, 0.0), (2.9, 1.0)])

    _snapshot, result = _interpret(doc, tmp_path / "lider.dxf")
    proposal = _by_id(result)["V-101"]
    assert proposal.metadata["length_link"] == "linked"
    assert proposal.metadata["link_evidence"] == "leader"
    assert proposal.metadata["length_source"] == "geometry"
    assert abs(float(proposal.metadata["length_m"]) - 5.8) < 0.001
    assert proposal.metadata["unit_original"] == "m"
    assert proposal.metadata["unit_factor_to_mm"] == 1000.0
    assert _legs_near(proposal, 5.8)
    assert not _legs_near(proposal, 7.2)
    schedule = schedule_from_interpretation(result)
    assert schedule.status == "draft"
    assert schedule.approval_seal == ""


def test_several_geometries_without_leader_stay_ambiguous(tmp_path: Path):
    doc, msp = _drawing(tmp_path / "varias.dxf")
    msp.add_line((0, 0), (5.8, 0), dxfattribs={"layer": "VIGAS"})
    msp.add_line((0, 2), (7.2, 2), dxfattribs={"layer": "VIGAS"})
    msp.add_text(BEAM, dxfattribs={"layer": "TEXTOS", "height": 0.1}).set_placement((2.9, 1.0))

    _snapshot, result = _interpret(doc, tmp_path / "varias.dxf")
    proposal = _by_id(result)["V-101"]
    assert proposal.metadata["length_source"] == "ambiguous"
    assert proposal.metadata["length_link"] == "none"
    assert proposal.metadata["candidate_count"] == 2
    assert proposal.metadata["length_m"] is None
    assert proposal.metadata["candidate_length_m"] is None
    assert any(w.code == WarningCode.AMBIGUOUS_GEOMETRY for w in proposal.warnings)
    assert not _legs_near(proposal, 5.8)
    assert not _legs_near(proposal, 7.2)


def test_unique_geometry_four_meters_away_is_only_a_candidate(tmp_path: Path):
    doc, msp = _drawing(tmp_path / "cuatro.dxf")
    msp.add_line((0, 0), (5.8, 0), dxfattribs={"layer": "VIGAS"})
    msp.add_text(BEAM, dxfattribs={"layer": "TEXTOS", "height": 0.1}).set_placement((2.9, 4.0))

    _snapshot, result = _interpret(doc, tmp_path / "cuatro.dxf")
    proposal = _by_id(result)["V-101"]
    assert proposal.metadata["length_link"] == "candidate"
    assert proposal.metadata["candidate_count"] == 1
    assert abs(float(proposal.metadata["candidate_distance_mm"]) - 4000.0) < 1.0
    assert abs(float(proposal.metadata["candidate_length_m"]) - 5.8) < 0.001
    assert proposal.metadata["length_m"] is None
    assert proposal.needs_review is True
    assert not _legs_near(proposal, 5.8)


def test_geometry_outside_the_radius_is_not_a_candidate(tmp_path: Path):
    doc, msp = _drawing(tmp_path / "lejos.dxf")
    msp.add_line((0, 0), (5.8, 0), dxfattribs={"layer": "VIGAS"})
    msp.add_text(BEAM, dxfattribs={"layer": "TEXTOS", "height": 0.1}).set_placement((2.9, 6.0))

    _snapshot, result = _interpret(doc, tmp_path / "lejos.dxf")
    proposal = _by_id(result)["V-101"]
    assert proposal.metadata["length_source"] == "missing"
    assert proposal.metadata["candidate_count"] == 0
    assert proposal.metadata["candidate_length_m"] is None
    assert proposal.metadata["length_m"] is None
    assert not _legs_near(proposal, 5.8)


def test_coincident_and_overlapping_geometries_are_not_a_link(tmp_path: Path):
    doc, msp = _drawing(tmp_path / "coincide.dxf")
    msp.add_line((0, 0), (5.8, 0), dxfattribs={"layer": "VIGAS"})
    msp.add_line((0, 0.01), (5.8, 0.01), dxfattribs={"layer": "VIGAS"})
    msp.add_text(BEAM, dxfattribs={"layer": "TEXTOS", "height": 0.1}).set_placement((2.9, 1.0))

    _snapshot, result = _interpret(doc, tmp_path / "coincide.dxf")
    same = _by_id(result)["V-101"]
    assert same.metadata["length_link"] == "candidate"
    assert same.metadata["candidate_count"] == 2
    assert same.metadata["candidate_overlap"] is True
    assert abs(float(same.metadata["candidate_length_m"]) - 5.8) < 0.001
    assert same.metadata["length_m"] is None
    assert not _legs_near(same, 5.8)

    doc, msp = _drawing(tmp_path / "solape.dxf")
    msp.add_line((0, 0), (5.8, 0), dxfattribs={"layer": "VIGAS"})
    msp.add_line((2, 0.02), (6.0, 0.02), dxfattribs={"layer": "VIGAS"})
    msp.add_text(BEAM, dxfattribs={"layer": "TEXTOS", "height": 0.1}).set_placement((3.0, 1.0))
    _snapshot, result = _interpret(doc, tmp_path / "solape.dxf")
    partial = _by_id(result)["V-101"]
    assert partial.metadata["length_source"] == "ambiguous"
    assert partial.metadata["candidate_overlap"] is True
    assert partial.metadata["length_m"] is None
    assert partial.metadata["candidate_length_m"] is None
    assert not _legs_near(partial, 5.8)
    assert not _legs_near(partial, 4.0)


def test_layers_and_blocks_do_not_invent_a_link(tmp_path: Path):
    doc, msp = _drawing(tmp_path / "capas.dxf")
    msp.add_line((0, 0), (5.8, 0), dxfattribs={"layer": "VIGAS"})
    msp.add_line((0, 3.8), (5.8, 3.8), dxfattribs={"layer": "MUROS"})
    msp.add_line((40, 0), (46, 0), dxfattribs={"layer": "COLUMNAS"})
    msp.add_text(BEAM, dxfattribs={"layer": "TEXTOS", "height": 0.1}).set_placement((2.9, 4.0))

    own = doc.blocks.new("VIGA_B")
    own.add_line((0, 0), (6.2, 0), dxfattribs={"layer": "VIGAS"})
    own.add_text(
        _note("V-201"), dxfattribs={"layer": "TEXTOS", "height": 0.1}
    ).set_placement((0.3, 0.3))
    msp.add_blockref("VIGA_B", (80, 0))

    other = doc.blocks.new("OTRO")
    other.add_line((0, 0), (9.0, 0), dxfattribs={"layer": "VIGAS"})
    msp.add_blockref("OTRO", (0, 20))
    msp.add_text(_note("V-301"), dxfattribs={"layer": "TEXTOS", "height": 0.1}).set_placement(
        (4.5, 23.0)
    )

    drawing, result = _interpret(doc, tmp_path / "capas.dxf")
    proposals = _by_id(result)
    beam = proposals["V-101"]
    assert beam.metadata["length_link"] == "candidate"
    assert beam.metadata["candidate_count"] == 1
    assert beam.metadata["candidate_layers"] == "VIGAS"
    assert "MUROS" not in beam.metadata["candidate_layers"]
    assert "COLUMNAS" not in beam.metadata["candidate_layers"]
    assert abs(float(beam.metadata["candidate_length_m"]) - 5.8) < 0.001
    assert beam.metadata["length_m"] is None
    assert not _legs_near(beam, 5.8)

    grouped = proposals["V-201"]
    assert grouped.metadata["length_link"] == "linked"
    assert grouped.metadata["link_evidence"] == "block"
    assert abs(float(grouped.metadata["length_m"]) - 6.2) < 0.001
    assert _legs_near(grouped, 6.2)
    assert not _legs_near(grouped, 5.8)
    assert not _legs_near(grouped, 9.0)

    neighbor = proposals["V-301"]
    assert neighbor.metadata["length_link"] == "candidate"
    assert neighbor.metadata["link_evidence"] == ""
    assert abs(float(neighbor.metadata["candidate_length_m"]) - 9.0) < 0.001
    assert neighbor.metadata["length_m"] is None
    assert not _legs_near(neighbor, 9.0)
    assert not _legs_near(neighbor, 6.2)

    leaders = [entity for entity in drawing.entities if entity.kind == "leader"]
    assert leaders == []


def test_association_does_not_change_an_approved_schedule(tmp_path: Path):
    schedule = Schedule(
        project_name="cartilla-existente",
        status="approved",
        approval_seal="sello-previo",
        reviewed_by="ingeniero",
    )
    before = schedule.model_dump(mode="json")
    doc, msp = _drawing(tmp_path / "sello.dxf")
    msp.add_line((0, 0), (5.8, 0), dxfattribs={"layer": "VIGAS"})
    msp.add_text(BEAM, dxfattribs={"layer": "TEXTOS", "height": 0.1}).set_placement((2.9, 1.0))
    doc.saveas(tmp_path / "sello.dxf")
    import_drawing(tmp_path / "sello.dxf")
    assert schedule.model_dump(mode="json") == before
    assert schedule.status == "approved"
    assert schedule.approval_seal == "sello-previo"
