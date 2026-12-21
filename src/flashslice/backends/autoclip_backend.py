from __future__ import annotations

from pathlib import Path

from ..domain import EditPlan, RenderResult


class AutoClipBackend:
    """Reserved integration boundary for AutoClip.

    This adapter intentionally has no AutoClip import. A future implementation can
    call its MCP server or CLI while preserving FlashSlice's own EditPlan contract.
    """

    name = "autoclip"

    def render(self, plan: EditPlan, output_path: Path) -> RenderResult:
        return RenderResult(
            ok=False,
            backend=self.name,
            error="AutoClip backend is not connected yet. Use the ffmpeg backend or implement this adapter.",
        )

