from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import __version__
from .domain import EditPlan
from .media import extract_storyboard, probe_video
from .tools import detect_wangzhe_events_tool, inspect_frames_tool, refine_event_window_tool
from .session_store import SessionStore


def _configure_console_encoding() -> None:
    """Keep Chinese model/tool output readable on Windows PowerShell."""
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure:
            reconfigure(encoding="utf-8", errors="replace")


def main() -> int:
    _configure_console_encoding()
    parser = argparse.ArgumentParser(prog="flashslice")
    parser.add_argument("--version", action="version", version=__version__)
    sub = parser.add_subparsers(dest="command", required=True)

    inspect = sub.add_parser("inspect", help="inspect a video")
    inspect.add_argument("video")

    storyboard = sub.add_parser("storyboard", help="extract evenly spaced frames")
    storyboard.add_argument("video")
    storyboard.add_argument("--count", type=int, default=12)
    storyboard.add_argument("--output-dir", default="work/storyboard")

    frames = sub.add_parser("inspect-frames", help="extract selected frames for visual model review")
    frames.add_argument("video")
    frames.add_argument("times", nargs="+", type=float)
    frames.add_argument("--output-dir", default="work/inspect_frames")

    refine = sub.add_parser("refine-event", help="extract dense frames around an event window")
    refine.add_argument("video")
    refine.add_argument("start", type=float)
    refine.add_argument("end", type=float)
    refine.add_argument("--interval", type=float, default=0.5)
    refine.add_argument("--output-dir", default="work/refine_events")

    events = sub.add_parser("events", help="run the Wangzhe event detector")
    events.add_argument("video")

    plan = sub.add_parser("plan", help="validate and print an edit plan")
    plan.add_argument("plan_path")

    render = sub.add_parser("render", help="render an edit plan with FFmpeg")
    render.add_argument("plan_path")
    render.add_argument("--output", default="outputs/flashslice.mp4")

    agent = sub.add_parser("agent", help="run the model-backed tool-calling agent")
    agent.add_argument("request")
    agent.add_argument("--max-steps", type=int, default=12)

    args = parser.parse_args()
    if args.command == "inspect":
        print(json.dumps(probe_video(args.video), ensure_ascii=False, indent=2))
    elif args.command == "storyboard":
        session_id = SessionStore().create().get("session_id")
        print(json.dumps({"session_id": session_id, "frames": extract_storyboard(args.video, f"work/{session_id}/frames/storyboard", args.count)}, ensure_ascii=False, indent=2))
    elif args.command == "inspect-frames":
        session_id = SessionStore().create().get("session_id")
        result = inspect_frames_tool({"video_path": args.video, "times": args.times, "output_dir": args.output_dir, "_session_id": session_id})
        result.pop("vision_images", None)
        print(json.dumps(result, ensure_ascii=False, indent=2))
    elif args.command == "refine-event":
        session_id = SessionStore().create().get("session_id")
        result = refine_event_window_tool({
            "video_path": args.video, "start": args.start, "end": args.end,
            "interval": args.interval, "output_dir": args.output_dir, "_session_id": session_id,
        })
        result.pop("vision_images", None)
        print(json.dumps(result, ensure_ascii=False, indent=2))
    elif args.command == "events":
        session_id = SessionStore().create().get("session_id")
        print(json.dumps(detect_wangzhe_events_tool({"video_path": args.video, "_session_id": session_id}), ensure_ascii=False, indent=2))
    elif args.command == "plan":
        loaded = EditPlan.load(args.plan_path)
        print(json.dumps(loaded.to_dict(), ensure_ascii=False, indent=2))
    elif args.command == "render":
        from .backends.ffmpeg_backend import FFmpegRenderer
        result = FFmpegRenderer().render(EditPlan.load(args.plan_path), Path(args.output))
        print(json.dumps(result.__dict__, ensure_ascii=False, indent=2))
        return 0 if result.ok else 1
    elif args.command == "agent":
        from .agent.model_client import OpenAICompatibleClient
        from .agent.runtime import ToolCallingAgent
        from .config import ModelSettings

        settings = ModelSettings.from_env()
        client = OpenAICompatibleClient(settings)
        session_id = SessionStore().create(args.request).get("session_id")
        state = ToolCallingAgent(client, max_steps=args.max_steps).run(args.request, session_id=session_id)
        final_messages = [m for m in state.messages if m.get("role") == "assistant" and m.get("content")]
        print(f"[session_id] {state.session_id}")
        print(final_messages[-1]["content"] if final_messages else "Agent 没有返回文本结果")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

