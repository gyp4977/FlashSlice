from __future__ import annotations

from .session_store import SessionStore
from .tools import call_tool


def _call_with_session(name: str, arguments: dict) -> dict:
    session_id = SessionStore().create().get("session_id")
    return call_tool(name, {**arguments, "_session_id": session_id})


def main() -> int:
    try:
        from mcp.server.fastmcp import FastMCP
    except ImportError as error:
        raise SystemExit("MCP 可选依赖未安装，请运行 python -m pip install -e .[mcp]") from error

    server = FastMCP("flashslice")

    @server.tool(description="读取视频时长、编码、尺寸和音轨信息")
    def probe_video(video_path: str) -> dict:
        return call_tool("probe_video", {"video_path": video_path})

    @server.tool(description="按时间抽取关键帧，提供给视觉分析模型")
    def extract_storyboard(video_path: str, count: int = 12, output_dir: str = "work/storyboard") -> dict:
        return _call_with_session("extract_storyboard", {"video_path": video_path, "count": count, "output_dir": output_dir})

    @server.tool(description="把指定时间点的关键帧以视觉输入发送给模型")
    def inspect_frames(video_path: str, times: list[float], output_dir: str = "work/inspect_frames") -> dict:
        return _call_with_session("inspect_frames", {"video_path": video_path, "times": times, "output_dir": output_dir})

    @server.tool(description="对疑似事件区间进行密集抽帧和视觉复核")
    def refine_event_window(video_path: str, start: float, end: float, interval: float = 0.5, output_dir: str = "work/refine_events") -> dict:
        return _call_with_session("refine_event_window", {
            "video_path": video_path, "start": start, "end": end,
            "interval": interval, "output_dir": output_dir,
        })

    @server.tool(description="识别王者荣耀击杀、团战、推塔、死亡和胜利等事件")
    def detect_wangzhe_events(video_path: str, requirement: str = "") -> dict:
        return call_tool("detect_wangzhe_events", {"video_path": video_path, "requirement": requirement})

    @server.tool(description="根据事件和用户要求创建 FlashSlice 编辑计划")
    def create_edit_plan(source_video: str, segments: list[dict], aspect_ratio: str = "16:9", title: str = "FlashSlice edit") -> dict:
        return _call_with_session("create_edit_plan", {"source_video": source_video, "segments": segments, "aspect_ratio": aspect_ratio, "title": title})

    @server.tool(description="执行结构化编辑计划并输出视频")
    def render_video(plan_path: str, output_path: str = "outputs/flashslice.mp4") -> dict:
        return _call_with_session("render_video", {"plan_path": plan_path, "output_path": output_path})

    server.run()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

