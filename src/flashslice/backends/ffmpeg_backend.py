from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

from ..domain import EditPlan, RenderResult
from ..media import MediaError, probe_video


class FFmpegRenderer:
    """Small deterministic renderer for the first vertical slice of the project.

    It currently supports trimming and concatenating segments. More effects will be
    added behind the same Renderer interface so the Agent never depends on FFmpeg
    command details.
    """

    name = "ffmpeg"

    def render(self, plan: EditPlan, output_path: Path) -> RenderResult:
        try:
            plan.validate()
            source = Path(plan.source_video).expanduser().resolve()
            if not source.is_file():
                raise FileNotFoundError(source)
            output_path = output_path.expanduser().resolve()
            output_path.parent.mkdir(parents=True, exist_ok=True)
            if len(plan.segments) == 1 and plan.aspect_ratio == "16:9" and plan.segments[0].speed == 1.0:
                self._render_single(source, plan, output_path)
            else:
                self._render_concat(source, plan, output_path)
            duration = probe_video(output_path)["duration"]
            return RenderResult(ok=True, output_path=str(output_path), duration=duration, backend=self.name)
        except (OSError, ValueError, MediaError, subprocess.SubprocessError) as error:
            return RenderResult(ok=False, backend=self.name, error=str(error))

    @staticmethod
    def _render_single(source: Path, plan: EditPlan, output: Path) -> None:
        segment = plan.segments[0]
        command = [
            shutil.which("ffmpeg") or "ffmpeg", "-y", "-ss", str(segment.source_start),
            "-to", str(segment.source_end), "-i", str(source), "-map", "0:v:0?", "-map", "0:a:0?",
            "-c", "copy", str(output),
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
            raise MediaError(completed.stderr.strip() or "ffmpeg trim failed")

    @staticmethod
    def _render_concat(source: Path, plan: EditPlan, output: Path) -> None:
        work_dir = output.parent / f".{output.stem}_parts"
        work_dir.mkdir(parents=True, exist_ok=True)
        parts: list[Path] = []
        try:
            for index, segment in enumerate(plan.segments):
                part = work_dir / f"part_{index:03d}.mp4"
                command = [
                    shutil.which("ffmpeg") or "ffmpeg", "-y", "-ss", str(segment.source_start),
                    "-to", str(segment.source_end), "-i", str(source), "-map", "0:v:0?", "-map", "0:a:0?",
                    "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-c:a", "aac", "-ar", "48000", str(part),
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
                    raise MediaError(completed.stderr.strip() or f"failed to render segment {index}")
                parts.append(part)
            concat_file = work_dir / "concat.txt"
            concat_file.write_text("\n".join(f"file '{p.as_posix().replace("'", "'\\''")}'" for p in parts), encoding="utf-8")
            command = [shutil.which("ffmpeg") or "ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(concat_file), "-c", "copy", str(output)]
            completed = subprocess.run(
                command,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                check=False,
            )
            if completed.returncode:
                raise MediaError(completed.stderr.strip() or "ffmpeg concat failed")
        finally:
            shutil.rmtree(work_dir, ignore_errors=True)

