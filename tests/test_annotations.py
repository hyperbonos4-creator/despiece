from despiece.intelligence.annotations import parse_annotation


def test_parse_typical_colombian_beam_note():
    text = "V-101 30x40 4#5 inf / 2#4 sup Estribos #3 @20"
    parsed = parse_annotation(text)
    assert parsed.element_id == "V-101"
    assert parsed.width_m == 0.30
    assert parsed.height_m == 0.40
    assert parsed.stirrups is not None
    assert parsed.stirrups.diameter_code == "#3"
    assert parsed.stirrups.spacing_m == 0.20
    assert any(b.diameter_code == "#5" for b in parsed.bottom_bars)
    assert any(b.diameter_code == "#4" for b in parsed.top_bars)
    assert parsed.bottom_bars[0].quantity == 4
    assert parsed.top_bars[0].quantity == 2


def test_parse_length_and_fraction_diameter():
    text = 'VIGA 12 L=6,20m 4 Ø 1/2" inferior'
    parsed = parse_annotation(text)
    assert parsed.element_id == "V-12"
    assert parsed.length_m == 6.20
    assert parsed.bottom_bars
    assert parsed.bottom_bars[0].diameter_code == '1/2"'


def test_concrete_section_in_mm_is_not_a_bar():
    column = parse_annotation("DETALLE COLUMNA C1 - 250x250 mm")
    assert column.element_id == "C-1"
    assert column.width_m == 0.25
    assert column.height_m == 0.25
    assert column.other_bars == []
    assert column.bottom_bars == []

    footing = parse_annotation("ZAPATA Z1 - 1200x1200x300 mm")
    assert footing.element_id == "Z-1"
    assert footing.width_m == 1.2
    assert footing.height_m == 1.2
    assert footing.thickness_m == 0.3
    assert footing.other_bars == []


def test_explicit_reinforcement_note_keeps_mark_and_metric_diameter():
    parsed = parse_annotation("4 barras longitudinales M001 Ø12 (sintetico)")
    assert parsed.element_id is None
    assert parsed.other_bars[0].quantity == 4
    assert parsed.other_bars[0].mark == "M001"
    assert parsed.other_bars[0].diameter_code == "12mm"

    stirrup = parse_annotation("Estribo M002 Ø8 @150 mm (sintetico)")
    assert stirrup.stirrups is not None
    assert stirrup.stirrups.mark == "M002"
    assert stirrup.stirrups.diameter_code == "8mm"
    assert stirrup.stirrups.spacing_m == 0.15

    grid = parse_annotation("Parrilla inferior M005 Ø12 - 9 barras por direccion")
    assert grid.bottom_bars[0].quantity == 9
    assert grid.bottom_bars[0].mark == "M005"
    assert grid.bottom_bars[0].per_direction is True
    assert grid.bottom_bars[0].diameter_code == "12mm"


def test_parse_stirrup_c_slash():
    text = "V-102 30x45 Est. #3 c/15"
    parsed = parse_annotation(text)
    assert parsed.stirrups is not None
    assert parsed.stirrups.spacing_m == 0.15
