from __future__ import annotations

import json
from dataclasses import asdict
from pathlib import Path
from typing import Any, Callable

from .domain import EditPlan, EventCandidate, Segment
from .media import extract_frames_at_times, extract_storyboard, image_file_to_data_url, probe_video


ToolFunction = Callable[[dict[str, Any]], dict[str, Any]]


def probe_video_tool(arguments: dict[str, Any]) -> dict[str, Any]:
    return {"ok": True, "media": probe_video(arguments["video_path"])}


def storyboard_tool(arguments: dict[str, Any]) -> dict[str, Any]:
    output_dir = arguments.get("output_dir") or str(Path("work") / "storyboard")
    paths = extract_storyboard(arguments["video_path"], output_dir, int(arguments.get("count", 12)))
    return {"ok": True, "frames": paths}


def inspect_frames_tool(arguments: dict[str, Any]) -> dict[str, Any]:
    """Extract selected frames and attach them to the next model turn."""
    video_path = arguments["video_path"]
    times = [float(item) for item in arguments.get("times", [])]
    if not times:
        raise ValueError("inspect_frames 需要 times")
    output_dir = arguments.get("output_dir") or str(Path("work") / "inspect_frames")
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
    result = inspect_frames_tool({
        "video_path": video_path,
        "times": times,
        "output_dir": arguments.get("output_dir") or str(Path("work") / "refine_events"),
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
    raw_segments = arguments.get("segments", [])
    plan = EditPlan(
        source_video=arguments["source_video"],
        title=arguments.get("title", "FlashSlice edit"),
        aspect_ratio=arguments.get("aspect_ratio", "16:9"),
        duration_limit=arguments.get("duration_limit"),
        segments=[Segment(**item) for item in raw_segments],
        transitions=arguments.get("transitions", []),
        captions=arguments.get("captions", {"enabled": False}),
        audio=arguments.get("audio", {}),
        metadata=arguments.get("metadata", {}),
    )
    path = Path(arguments.get("plan_path", "work/edit_plan.json"))
    plan.save(path)
    return {"ok": True, "plan_path": str(path.resolve()), "plan": plan.to_dict()}


def render_tool(arguments: dict[str, Any]) -> dict[str, Any]:
    from .backends.ffmpeg_backend import FFmpegRenderer

    plan = EditPlan.load(arguments["plan_path"])
    output = Path(arguments.get("output_path", "outputs/flashslice.mp4"))
    result = FFmpegRenderer().render(plan, output)
    return asdict(result)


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

