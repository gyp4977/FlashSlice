from flashslice.tools import call_tool, tool_schemas


def test_tool_registry_is_serializable():
    names = {item["name"] for item in tool_schemas()}
    assert {"probe_video", "detect_wangzhe_events", "render_video"} <= names
    probe = next(item for item in tool_schemas() if item["name"] == "probe_video")
    assert probe["inputSchema"]["properties"]["video_path"]["type"] == "string"


def test_game_detector_returns_explicit_preliminary_status(monkeypatch):
    from flashslice import event_index

    monkeypatch.setattr(event_index, "audio_reaction_candidates", lambda _: [])
    result = call_tool("detect_wangzhe_events", {"video_path": "data/example.mp4"})
    assert result["status"] == "preliminary"
    assert result["events"] == []

