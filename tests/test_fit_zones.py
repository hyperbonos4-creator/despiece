"""Encuadre por zonas: el Fit puede ir a una agrupación de la geometría, no solo a «todo»."""

from __future__ import annotations

from despiece.models.drawing import DrawingEntity, DrawingSnapshot
from despiece.visualization.cad_viewer.zones import build_fit, fit_zones, zone_camera


def _drawing(entities: list[DrawingEntity]) -> DrawingSnapshot:
    return DrawingSnapshot(source_path="zonas.dxf", source_format="dxf", entities=entities)


def _lines(prefix: str, x0: float, y0: float, n: int, layer: str = "0") -> list[DrawingEntity]:
    """n líneas horizontales de 100 de largo, separadas 2.5 en vertical."""
    return [
        DrawingEntity(
            id=f"{prefix}{i}",
            kind="line",
            layer=layer,
            points=[(x0, y0 + i * 2.5, 0.0), (x0 + 100.0, y0 + i * 2.5, 0.0)],
        )
        for i in range(n)
    ]


def _two_plants() -> DrawingSnapshot:
    return _drawing(_lines("A", 0.0, 0.0, 80) + _lines("B", 10_000.0, 0.0, 10, layer="DETALLE"))


def test_separate_clusters_become_zones_ordered_by_size():
    zones = fit_zones(_two_plants())
    assert [z.entities for z in zones] == [80, 10]
    first, second = zones
    assert first.bbox[0] == 0.0 and first.bbox[2] == 100.0
    assert second.bbox[0] == 10_000.0 and second.bbox[2] == 10_100.0
    assert abs(first.share - 80 / 90) < 1e-9
    assert "izquierda" in first.label and "derecha" in second.label


def test_a_long_line_does_not_glue_two_zones_together():
    glue = DrawingEntity(
        id="EJE", kind="line", points=[(0.0, 300.0, 0.0), (10_100.0, 300.0, 0.0)]
    )
    zones = fit_zones(_drawing(_lines("A", 0.0, 0.0, 80) + _lines("B", 10_000.0, 0.0, 10) + [glue]))
    sizes = sorted(z.entities for z in zones)
    assert sizes[-2:] == [10, 80]


def test_initial_view_goes_to_main_zone_and_says_so():
    drawing = _two_plants()
    cam, fit = build_fit(drawing)
    assert fit["initial"] == "z1"
    assert "Zona 1" in fit["note"] and "Todo el plano" in fit["note"]
    assert cam.max_x < 1_000.0  # no incluye la zona lejana
    # «todo» sigue disponible y sí la incluye
    all_box = [float(v) for v in fit["all"].split()]
    assert all_box[0] + all_box[2] > 10_000.0
    assert [z["id"] for z in fit["zones"]] == ["z1", "z2"]


def test_single_cluster_keeps_the_whole_view():
    drawing = _drawing(_lines("A", 0.0, 0.0, 40))
    cam, fit = build_fit(drawing)
    assert fit["initial"] == "visible"
    assert fit["note"] == ""
    assert cam.view_box() == fit["all"]


def test_balanced_clusters_do_not_pick_a_main_zone():
    drawing = _drawing(_lines("A", 0.0, 0.0, 40) + _lines("B", 10_000.0, 0.0, 40))
    _, fit = build_fit(drawing)
    assert fit["initial"] == "visible"
    assert len(fit["zones"]) == 2


def test_tiny_drawings_have_no_zones():
    assert fit_zones(_drawing(_lines("A", 0.0, 0.0, 3))) == []
    _, fit = build_fit(_drawing(_lines("A", 0.0, 0.0, 3)))
    assert fit["zones"] == [] and fit["initial"] == "visible"


def test_visible_layers_fit_differs_from_all_when_a_layer_is_off():
    drawing = _two_plants()
    cam, fit = build_fit(drawing, layers_on={"0": True, "DETALLE": False})
    assert fit["layers_hidden"] is True
    assert fit["all"] != fit["visible"]
    # con la capa del detalle apagada solo queda una zona y el encuadre es ese
    assert [z["entities"] for z in fit["zones"]] == [80]
    assert cam.max_x < 1_000.0


def test_zone_camera_takes_nearby_text_but_not_far_text():
    drawing = _two_plants()
    drawing.entities.append(
        DrawingEntity(id="T-NEAR", kind="text", points=[(105.0, 10.0, 0.0)])
    )
    drawing.entities.append(
        DrawingEntity(id="T-FAR", kind="text", points=[(5_000.0, 10.0, 0.0)])
    )
    zone = fit_zones(drawing)[0]
    cam = zone_camera(drawing, zone)
    assert cam.max_x == 105.0


def test_view_model_exposes_fit_and_starts_on_the_initial_view():
    from despiece.models.schedule import Schedule
    from despiece.visualization.api import build_view_model

    model = build_view_model(_two_plants(), Schedule(project_name="Z"))
    fit = model["drawing"]["fit"]
    assert fit["initial"] == "z1"
    zone = next(z for z in fit["zones"] if z["id"] == "z1")
    assert model["view_box"] == zone["view_box"]
    assert model["svg"].count(f'viewBox="{zone["view_box"]}"') == 1
