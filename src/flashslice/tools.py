from __future__ import annotations

import json
from dataclasses import asdict
from pathlib import Path
from typing import Any, Callable

from .domain import EditPlan, EventCandidate, Segment
from .media import extract_frames_at_times, extract_storyboard, image_file_to_data_url, probe_video
from .session import SessionContext


ToolFunction = Callable[[dict[str, Any]], dict[str, Any]]


def probe_video_tool(arguments: dict[str, Any]) -> dict[str, Any]:
    return {"ok": True, "media": probe_video(arguments["video_path"])}


def storyboard_tool(arguments: dict[str, Any]) -> dict[str, Any]:
    session = _session(arguments)
    output_dir = _scoped_path(arguments.get("output_dir"), session, session.frame_dir("storyboard"))
    paths = extract_storyboard(arguments["video_path"], output_dir, int(arguments.get("count", 12)))
    return {"ok": True, "frames": paths}


def inspect_frames_tool(arguments: dict[str, Any]) -> dict[str, Any]:
    """Extract selected frames and attach them to the next model turn."""
    video_path = arguments["video_path"]
    times = [float(item) for item in arguments.get("times", [])]
    if not times:
        raise ValueError("inspect_frames 需要 times")
    session = _session(arguments)
    output_dir = _scoped_path(arguments.get("output_dir"), session, session.frame_dir("inspect_frames"))
    frames = extract_frames_at_times(video_path, times, output_dir)
    for frame in frames:
        frame["data_url"] = image_file_to_data_url(frame["path"])
    return {
        "ok": True,
        "video_path": str(Path(video_path).expanduser().resolve()),
        "frames": [{key: value for key, value in frame.items() if key != "data_url"} for frame in frames],
        "vision_images": [{"time": frame["time"], "data_url": frame["data_url"]} for frame in frames],
        "message": "这些图片将作为视觉输入发送给模型，请只根据画面证据判断。",
    }


def refine_event_window_tool(arguments: dict[str, Any]) -> dict[str, Any]:
    """Create a dense visual review window around a preliminary candidate."""
    video_path = arguments["video_path"]
    start = float(arguments["start"])
    end = float(arguments["end"])
    interval = max(0.2, float(arguments.get("interval", 0.5)))
    if end <= start:
        raise ValueError("end must be greater than start")
    times = []
    cursor = start
    while cursor <= end + 1e-6 and len(times) < 160:
        times.append(round(cursor, 3))
        cursor += interval
    session = _session(arguments)
    result = inspect_frames_tool({
        "video_path": video_path,
        "times": times,
        "output_dir": _scoped_path(arguments.get("output_dir"), session, session.frame_dir("refine_events")),
        "_session_id": session.session_id,
    })
    result["window"] = {"start": start, "end": end, "interval": interval}
    result["message"] = (
        "这是候选事件的密集帧序列。请输出 event_type、start、end、confidence、importance 和 evidence。"
        "不能仅凭声音判断事件类型。"
    )
    return result


def detect_wangzhe_events_tool(arguments: dict[str, Any]) -> dict[str, Any]:
    """Explicit placeholder until the game detector is implemented.

    Returning a structured status is preferable to returning fabricated events.
    """
    from .event_index import audio_reaction_candidates

    candidates = audio_reaction_candidates(arguments["video_path"])
    return {
        "ok": True,
        "status": "preliminary",
        "video_path": str(Path(arguments["video_path"]).expanduser().resolve()),
        "events": [asdict(item) for item in candidates],
        "message": "当前只使用音频反应作为候选锚点，事件类型仍需 OCR、ASR 和视觉复核。",
    }


def create_edit_plan_tool(arguments: dict[str, Any]) -> dict[str, Any]:
    session = _session(arguments)
    raw_segments = arguments.get("segments", [])
    normalized_segments = []
    for item in raw_segments:
        item = dict(item)
        if "role" not in item and item.get("type"):
            item["role"] = item.pop("type")
        else:
            item.pop("type", None)
        if "source_start" not in item:
            item["source_start"] = item.pop("start", item.pop("start_time", None))
        if "source_end" not in item:
            item["source_end"] = item.pop("end", item.pop("end_time", None))
        if item.get("source_start") is None or item.get("source_end") is None:
            raise ValueError("每个剪辑片段都必须包含 source_start/source_end 或 start/end")
        if isinstance(item.get("event_ids"), str):
            item["event_ids"] = [item["event_ids"]]
        normalized_segments.append({key: value for key, value in item.items() if key in {"source_start", "source_end", "role", "event_ids", "speed"}})
    plan = EditPlan(
        source_video=arguments["source_video"],
        title=arguments.get("title", "FlashSlice edit"),
        aspect_ratio=arguments.get("aspect_ratio", "16:9"),
        duration_limit=arguments.get("duration_limit"),
        segments=[Segment(**item) for item in normalized_segments],
        transitions=arguments.get("transitions", []),
        captions=arguments.get("captions", {"enabled": False}),
        audio=arguments.get("audio", {}),
        metadata=arguments.get("metadata", {}),
    )
    path = _scoped_path(arguments.get("plan_path"), session, session.plan_path())
    plan.save(path)
    return {"ok": True, "plan_path": str(path.resolve()), "plan": plan.to_dict()}


def render_tool(arguments: dict[str, Any]) -> dict[str, Any]:
    from .backends.ffmpeg_backend import FFmpegRenderer

    session = _session(arguments)
    plan = EditPlan.load(arguments["plan_path"])
    output = _scoped_path(arguments.get("output_path"), session, session.output_path())
    result = FFmpegRenderer().render(plan, output)
    return asdict(result)


def _session(arguments: dict[str, Any]) -> SessionContext:
    session_id = arguments.get("_session_id")
    if not session_id:
        raise ValueError("缺少 session_id。正式 Agent 运行必须由 API 或 CLI 先创建会话")
    return SessionContext.from_id(session_id)


def _scoped_path(value: str | None, session: SessionContext, default: Path) -> Path:
    """Keep relative generated paths inside the session scope."""
    if not value:
        return default
    candidate = Path(value)
    if candidate.is_absolute():
        return candidate
    if candidate.parts and candidate.parts[0].lower() == "outputs":
        return candidate
    return default.parent / candidate.name


TOOLS: dict[str, tuple[str, ToolFunction, dict[str, Any]]] = {
    "probe_video": ("读取视频时长、编码、尺寸和音轨信息", probe_video_tool, {
        "type": "object", "properties": {"video_path": {"type": "string"}}, "required": ["video_path"]
    }),
    "extract_storyboard": ("按时间抽取关键帧，提供给视觉分析模型", storyboard_tool, {
        "type": "object", "properties": {
            "video_path": {"type": "string"}, "count": {"type": "integer", "default": 12}, "output_dir": {"type": "string"}
        }, "required": ["video_path"]
    }),
    "inspect_frames": ("把指定时间点的关键帧以视觉输入发送给模型", inspect_frames_tool, {
        "type": "object", "properties": {
            "video_path": {"type": "string"}, "times": {"type": "array", "items": {"type": "number"}},
            "output_dir": {"type": "string"}
        }, "required": ["video_path", "times"]
    }),
    "refine_event_window": ("对疑似事件区间进行密集抽帧和视觉复核", refine_event_window_tool, {
        "type": "object", "properties": {
            "video_path": {"type": "string"}, "start": {"type": "number"}, "end": {"type": "number"},
            "interval": {"type": "number", "default": 0.5}, "output_dir": {"type": "string"}
        }, "required": ["video_path", "start", "end"]
    }),
    "detect_wangzhe_events": ("扫描整段王者荣耀视频并生成需要视觉复核的粗候选，不把音频峰值直接当作游戏事件", detect_wangzhe_events_tool, {
        "type": "object", "properties": {"video_path": {"type": "string"}, "requirement": {"type": "string"}}, "required": ["video_path"]
    }),
    "create_edit_plan": ("根据事件和用户要求创建 FlashSlice 编辑计划", create_edit_plan_tool, {
        "type": "object", "properties": {
            "source_video": {"type": "string"}, "title": {"type": "string"}, "segments": {"type": "array"},
            "aspect_ratio": {"type": "string", "enum": ["16:9", "9:16", "1:1", "4:5"]}, "duration_limit": {"type": "number"},
            "plan_path": {"type": "string"}
        }, "required": ["source_video", "segments"]
    }),
    "render_video": ("执行结构化编辑计划并输出视频", render_tool, {
        "type": "object", "properties": {"plan_path": {"type": "string"}, "output_path": {"type": "string"}}, "required": ["plan_path"]
    }),
}


def tool_schemas() -> list[dict[str, Any]]:
    return [
        {"name": name, "description": description, "inputSchema": properties}
        for name, (description, _, properties) in TOOLS.items()
    ]


def call_tool(name: str, arguments: dict[str, Any]) -> dict[str, Any]:
    if name not in TOOLS:
        raise KeyError(f"unknown tool: {name}")
    return TOOLS[name][1](arguments)

