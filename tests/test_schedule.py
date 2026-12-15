from despiece.geometry.figures_factory import straight
from despiece.models.bar import BarInstance
from despiece.schedule.builder import build_schedule, load_bars_json


def test_groups_identical_bars(tmp_path):
    bars = [
        BarInstance(
            diameter_code="#6",
            figure=straight(2.90),
            quantity=100,
            element_id="Z-1",
        ),
        BarInstance(
            diameter_code="#6",
            figure=straight(2.90),
            quantity=280,
            element_id="Z-1",
        ),
    ]
    schedule = build_schedule(bars, project_name="Test")
    assert len(schedule.marks) == 1
    assert schedule.marks[0].quantity == 380
    assert schedule.total_bars == 380


def test_sample_json_cartilla():
    meta, bars = load_bars_json("examples/sample_bars.json")
    schedule = build_schedule(bars, **meta)
    assert schedule.total_bars == 380 + 24 + 48
    assert schedule.total_weight_kg > 0
    assert len(schedule.rows()) == 3
