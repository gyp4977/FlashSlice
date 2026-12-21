from flashslice.session_store import SessionStore


def test_session_store_persists_sessions_and_tool_calls(tmp_path):
    store = SessionStore(tmp_path / "flashslice.db")
    session = store.create("测试请求")
    assert session["status"] == "created"
    store.update(session["session_id"], status="completed", media_path="video.mp4", final_text="完成")
    store.record_tool_call(session["session_id"], "probe_video", {"video_path": "a.mp4"}, {"ok": True})
    loaded = store.get(session["session_id"])
    assert loaded["status"] == "completed"
    assert loaded["final_text"] == "完成"
    assert loaded["media_path"] == "video.mp4"
    assert store.list_tool_calls(session["session_id"])[0]["tool_name"] == "probe_video"
