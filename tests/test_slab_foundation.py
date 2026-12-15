from despiece.intelligence.annotations import parse_annotation
from despiece.intelligence.foundation import propose_footing_despiece
from despiece.intelligence.slab import propose_slab_despiece
from despiece.models.proposal import WarningCode


def test_parse_slab():
    text = "LOSA L-1 5.00x4.00 e=15 #4 @20 inf / #3 @25 sup"
    parsed = parse_annotation(text)
    assert parsed.element_type == "losa"
    assert parsed.element_id == "L-1"
    assert parsed.width_m == 5.0
    assert parsed.height_m == 4.0
    assert parsed.thickness_m == 0.15
    assert parsed.bottom_bars[0].diameter_code == "#4"
    assert parsed.bottom_bars[0].spacing_m == 0.20
    assert parsed.top_bars[0].diameter_code == "#3"
    assert parsed.top_bars[0].spacing_m == 0.25


def test_propose_slab_mesh_both_directions():
    parsed = parse_annotation("LOSA L-1 5.00x4.00 e=15 #4 @20 inf")
    proposal = propose_slab_despiece(parsed)
    assert proposal.element_type == "losa"
    # 2 direcciones para la capa inferior
    assert len(proposal.bars) == 2
    assert sum(b.quantity for b in proposal.bars) > 0


def test_parse_and_propose_footing():
    text = "Z-1 2.50x2.50 #6 @15 ambos sentidos 4#5 arranque"
    parsed = parse_annotation(text)
    assert parsed.element_type == "zapata"
    assert parsed.element_id == "Z-1"
    assert parsed.both_ways is True
    proposal = propose_footing_despiece(parsed)
    assert proposal.element_type == "zapata"
    assert any("dir-X" in b.notes or "dir-Y" in b.notes for b in proposal.bars)
    assert not any("arranque" in b.notes for b in proposal.bars)
    assert any(w.code == WarningCode.MISSING_LENGTH for w in proposal.warnings)
