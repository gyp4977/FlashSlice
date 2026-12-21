from flashslice.domain import EditPlan, Segment


def test_edit_plan_round_trip(tmp_path):
    plan = EditPlan(source_video="video.mp4", segments=[Segment(1, 4)])
    path = plan.save(tmp_path / "plan.json")
    loaded = EditPlan.load(path)
    assert loaded.source_video == "video.mp4"
    assert loaded.segments[0].source_end == 4

