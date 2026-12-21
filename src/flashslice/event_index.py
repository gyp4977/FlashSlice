from __future__ import annotations

import re
import shutil
import subprocess
from pathlib import Path

from .domain import EventCandidate


_PTS_RE = re.compile(r"pts_time:([-+]?\d+(?:\.\d+)?)")
_RMS_RE = re.compile(r"RMS_level=([-+]?\d+(?:\.\d+)?)")


def audio_reaction_candidates(video_path: str | Path, *, max_events: int = 40) -> list[EventCandidate]:
    """Find loudness changes as review anchors.

    Loudness is only evidence for a later visual review. It is deliberately
    returned as ``unknown`` instead of being labeled as a kill or team fight.
    """
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise RuntimeError("ffmpeg 未找到")
    command = [
        ffmpeg, "-hide_banner", "-vn", "-i", str(Path(video_path)),
        "-af", "aformat=sample_rates=2000:channel_layouts=mono,asetnsamples=n=2000:p=0,"
        "astats=metadata=1:reset=1,ametadata=print:key=lavfi.astats.Overall.RMS_level:file=-",
        "-f", "null", "-",
    ]
    completed = subprocess.run(
        command,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    if completed.returncode:
        raise RuntimeError(completed.stderr.strip() or "audio analysis failed")
    rows: list[tuple[float, float]] = []
    timestamp: float | None = None
    for line in completed.stdout.splitlines():
        pts = _PTS_RE.search(line)
        rms = _RMS_RE.search(line)
        if pts:
            timestamp = float(pts.group(1))
        elif rms and timestamp is not None:
            rows.append((timestamp, float(rms.group(1))))
    if len(rows) < 5:
        return []
    baseline = sorted(level for _, level in rows)[len(rows) // 2]
    raw = [(at, level) for at, level in rows if level > -45 and level > baseline + 8]
    raw.sort(key=lambda item: item[1], reverse=True)
    selected: list[tuple[float, float]] = []
    for at, level in raw:
        if all(abs(at - previous) >= 10 for previous, _ in selected):
            selected.append((at, level))
            if len(selected) >= max_events:
                break
    selected.sort()
    candidates: list[EventCandidate] = []
    for index, (at, level) in enumerate(selected, 1):
        candidates.append(EventCandidate(
            event_id=f"audio-{index:03d}",
            event_type="unknown",
            start=max(0.0, at - 4.0),
            end=at + 6.0,
            confidence=0.2,
            importance=min(1.0, max(0.0, (level - baseline) / 30.0)),
            evidence=[f"audio RMS spike at {at:.2f}s", "requires visual and transcript review"],
            source="audio_reaction",
        ))
    return candidates

