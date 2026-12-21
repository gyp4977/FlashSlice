from __future__ import annotations

from pathlib import Path
from typing import Protocol

from .domain import EditPlan, EventCandidate, RenderResult


class Analyzer(Protocol):
    def analyze(self, video_path: Path, requirement: str = "") -> list[EventCandidate]: ...


class Renderer(Protocol):
    def render(self, plan: EditPlan, output_path: Path) -> RenderResult: ...

