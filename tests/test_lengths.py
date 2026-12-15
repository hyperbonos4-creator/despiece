from despiece.geometry.figures_factory import closed_stirrup, straight
from despiece.geometry.lengths import developed_length
from despiece.models.diameters import resolve_diameter


def test_straight_length_without_hooks():
    fig = straight(2.90, hooks="none")
    d = resolve_diameter("#6")
    assert developed_length(fig, d) == 2.90


def test_straight_with_hooks_adds_allowance():
    fig = straight(2.90, hooks="both")
    d = resolve_diameter("#4")
    length = developed_length(fig, d)
    assert length > 2.90


def test_closed_stirrup_perimeter():
    fig = closed_stirrup(0.25, 0.40)
    d = resolve_diameter("#3")
    length = developed_length(fig, d)
    # 2*(0.25+0.40) = 1.30 + ganchos
    assert length > 1.30
