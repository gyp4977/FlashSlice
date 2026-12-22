from __future__ import annotations

import os
import json
import time
import mimetypes
import shutil
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

from pydantic import BaseModel
try:
    from fastapi import File, Request, UploadFile
except ImportError:  # API startup will provide a clearer optional-dependency error.
    File = None  # type: ignore[assignment]
    Request = Any  # type: ignore[misc,assignment]
    UploadFile = Any  # type: ignore[misc,assignment]

from .agent.model_client import OpenAICompatibleClient
from .agent.runtime import ToolCallingAgent
from .config import ModelSettings
from .session import SessionContext
from .session_store import SessionStore


class CreateSessionBody(BaseModel):
    user_request: str | None = None


class MessageBody(BaseModel):
    message: str
    max_steps: int = 12


class RenameSessionBody(BaseModel):
    name: str


def create_app(db_path: str | Path | None = None):
    try:
        from fastapi import FastAPI, HTTPException
        from fastapi.middleware.cors import CORSMiddleware
    except ImportError as error:
        raise RuntimeError("缺少 Web 依赖，请运行 python -m pip install -e .[web]") from error

    app = FastAPI(title="FlashSlice API", version="0.1.0")
    origins = [item.strip() for item in os.getenv("FLASHSLICE_CORS_ORIGINS", "http://localhost:3000").split(",") if item.strip()]
    app.add_middleware(CORSMiddleware, allow_origins=origins, allow_credentials=True, allow_methods=["*"], allow_headers=["*"])
    store = SessionStore(db_path)
    executor = ThreadPoolExecutor(max_workers=2, thread_name_prefix="flashslice-agent")

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.post("/api/sessions")
    def create_session(body: CreateSessionBody | None = None) -> dict[str, Any]:
        return store.create(body.user_request if body else None)

    @app.get("/api/sessions")
    def list_sessions() -> dict[str, Any]:
        return {"sessions": store.list_sessions()}

    @app.get("/api/sessions/{session_id}")
    def get_session(session_id: str) -> dict[str, Any]:
        session = store.get(session_id)
        if not session:
            raise HTTPException(status_code=404, detail="session not found")
        session["tool_calls"] = store.list_tool_calls(session_id)
        session["messages"] = store.list_messages(session_id)
        plans = [
            call.get("result", {}).get("plan")
            for call in session["tool_calls"]
            if call.get("tool_name") == "create_edit_plan"
            and isinstance(call.get("result"), dict)
            and isinstance(call.get("result", {}).get("plan"), dict)
        ]
        session["edit_plan"] = plans[-1] if plans else None
        return session

    @app.patch("/api/sessions/{session_id}")
    def rename_session(session_id: str, body: RenameSessionBody) -> dict[str, Any]:
        session = store.get(session_id)
        if not session:
            raise HTTPException(status_code=404, detail="session not found")
        name = body.name.strip()
        if not name:
            raise HTTPException(status_code=400, detail="session name cannot be empty")
        store.rename(session_id, name[:80])
        return store.get(session_id) or {"session_id": session_id, "name": name[:80]}

    @app.delete("/api/sessions/{session_id}")
    def delete_session(session_id: str) -> dict[str, Any]:
        session = store.get(session_id)
        if not session:
            raise HTTPException(status_code=404, detail="session not found")
        if session.get("status") in {"queued", "running"}:
            raise HTTPException(status_code=409, detail="cannot delete a running session")
        context = SessionContext.from_id(session_id)
        store.delete(session_id)
        for root in (context.work_root, context.output_root):
            if root.exists():
                shutil.rmtree(root, ignore_errors=True)
        return {"session_id": session_id, "deleted": True}

    @app.post("/api/sessions/{session_id}/media")
    async def upload_media(session_id: str, file: UploadFile = File(...)) -> dict[str, Any]:
        if not store.get(session_id):
            raise HTTPException(status_code=404, detail="session not found")
        context = SessionContext.from_id(session_id)
        filename = Path(file.filename or "upload.mp4").name
        if not filename.lower().endswith((".mp4", ".mkv", ".mov", ".webm", ".avi")):
            raise HTTPException(status_code=400, detail="unsupported video extension")
        target = context.work_root / "raw" / filename
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("wb") as output:
            while chunk := await file.read(1024 * 1024):
                output.write(chunk)
        store.update(session_id, media_path=str(target.resolve()))
        return {"session_id": session_id, "path": str(target.resolve()), "filename": filename, "size_bytes": target.stat().st_size}

    def run_agent(session_id: str, message: str, max_steps: int) -> None:
        store.update(session_id, status="running", user_request=message, error="")

        def on_event(event: dict[str, Any]) -> None:
            if event.get("type") == "tool_call":
                result = event.get("result")
                if isinstance(result, dict) and "vision_images" in result:
                    result = {key: value for key, value in result.items() if key != "vision_images"}
                store.record_tool_call(session_id, event["name"], event.get("arguments", {}), result, event.get("status", "completed"))

        try:
            settings = ModelSettings.from_env()
            state = ToolCallingAgent(OpenAICompatibleClient(settings), max_steps=max_steps, event_callback=on_event).run(
                message, session_id=session_id,
            )
            final_messages = [item for item in state.messages if item.get("role") == "assistant" and item.get("content")]
            final_text = final_messages[-1]["content"] if final_messages else ""
            if final_text:
                store.record_message(session_id, "assistant", final_text)
            store.update(session_id, status="completed", final_text=final_text, error="")
        except Exception as error:  # noqa: BLE001
            store.update(session_id, status="failed", error=str(error))

    @app.post("/api/sessions/{session_id}/messages")
    def send_message(session_id: str, body: MessageBody) -> dict[str, Any]:
        session = store.get(session_id)
        if not session:
            raise HTTPException(status_code=404, detail="session not found")
        if session["status"] == "running":
            raise HTTPException(status_code=409, detail="session is already running")
        media_path = session.get("media_path")
        message = body.message
        if media_path:
            message = f"当前会话上传的视频路径是：{media_path}\n用户需求：{body.message}"
        store.record_message(session_id, "user", body.message)
        store.update(session_id, status="queued", user_request=message, error="")
        executor.submit(run_agent, session_id, message, body.max_steps)
        return {"session_id": session_id, "status": "queued"}

    @app.get("/api/sessions/{session_id}/events")
    def session_events(session_id: str) -> dict[str, Any]:
        if not store.get(session_id):
            raise HTTPException(status_code=404, detail="session not found")
        return {"session_id": session_id, "events": store.list_tool_calls(session_id)}

    @app.get("/api/sessions/{session_id}/stream")
    def stream_session(session_id: str):
        from fastapi.responses import StreamingResponse

        if not store.get(session_id):
            raise HTTPException(status_code=404, detail="session not found")

        def generate():
            sent = 0
            deadline = time.monotonic() + 3600
            while time.monotonic() < deadline:
                session = store.get(session_id)
                calls = store.list_tool_calls(session_id)
                for event in calls[sent:]:
                    yield f"event: tool_call\ndata: {json.dumps(event, ensure_ascii=False)}\n\n"
                sent = len(calls)
                if session and session.get("status") in {"completed", "failed"}:
                    yield f"event: session\ndata: {json.dumps(session, ensure_ascii=False)}\n\n"
                    return
                yield ": heartbeat\n\n"
                time.sleep(1)

        return StreamingResponse(generate(), media_type="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})

    @app.get("/api/sessions/{session_id}/artifacts")
    def artifacts(session_id: str) -> dict[str, Any]:
        if not store.get(session_id):
            raise HTTPException(status_code=404, detail="session not found")
        context = SessionContext.from_id(session_id)
        roots = [context.work_root, context.output_root]
        files = []
        for root in roots:
            if root.exists():
                files.extend({"path": str(item.resolve()), "relative_path": str(item.relative_to(root)), "kind": "output" if root == context.output_root else "work"} for item in root.rglob("*") if item.is_file())
        return {"session_id": session_id, "files": files}

    @app.get("/api/sessions/{session_id}/file")
    def artifact_file(session_id: str, path: str, request: Request):
        from fastapi.responses import FileResponse, StreamingResponse

        if not store.get(session_id):
            raise HTTPException(status_code=404, detail="session not found")
        context = SessionContext.from_id(session_id)
        candidate = Path(path).expanduser().resolve()
        allowed_roots = [context.work_root.resolve(), context.output_root.resolve()]
        if not any(candidate == root or root in candidate.parents for root in allowed_roots):
            raise HTTPException(status_code=403, detail="file is outside session scope")
        if not candidate.is_file():
            raise HTTPException(status_code=404, detail="file not found")
        media_type = mimetypes.guess_type(candidate.name)[0] or "application/octet-stream"
        range_header = request.headers.get("range")
        if not range_header:
            return FileResponse(candidate, media_type=media_type, headers={"Accept-Ranges": "bytes", "Content-Disposition": "inline"})
        try:
            unit, value = range_header.split("=", 1)
            if unit.strip().lower() != "bytes":
                raise ValueError
            start_text, end_text = value.split(",", 1)[0].split("-", 1)
            size = candidate.stat().st_size
            if start_text:
                start = int(start_text)
                end = int(end_text) if end_text else size - 1
            else:
                suffix = int(end_text)
                start, end = max(0, size - suffix), size - 1
            if start < 0 or start >= size or end < start:
                raise ValueError
            end = min(end, size - 1)
        except (ValueError, IndexError):
            return FileResponse(candidate, status_code=416, headers={"Content-Range": f"bytes */{candidate.stat().st_size}"})

        length = end - start + 1
        def read_range():
            with candidate.open("rb") as stream:
                stream.seek(start)
                remaining = length
                while remaining:
                    chunk = stream.read(min(1024 * 1024, remaining))
                    if not chunk:
                        break
                    remaining -= len(chunk)
                    yield chunk
        return StreamingResponse(read_range(), status_code=206, media_type=media_type, headers={
            "Accept-Ranges": "bytes", "Content-Range": f"bytes {start}-{end}/{candidate.stat().st_size}",
            "Content-Length": str(length), "Content-Disposition": "inline",
        })

    return app


def main() -> int:
    try:
        import uvicorn
    except ImportError as error:
        raise SystemExit("缺少 Web 依赖，请运行 python -m pip install -e .[web]") from error
    uvicorn.run("flashslice.api:create_app", factory=True, host=os.getenv("FLASHSLICE_HOST", "127.0.0.1"), port=int(os.getenv("FLASHSLICE_PORT", "8000")), reload=False)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

