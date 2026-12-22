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


def test_probe_video_uses_utf8_subprocess_decoding(monkeypatch, tmp_path):
    from flashslice import media

    video = tmp_path / "sample.mp4"
    video.write_bytes(b"video")
    calls = {}

    class Completed:
        returncode = 0
        stderr = ""
        stdout = '{"streams": [], "format": {"duration": "1.0", "format_name": "mp4"}}'

    def fake_run(*args, **kwargs):
        calls.update(kwargs)
        return Completed()

    monkeypatch.setattr(media.subprocess, "run", fake_run)
    result = media.probe_video(video)
    assert result["duration"] == 1.0
    assert calls["encoding"] == "utf-8"
    assert calls["errors"] == "replace"


def test_create_edit_plan_accepts_model_start_end_fields(monkeypatch, tmp_path):
    from flashslice import tools
    from flashslice.session import SessionContext

    context = SessionContext.from_id("test_plan_fields", work_base=tmp_path / "work", output_base=tmp_path / "outputs")
    monkeypatch.setattr(tools, "_session", lambda arguments: context)
    result = tools.create_edit_plan_tool({
        "source_video": "match.mp4",
        "segments": [{"start": 10, "end": 15, "role": "teamfight"}],
        "_session_id": "test_plan_fields",
    })
    assert result["ok"] is True
    assert result["plan"]["segments"][0]["source_start"] == 10
    assert result["plan"]["segments"][0]["source_end"] == 15


def test_create_edit_plan_maps_model_type_to_role(monkeypatch, tmp_path):
    from flashslice import tools
    from flashslice.session import SessionContext

    context = SessionContext.from_id("test_plan_type", work_base=tmp_path / "work", output_base=tmp_path / "outputs")
    monkeypatch.setattr(tools, "_session", lambda arguments: context)
    result = tools.create_edit_plan_tool({
        "source_video": "match.mp4",
        "segments": [{"start": 10, "end": 15, "type": "teamfight", "evidence": "kill feed"}],
        "_session_id": "test_plan_type",
    })
    assert result["plan"]["segments"][0]["role"] == "teamfight"


def test_session_context_read_does_not_create_orphan_directories(tmp_path):
    from flashslice.session import SessionContext
    context = SessionContext.from_id("read_only", work_base=tmp_path / "work", output_base=tmp_path / "outputs")
    assert not context.work_root.exists()
    assert not context.output_root.exists()


def test_plan_and_render_paths_use_canonical_session_directories(monkeypatch, tmp_path):
    from pathlib import Path
    from flashslice import tools
    from flashslice.session import SessionContext
    context = SessionContext.from_id("canonical_paths", work_base=tmp_path / "work", output_base=tmp_path / "outputs")
    monkeypatch.setattr(tools, "_session", lambda arguments: context)
    plan = tools.create_edit_plan_tool({"source_video": "match.mp4", "plan_path": str(context.work_root / "plan" / "custom.json"), "segments": [{"start": 1, "end": 3}], "_session_id": "canonical_paths"})
    assert Path(plan["plan_path"]).parent.name == "plans"

