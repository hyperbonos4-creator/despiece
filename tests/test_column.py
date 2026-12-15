from despiece.intelligence.annotations import parse_annotation
from despiece.intelligence.column import propose_column_despiece


def test_parse_column_annotation():
    text = "C-101 40x40 8#5 Estribos #3 @20 H=2.80"
    parsed = parse_annotation(text)
    assert parsed.element_type == "columna"
    assert parsed.element_id == "C-101"
    assert parsed.width_m == 0.40
    assert parsed.height_m == 0.40
    assert parsed.length_m == 2.80
    assert parsed.stirrups is not None
    assert parsed.stirrups.spacing_m == 0.20
    assert parsed.other_bars
    assert parsed.other_bars[0].diameter_code == "#5"
    assert parsed.other_bars[0].quantity == 8


def test_propose_column_despiece():
    parsed = parse_annotation("C-101 40x40 8#5 Estribos #3 @20 H=2.80")
    proposal = propose_column_despiece(parsed)
    assert proposal.element_type == "columna"
    assert len(proposal.bars) == 2
    longit = next(b for b in proposal.bars if b.notes == "longitudinal")
    stirrup = next(b for b in proposal.bars if "estribos" in b.notes)
    assert longit.quantity == 8
    # floor(2.80/0.20)+1 = 15
    assert stirrup.quantity == 15
