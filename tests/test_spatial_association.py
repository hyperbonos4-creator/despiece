"""La asociación usa el plano, no una tolerancia fija de una unidad de dibujo."""

from __future__ import annotations

from pathlib import Path

import ezdxf

from despiece.intelligence.pipeline import interpret_file


def _interpret(
    tmp_path: Path,
    texts: list[tuple],
    *,
    insunits: int = 4,
    height: float = 20,
    leaders: tuple[tuple[tuple[float, float], tuple[float, float]], ...] = (),
    frames: tuple[tuple[tuple[float, float], ...], ...] = (),
    block: tuple[tuple, ...] | None = None,
):
    path = tmp_path / "detalles.dxf"
    doc = ezdxf.new("R2010")
    doc.header["$INSUNITS"] = insunits
    space = doc.modelspace()
    for item in texts:
        wording, x, y = item[0], item[1], item[2]
        rotation = item[3] if len(item) > 3 else 0
        space.add_text(
            wording,
            dxfattribs={"height": height, "rotation": rotation, "layer": "D-TEXTO"},
        ).set_placement((x, y))
    for arrow, landing in leaders:
        space.add_leader([arrow, landing])
    for corners in frames:
        space.add_lwpolyline(list(corners), close=True, dxfattribs={"layer": "D-CONCRETO"})
    if block:
        definition = doc.blocks.new("DET_C1")
        for wording, x, y in block:
            definition.add_text(
                wording,
                dxfattribs={"height": height, "layer": "D-TEXTO"},
            ).set_placement((x, y))
        space.add_blockref("DET_C1", (0, 0))
    doc.saveas(path)
    return interpret_file(path, project_name="asociacion")


def _marks(result, element_id: str) -> set[str]:
    found = set()
    for proposal in result.proposals:
        if proposal.element_id != element_id:
            continue
        for item in proposal.metadata.get("recognized") or []:
            if item.get("mark"):
                found.add(item["mark"])
    return found


def _pending_codes(result) -> set[str]:
    return {str(item.get("code")) for item in result.pending_associations}


def test_close_note_stays_with_its_title(tmp_path: Path):
    _drawing, result = _interpret(
        tmp_path,
        [
            ("DETALLE COLUMNA C1 - 250x250 mm", 0, 400),
            ("4 barras longitudinales M001 Ø12", 0, 120),
        ],
    )
    assert _marks(result, "C-1") == {"M001"}
    assert result.proposals[0].metadata["associations"][0]["level"] == "spatial"


def test_far_vertical_note_is_not_assigned(tmp_path: Path):
    _drawing, result = _interpret(
        tmp_path,
        [
            ("DETALLE COLUMNA C1 - 250x250 mm", 0, 400),
            ("4 barras longitudinales M001 Ø12", 0, -8000),
        ],
    )
    assert _marks(result, "C-1") == set()
    assert "proximity_only" in _pending_codes(result) or "no_host" in _pending_codes(result)


def test_same_x_with_both_regions_does_not_assign(tmp_path: Path):
    _drawing, result = _interpret(
        tmp_path,
        [
            ("DETALLE COLUMNA C1 - 250x250 mm", 0, 300),
            ("DETALLE VIGA V1 - 250x350 mm", 0, 0),
            ("4 barras longitudinales M001 Ø12", 0, -100),
        ],
    )
    assert all(
        not {item["mark"] for item in proposal.metadata.get("recognized") or [] if item.get("mark")}
        for proposal in result.proposals
    )
    assert "ambiguous_spatial" in _pending_codes(result)


def test_overlapping_frames_do_not_assign(tmp_path: Path):
    _drawing, result = _interpret(
        tmp_path,
        [
            ("DETALLE COLUMNA C1 - 250x250 mm", 50, 150),
            ("DETALLE COLUMNA C2 - 300x300 mm", 250, 150),
            ("4 barras longitudinales M001 Ø12", 150, 80),
        ],
        frames=(
            ((0, 0), (200, 0), (200, 200), (0, 200)),
            ((100, 0), (300, 0), (300, 200), (100, 200)),
        ),
    )
    assert _marks(result, "C-1") == set()
    assert _marks(result, "C-2") == set()


def test_rotated_title_uses_its_own_axis(tmp_path: Path):
    _drawing, result = _interpret(
        tmp_path,
        [
            ("DETALLE COLUMNA C1 - 250x250 mm", 0, 0, 90),
            ("4 barras longitudinales M001 Ø12", 300, 0, 90),
            ("DETALLE COLUMNA C2 - 300x300 mm", 0, 2000, 0),
        ],
    )
    assert _marks(result, "C-1") == {"M001"}
    assert _marks(result, "C-2") == set()


def test_note_order_does_not_change_the_owner(tmp_path: Path):
    _drawing, result = _interpret(
        tmp_path,
        [
            ("4 barras longitudinales M003 Ø12", 1000, 200),
            ("Estribo M004 Ø8 @150 mm", 1000, 80),
            ("DETALLE VIGA V1 - 250x350 mm", 1000, 400),
        ],
    )
    assert _marks(result, "V-1") == {"M003", "M004"}


def test_repeated_identifier_follows_each_column(tmp_path: Path):
    _drawing, result = _interpret(
        tmp_path,
        [
            ("DETALLE COLUMNA C1 - 250x250 mm", 0, 400),
            ("4 barras longitudinales M001 Ø12", 0, 200),
            ("DETALLE COLUMNA C1 - 250x250 mm", 2500, 400),
            ("8 barras longitudinales M008 Ø10", 2500, 200),
        ],
    )
    assert [proposal.element_id for proposal in result.proposals] == ["C-1", "C-1"]
    assert len({proposal.proposal_id for proposal in result.proposals}) == 2
    recognized = [
        {item["mark"] for item in proposal.metadata.get("recognized") or [] if item.get("mark")}
        for proposal in result.proposals
    ]
    assert recognized == [{"M001"}, {"M008"}]


def test_explicit_leader_reaches_the_far_title(tmp_path: Path):
    _drawing, result = _interpret(
        tmp_path,
        [
            ("DETALLE COLUMNA C1 - 250x250 mm", 0, 400),
            ("DETALLE COLUMNA C2 - 300x300 mm", 2000, 400),
            ("4 barras longitudinales M001 Ø12", 0, -2000),
        ],
        leaders=(((2000, 400), (0, -2000)),),
    )
    assert _marks(result, "C-2") == {"M001"}
    assert _marks(result, "C-1") == set()
    evidence = result.proposals[1].metadata["associations"][0]
    assert evidence["level"] == "leader"


def test_leader_overrides_the_near_column(tmp_path: Path):
    _drawing, result = _interpret(
        tmp_path,
        [
            ("DETALLE COLUMNA C1 - 250x250 mm", 0, 400),
            ("4 barras longitudinales M001 Ø12", 0, 200),
            ("DETALLE COLUMNA C2 - 300x300 mm", 2000, 400),
        ],
        leaders=(((2000, 400), (0, 200)),),
    )
    assert _marks(result, "C-2") == {"M001"}
    assert _marks(result, "C-1") == set()


def test_same_geometry_in_mm_cm_and_m(tmp_path: Path):
    cases = (
        (4, 20, 400, 0),
        (5, 2, 40, 0),
        (6, 0.02, 0.4, 0),
    )
    for insunits, height, title_y, note_y in cases:
        _drawing, result = _interpret(
            tmp_path,
            [
                ("DETALLE COLUMNA C1 - 250x250 mm", 0, title_y),
                ("4 barras longitudinales M001 Ø12", 0, note_y),
            ],
            insunits=insunits,
            height=height,
        )
        assert _marks(result, "C-1") == {"M001"}


def test_unknown_unit_does_not_use_spatial_proximity(tmp_path: Path):
    _drawing, result = _interpret(
        tmp_path,
        [
            ("DETALLE COLUMNA C1 - 250x250 mm", 0, 400),
            ("4 barras longitudinales M001 Ø12", 0, 200),
        ],
        insunits=0,
    )
    assert _marks(result, "C-1") == set()
    assert "unreliable_units" in _pending_codes(result)


def test_note_outside_the_detail_frame_stays_out(tmp_path: Path):
    _drawing, result = _interpret(
        tmp_path,
        [
            ("DETALLE COLUMNA C1 - 250x250 mm", 100, 100),
            ("4 barras longitudinales M001 Ø12", 100, -40),
        ],
        frames=(((0, 0), (300, 0), (300, 300), (0, 300)),),
    )
    assert _marks(result, "C-1") == set()
    assert "outside_detail" in _pending_codes(result)


def test_block_groups_a_note_that_is_far_in_the_block(tmp_path: Path):
    _drawing, result = _interpret(
        tmp_path,
        [],
        block=(
            ("DETALLE COLUMNA C1 - 250x250 mm", 0, 0),
            ("4 barras longitudinales M001 Ø12", 0, -2000),
        ),
    )
    assert _marks(result, "C-1") == {"M001"}
    assert result.proposals[0].metadata["associations"][0]["level"] == "block"


def test_explicit_identifier_beats_the_near_title(tmp_path: Path):
    _drawing, result = _interpret(
        tmp_path,
        [
            ("DETALLE COLUMNA C1 - 250x250 mm", 0, 400),
            ("DETALLE COLUMNA C2 - 300x300 mm", 2000, 400),
            ("Refuerzo C1 4 barras longitudinales M001 Ø12", 2000, 200),
        ],
    )
    assert _marks(result, "C-1") == {"M001"}
    assert _marks(result, "C-2") == set()
    assert result.proposals[0].metadata["associations"][0]["level"] == "identifier"
