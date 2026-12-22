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


TOOL_LABELS = {
    "probe_video": "读取视频信息",
    "extract_storyboard": "抽取关键帧",
    "inspect_frames": "检查视频画面",
    "detect_wangzhe_events": "检测王者荣耀事件候选",
    "refine_event_window": "密集复核事件区间",
    "create_edit_plan": "生成剪辑计划",
    "render_video": "渲染成片",
}


def summarize_tool_call(tool_name: str, result: Any, status: str) -> str:
    if status != "completed":
        return "工具调用未完成"
    if not isinstance(result, dict):
        return "工具已返回结果"
    if tool_name == "probe_video":
        duration = result.get("duration")
        resolution = result.get("resolution") or f"{result.get('width', '?')}×{result.get('height', '?')}"
        return f"读取到时长 {float(duration):.1f} 秒，分辨率 {resolution}，准备进入事件分析" if duration else "已读取视频基础信息"
    if tool_name == "detect_wangzhe_events":
        return f"发现 {len(result.get('events') or [])} 个音频反应候选，状态为 {result.get('status', 'unknown')}，等待视觉复核"
    if tool_name in {"extract_storyboard", "inspect_frames"}:
        frames = result.get("frames") or result.get("images") or []
        return f"处理了 {len(frames)} 张关键帧，已发送给视觉模型检查"
    if tool_name == "refine_event_window":
        events = result.get("events") or result.get("candidates") or []
        return f"复核区间得到 {len(events)} 个视觉事件候选"
    if tool_name == "create_edit_plan":
        plan = result.get("plan") if isinstance(result.get("plan"), dict) else result
        return f"生成计划“{plan.get('title', '未命名')}”，包含 {len(plan.get('segments') or [])} 个剪辑片段"
    if tool_name == "render_video":
        duration = result.get("duration")
        return f"渲染{'成功' if result.get('ok', True) else '失败'}，输出时长 {float(duration):.1f} 秒" if duration else "已完成视频渲染"
    return "工具已返回结果"


def decorate_tool_calls(calls: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [
        {**call, "label": TOOL_LABELS.get(call.get("tool_name"), call.get("tool_name", "工具调用")),
         "summary": summarize_tool_call(call.get("tool_name", ""), call.get("result"), call.get("status", ""))}
        for call in calls
    ]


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
        session["tool_calls"] = decorate_tool_calls(store.list_tool_calls(session_id))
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
        log_path = SessionContext.from_id(session_id).work_root / "logs" / "agent_events.jsonl"
        log_path.parent.mkdir(parents=True, exist_ok=True)

        def write_log(payload: dict[str, Any]) -> None:
            safe = dict(payload)
            if isinstance(safe.get("result"), dict):
                safe["result"] = {key: value for key, value in safe["result"].items() if key != "vision_images"}
            with log_path.open("a", encoding="utf-8") as output:
                output.write(json.dumps(safe, ensure_ascii=False, default=str) + "\n")

        write_log({"type": "agent_started", "message": message, "max_steps": max_steps})

        def on_event(event: dict[str, Any]) -> None:
            if event.get("type") == "tool_call":
                result = event.get("result")
                if isinstance(result, dict) and "vision_images" in result:
                    result = {key: value for key, value in result.items() if key != "vision_images"}
                store.record_tool_call(session_id, event["name"], event.get("arguments", {}), result, event.get("status", "completed"))
                write_log({**event, "result": result, "summary": summarize_tool_call(event["name"], result, event.get("status", "completed"))})

        try:
            settings = ModelSettings.from_env()
            state = ToolCallingAgent(OpenAICompatibleClient(settings), max_steps=max_steps, event_callback=on_event).run(
                message, session_id=session_id,
            )
            final_messages = [item for item in state.messages if item.get("role") == "assistant" and item.get("content")]
            final_text = final_messages[-1]["content"] if final_messages else ""
            if final_text:
                store.record_message(session_id, "assistant", final_text)
            write_log({"type": "agent_completed", "message": "Agent 已完成本次任务"})
            store.update(session_id, status="completed", final_text=final_text, error="")
        except Exception as error:  # noqa: BLE001
            write_log({"type": "agent_error", "error": str(error)})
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
        prior_messages = store.list_messages(session_id)
        prior_calls = store.list_tool_calls(session_id)
        follow_up_words = ("确认", "继续", "开始", "执行", "好的", "可以", "按这个", "生成")
        is_follow_up = any(word in body.message.strip() for word in follow_up_words) and bool(prior_messages)
        if is_follow_up:
            previous_user = next((item["content"] for item in reversed(prior_messages) if item.get("role") == "user"), "")
            completed = ", ".join(call.get("tool_name", "") for call in prior_calls) or "暂无"
            message = (
                "这是上一次视频剪辑任务的继续执行，不是一个全新的任务。\n"
                f"原始用户需求：{previous_user}\n"
                f"上一轮已经完成的工具：{completed}\n"
                f"用户最新回复：{body.message}\n"
                "请保留上一轮上下文，不要重复 probe_video 或 detect_wangzhe_events。"
                "请从未完成阶段继续，完成视觉证据判断、create_edit_plan，并在原始需求要求成片时调用 render_video。"
            )
        if media_path:
            if is_follow_up:
                message = f"当前会话上传的视频路径是：{media_path}\n{message}"
            else:
                message = f"当前会话上传的视频路径是：{media_path}\n用户需求：{body.message}"
        store.record_message(session_id, "user", body.message)
        store.update(session_id, status="queued", user_request=message, error="")
        executor.submit(run_agent, session_id, message, body.max_steps)
        return {"session_id": session_id, "status": "queued"}

    @app.get("/api/sessions/{session_id}/events")
    def session_events(session_id: str) -> dict[str, Any]:
        if not store.get(session_id):
            raise HTTPException(status_code=404, detail="session not found")
        return {"session_id": session_id, "events": decorate_tool_calls(store.list_tool_calls(session_id))}

    @app.get("/api/sessions/{session_id}/logs")
    def session_logs(session_id: str) -> dict[str, Any]:
        if not store.get(session_id):
            raise HTTPException(status_code=404, detail="session not found")
        log_path = SessionContext.from_id(session_id).work_root / "logs" / "agent_events.jsonl"
        entries = []
        if log_path.is_file():
            for line in log_path.read_text(encoding="utf-8").splitlines():
                try:
                    entries.append(json.loads(line))
                except json.JSONDecodeError:
                    continue
        return {"session_id": session_id, "logs": entries}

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
                calls = decorate_tool_calls(store.list_tool_calls(session_id))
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

