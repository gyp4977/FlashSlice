from __future__ import annotations

import json
import base64
import shutil
import subprocess
from pathlib import Path
from typing import Any


class MediaError(RuntimeError):
    pass


def _binary(name: str) -> str:
    value = shutil.which(name)
    if not value:
        raise MediaError(f"{name} 未找到，请先安装 FFmpeg 并加入 PATH")
    return value


def probe_video(video_path: str | Path) -> dict[str, Any]:
    path = Path(video_path).expanduser().resolve()
    if not path.is_file():
        raise FileNotFoundError(path)
    command = [_binary("ffprobe"), "-v", "error", "-show_streams", "-show_format", "-of", "json", str(path)]
    completed = subprocess.run(
        command,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    if completed.returncode:
        raise MediaError(completed.stderr.strip() or "ffprobe failed")
    raw = json.loads(completed.stdout or "")
    streams = raw.get("streams", [])
    video = next((s for s in streams if s.get("codec_type") == "video"), {})
    audio = next((s for s in streams if s.get("codec_type") == "audio"), {})
    return {
        "path": str(path),
        "duration": float(raw.get("format", {}).get("duration") or 0),
        "size_bytes": path.stat().st_size,
        "format": raw.get("format", {}).get("format_name"),
        "video": {
            "codec": video.get("codec_name"),
            "width": video.get("width"),
            "height": video.get("height"),
            "fps": video.get("r_frame_rate"),
        },
        "audio": {"codec": audio.get("codec_name"), "channels": audio.get("channels")},
    }


def extract_storyboard(video_path: str | Path, output_dir: str | Path, count: int = 12) -> list[str]:
    if count < 1:
        raise ValueError("count must be positive")
    info = probe_video(video_path)
    duration = float(info["duration"])
    if duration <= 0:
        raise MediaError("video duration is unavailable")
    target = Path(output_dir)
    target.mkdir(parents=True, exist_ok=True)
    paths: list[str] = []
    for index in range(count):
        at = min(max(0.0, duration - 0.05), duration * index / max(1, count - 1))
        output = target / f"frame_{index:03d}_{at:.2f}s.jpg"
        command = [_binary("ffmpeg"), "-y", "-ss", f"{at:.3f}", "-i", str(video_path), "-frames:v", "1", "-q:v", "3", str(output)]
        completed = subprocess.run(
            command,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
        if completed.returncode:
            raise MediaError(completed.stderr.strip() or f"failed to extract frame at {at}")
        paths.append(str(output.resolve()))
    return paths


def extract_frames_at_times(
    video_path: str | Path,
    times: list[float],
    output_dir: str | Path,
    *,
    width: int = 768,
) -> list[dict[str, Any]]:
    """Extract frames at exact timestamps for visual model review."""
    if not times:
        raise ValueError("times must not be empty")
    if len(times) > 160:
        raise ValueError("at most 160 frames can be requested in one review")
    info = probe_video(video_path)
    duration = float(info["duration"])
    target = Path(output_dir)
    target.mkdir(parents=True, exist_ok=True)
    frames: list[dict[str, Any]] = []
    for index, raw_time in enumerate(times):
        at = min(max(0.0, float(raw_time)), max(0.0, duration - 0.05))
        output = target / f"frame_{index:03d}_{at:.3f}s.jpg"
        command = [
            _binary("ffmpeg"), "-y", "-ss", f"{at:.3f}", "-i", str(video_path),
            "-frames:v", "1", "-vf", f"scale={width}:-2", "-q:v", "5", str(output),
        ]
        completed = subprocess.run(
            command, capture_output=True, text=True, encoding="utf-8", errors="replace", check=False,
        )
        if completed.returncode:
            raise MediaError(completed.stderr.strip() or f"failed to extract frame at {at}")
        frames.append({"index": index, "time": round(at, 3), "path": str(output.resolve())})
    return frames


def image_file_to_data_url(path: str | Path) -> str:
    file_path = Path(path)
    encoded = base64.b64encode(file_path.read_bytes()).decode("ascii")
    return f"data:image/jpeg;base64,{encoded}"

