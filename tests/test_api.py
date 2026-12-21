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
