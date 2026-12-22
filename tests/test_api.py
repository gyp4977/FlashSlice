from fastapi.testclient import TestClient

from flashslice.api import create_app


def test_api_creates_session_and_lists_artifacts(tmp_path):
    client = TestClient(create_app(tmp_path / "flashslice.db"))
    assert client.get("/health").json() == {"status": "ok"}
    response = client.post("/api/sessions", json={"user_request": "测试请求"})
    assert response.status_code == 200
    session_id = response.json()["session_id"]
    session = client.get(f"/api/sessions/{session_id}").json()
    assert session["status"] == "created"
    assert session["tool_calls"] == []
    assert client.get(f"/api/sessions/{session_id}/artifacts").json()["files"] == []


def test_api_upload_persists_media_path(tmp_path):
    client = TestClient(create_app(tmp_path / "flashslice.db"))
    session_id = client.post("/api/sessions").json()["session_id"]
    response = client.post(
        f"/api/sessions/{session_id}/media",
        files={"file": ("match.mp4", b"fake video", "video/mp4")},
    )
    assert response.status_code == 200
    loaded = client.get(f"/api/sessions/{session_id}").json()
    assert loaded["media_path"].endswith("match.mp4")


def test_api_session_includes_message_history_and_empty_plan(tmp_path):
    client = TestClient(create_app(tmp_path / "flashslice.db"))
    session_id = client.post("/api/sessions").json()["session_id"]
    loaded = client.get(f"/api/sessions/{session_id}").json()
    assert loaded["messages"] == []
    assert loaded["edit_plan"] is None


def test_api_lists_sessions_and_supports_video_range(tmp_path):
    client = TestClient(create_app(tmp_path / "flashslice.db"))
    session_id = client.post("/api/sessions").json()["session_id"]
    uploaded = client.post(f"/api/sessions/{session_id}/media", files={"file": ("match.mp4", b"0123456789", "video/mp4")})
    response = client.get(f"/api/sessions/{session_id}/file", params={"path": uploaded.json()["path"]}, headers={"Range": "bytes=2-5"})
    assert response.status_code == 206
    assert response.content == b"2345"
    assert client.get("/api/sessions").json()["sessions"][0]["session_id"] == session_id


def test_api_can_rename_and_delete_session(tmp_path):
    client = TestClient(create_app(tmp_path / "flashslice.db"))
    session_id = client.post("/api/sessions").json()["session_id"]
    renamed = client.patch(f"/api/sessions/{session_id}", json={"name": "测试回放"})
    assert renamed.status_code == 200
    assert renamed.json()["name"] == "测试回放"
    deleted = client.delete(f"/api/sessions/{session_id}")
    assert deleted.status_code == 200
    assert client.get(f"/api/sessions/{session_id}").status_code == 404


def test_api_returns_agent_logs_file(tmp_path):
    client = TestClient(create_app(tmp_path / "flashslice.db"))
    session_id = client.post("/api/sessions").json()["session_id"]
    loaded = client.get(f"/api/sessions/{session_id}/logs")
    assert loaded.status_code == 200
    assert loaded.json()["logs"] == []
