from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
import secrets


@dataclass(frozen=True)
class SessionContext:
    """Filesystem scope for one Agent run."""

    session_id: str
    work_root: Path
    output_root: Path

    @classmethod
    def create(cls, work_base: str | Path = "work", output_base: str | Path = "outputs") -> "SessionContext":
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        session_id = f"session_{stamp}_{secrets.token_hex(3)}"
        work_root = Path(work_base) / session_id
        output_root = Path(output_base) / session_id
        for path in (work_root / "frames", work_root / "plans", work_root / "logs", output_root):
            path.mkdir(parents=True, exist_ok=True)
        return cls(session_id=session_id, work_root=work_root, output_root=output_root)

    @classmethod
    def from_id(cls, session_id: str, work_base: str | Path = "work", output_base: str | Path = "outputs") -> "SessionContext":
        if not session_id or any(char in session_id for char in ("/", "\\", "..")):
            raise ValueError("invalid session_id")
        context = cls(session_id=session_id, work_root=Path(work_base) / session_id, output_root=Path(output_base) / session_id)
        for path in (context.work_root / "frames", context.work_root / "plans", context.work_root / "logs", context.output_root):
            path.mkdir(parents=True, exist_ok=True)
        return context

    def frame_dir(self, name: str) -> Path:
        path = self.work_root / "frames" / name
        path.mkdir(parents=True, exist_ok=True)
        return path

    def plan_path(self, name: str = "edit_plan.json") -> Path:
        return self.work_root / "plans" / name

    def output_path(self, name: str = "result.mp4") -> Path:
        return self.output_root / name

