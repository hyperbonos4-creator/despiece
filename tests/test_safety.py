from despiece.intelligence.annotations import parse_annotation
from despiece.intelligence.beam import propose_beam_despiece
from despiece.intelligence.column import propose_column_despiece
from despiece.intelligence.foundation import FoundationDefaults, propose_footing_despiece
from despiece.intelligence.slab import SlabDefaults, propose_slab_despiece
from despiece.models.proposal import Confidence


def test_beam_assumptions_force_review_and_block_high():
    parsed = parse_annotation("V-101 30x40 4#5 inf / 2#4 sup Estribos #3 @20")
    proposal = propose_beam_despiece(parsed, length_m=5.80)
    assert proposal.assumptions, "debe registrar supuestos (cover/hooks)"
    assert proposal.needs_review is True
    assert proposal.confidence != Confidence.HIGH


def test_column_assumptions_force_review():
    parsed = parse_annotation("C-101 40x40 8#5 Estribos #3 @20 H=2.80")
    proposal = propose_column_despiece(parsed)
    assert proposal.needs_review is True
    assert proposal.confidence != Confidence.HIGH
    assert any("cover" in a or "hooks" in a for a in proposal.assumptions)


def test_slab_both_ways_not_forced_silently():
    parsed = parse_annotation("LOSA L-1 5.00x4.00 e=15 #4 @20 inf")
    # Sin sugerir ambos sentidos → solo una dirección
    proposal = propose_slab_despiece(
        parsed, defaults=SlabDefaults(suggest_both_ways=False)
    )
    assert len(proposal.bars) == 1
    assert proposal.metadata.get("both_ways") is False


def test_slab_suggest_both_ways_is_explicit_assumption():
    parsed = parse_annotation("LOSA L-1 5.00x4.00 e=15 #4 @20 inf")
    proposal = propose_slab_despiece(parsed)
    assert proposal.metadata.get("both_ways") is True
    assert proposal.needs_review is True
    assert any("both_ways" in a for a in proposal.assumptions)


def test_footing_respects_explicit_ambos():
    parsed = parse_annotation("Z-1 2.50x2.50 #6 @15 ambos sentidos")
    proposal = propose_footing_despiece(
        parsed, defaults=FoundationDefaults(suggest_both_ways=False)
    )
    assert parsed.both_ways is True
    assert len(proposal.bars) >= 2
