from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any


@dataclass
class EventCandidate:
    event_id: str
    event_type: str
    start: float
    end: float
    confidence: float = 0.0
    importance: float = 0.0
    evidence: list[str] = field(default_factory=list)
    source: str = "unknown"

    def __post_init__(self) -> None:
        if self.end <= self.start:
            raise ValueError("event end must be greater than start")
        if not 0 <= self.confidence <= 1:
            raise ValueError("confidence must be between 0 and 1")
        if not 0 <= self.importance <= 1:
            raise ValueError("importance must be between 0 and 1")


@dataclass
class Segment:
    source_start: float
    source_end: float
    role: str = "main_event"
    event_ids: list[str] = field(default_factory=list)
    speed: float = 1.0

    def __post_init__(self) -> None:
        if self.source_end <= self.source_start:
            raise ValueError("segment source_end must be greater than source_start")
        if self.speed <= 0:
            raise ValueError("segment speed must be positive")


@dataclass
class Transition:
    type: str
    at: float | None = None
    duration: float = 0.2


@dataclass
class EditPlan:
    source_video: str
    title: str = "FlashSlice edit"
    aspect_ratio: str = "16:9"
    duration_limit: float | None = None
    segments: list[Segment] = field(default_factory=list)
    transitions: list[Transition] = field(default_factory=list)
    captions: dict[str, Any] = field(default_factory=lambda: {"enabled": False})
    audio: dict[str, Any] = field(default_factory=dict)
    metadata: dict[str, Any] = field(default_factory=dict)

    def validate(self) -> None:
        if not self.segments:
            raise ValueError("edit plan must contain at least one segment")
        if self.aspect_ratio not in {"16:9", "9:16", "1:1", "4:5"}:
            raise ValueError(f"unsupported aspect ratio: {self.aspect_ratio}")
        if self.duration_limit is not None and self.duration_limit <= 0:
            raise ValueError("duration_limit must be positive")

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    def save(self, path: str | Path) -> Path:
        self.validate()
        target = Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(self.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8")
        return target

    @classmethod
    def load(cls, path: str | Path) -> "EditPlan":
        raw = json.loads(Path(path).read_text(encoding="utf-8"))
        plan = cls(
            source_video=raw["source_video"],
            title=raw.get("title", "FlashSlice edit"),
            aspect_ratio=raw.get("aspect_ratio", "16:9"),
            duration_limit=raw.get("duration_limit"),
            segments=[Segment(**item) for item in raw.get("segments", [])],
            transitions=[Transition(**item) for item in raw.get("transitions", [])],
            captions=raw.get("captions", {"enabled": False}),
            audio=raw.get("audio", {}),
            metadata=raw.get("metadata", {}),
        )
        plan.validate()
        return plan


@dataclass
class RenderResult:
    ok: bool
    output_path: str | None = None
    duration: float | None = None
    backend: str = "unknown"
    error: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)

