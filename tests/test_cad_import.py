from pathlib import Path

import ezdxf

from despiece.cad.importer import import_drawing


def test_import_sample_dxf(tmp_path: Path):
    path = tmp_path / "beam.dxf"
    doc = ezdxf.new("R2010")
    doc.header["$INSUNITS"] = 6
    msp = doc.modelspace()
    msp.add_line((0, 0), (5.8, 0), dxfattribs={"layer": "ACERO"})
    msp.add_text("V-101", dxfattribs={"height": 0.1}).set_placement((0.2, 0.2))
    doc.saveas(path)

    drawing = import_drawing(path)
    assert drawing.source_format == "dxf"
    assert drawing.stats.get("line", 0) >= 1
    assert drawing.stats.get("text", 0) >= 1
    assert any(t.text and "V-101" in t.text for t in drawing.texts)
