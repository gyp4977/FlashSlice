from __future__ import annotations

import json
from dataclasses import asdict
from pathlib import Path
from typing import Any, Callable

from .domain import EditPlan, EventCandidate, Segment
from .media import extract_storyboard, probe_video


ToolFunction = Callable[[dict[str, Any]], dict[str, Any]]


def probe_video_tool(arguments: dict[str, Any]) -> dict[str, Any]:
    return {"ok": True, "media": probe_video(arguments["video_path"])}


def storyboard_tool(arguments: dict[str, Any]) -> dict[str, Any]:
    output_dir = arguments.get("output_dir") or str(Path("work") / "storyboard")
    paths = extract_storyboard(arguments["video_path"], output_dir, int(arguments.get("count", 12)))
    return {"ok": True, "frames": paths}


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
    "probe_video": ("读取视频时长、编码、尺寸和音轨信息", probe_video_tool, {"video_path": "string"}),
    "extract_storyboard": ("按时间抽取关键帧，提供给视觉分析模型", storyboard_tool, {"video_path": "string", "count": "integer", "output_dir": "string"}),
    "detect_wangzhe_events": ("识别王者荣耀击杀、团战、推塔、死亡和胜利等事件", detect_wangzhe_events_tool, {"video_path": "string", "requirement": "string"}),
    "create_edit_plan": ("根据事件和用户要求创建 FlashSlice 编辑计划", create_edit_plan_tool, {"source_video": "string", "segments": "array", "aspect_ratio": "string"}),
    "render_video": ("执行结构化编辑计划并输出视频", render_tool, {"plan_path": "string", "output_path": "string"}),
}


def tool_schemas() -> list[dict[str, Any]]:
    return [
        {"name": name, "description": description, "inputSchema": {"type": "object", "properties": properties}}
        for name, (description, _, properties) in TOOLS.items()
    ]


def call_tool(name: str, arguments: dict[str, Any]) -> dict[str, Any]:
    if name not in TOOLS:
        raise KeyError(f"unknown tool: {name}")
    return TOOLS[name][1](arguments)

