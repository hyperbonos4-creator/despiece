from pathlib import Path

import ezdxf

from despiece.intelligence.annotations import parse_annotation
from despiece.intelligence.beam import propose_beam_despiece
from despiece.intelligence.pipeline import interpret_file, schedule_from_interpretation


def test_propose_beam_counts_stirrups():
    parsed = parse_annotation("V-101 30x40 4#5 inf / 2#4 sup Estribos #3 @20")
    proposal = propose_beam_despiece(parsed, length_m=5.80)
    assert proposal.element_id == "V-101"
    assert len(proposal.bars) == 3
    by_note = {b.notes: b for b in proposal.bars}
    assert by_note["inferior"].quantity == 4
    assert by_note["superior"].quantity == 2
    stirrup = next(b for b in proposal.bars if "estribos" in b.notes)
    # floor(5.80/0.20)+1 = 30
    assert stirrup.quantity == 30


def test_interpret_sample_dxf(tmp_path: Path):
    path = tmp_path / "beams.dxf"
    doc = ezdxf.new("R2010")
    doc.header["$INSUNITS"] = 6
    msp = doc.modelspace()
    doc.layers.add("ESTRUCTURA", color=1)
    doc.layers.add("TEXTOS", color=7)
    doc.layers.add("COTAS", color=4)
    msp.add_lwpolyline(
        [(0, 0), (5.80, 0), (5.80, 0.40), (0, 0.40)],
        close=True,
        dxfattribs={"layer": "ESTRUCTURA"},
    )
    msp.add_text(
        "V-101 30x40 4#5 inf / 2#4 sup Estribos #3 @20",
        dxfattribs={"layer": "TEXTOS", "height": 0.1},
    ).set_placement((0.2, 0.5))
    msp.add_text("L=5.80m", dxfattribs={"layer": "COTAS", "height": 0.1}).set_placement(
        (2.0, -0.2)
    )
    doc.saveas(path)

    _drawing, result = interpret_file(path, project_name="Test CAD")
    assert len(result.proposals) >= 1
    proposal = result.proposals[0]
    assert proposal.element_id == "V-101"
    # El texto no trae L= y no hay líder: la polilínea queda candidata.
    assert proposal.metadata["length_link"] == "candidate"
    assert proposal.metadata["length_m"] is None
    assert proposal.needs_review is True
    assert not any(bar.notes in {"inferior", "superior"} for bar in proposal.bars)
    schedule = schedule_from_interpretation(result)
    assert schedule.status == "draft"
    assert schedule.approval_seal == ""
    assert schedule.total_bars == 0
