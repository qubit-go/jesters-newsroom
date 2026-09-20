"""FFmpeg subprocess execution engine for Phase 7 Video Rendering.

Isolates OS process management behind an explicit, testable boundary:
- Uses subprocess.run with argv list (shell=False)
- Captures stdout/stderr, returncode, wall clock execution time
- Enforces timeout limits and reports failures cleanly
- Verifies output file existence
"""
from pathlib import Path
import subprocess
import time
from pydantic import BaseModel, ConfigDict, Field

from video.rendering.models import CompiledFFmpegCommand


class RenderExecutionResult(BaseModel):
    """Telemetry and outcome of executing a CompiledFFmpegCommand."""
    model_config = ConfigDict(frozen=True)

    success: bool
    exit_code: int
    stdout: str = ""
    stderr: str = ""
    wall_clock_seconds: float = 0.0
    output_path: Path
    error_message: str | None = None


class FFmpegExecutor:
    """Subprocess runner for compiled FFmpeg commands."""

    def __init__(self, ffmpeg_path: str = "ffmpeg"):
        self.ffmpeg_path = ffmpeg_path

    def execute(
        self,
        command: CompiledFFmpegCommand,
        timeout_seconds: float = 180.0,
    ) -> RenderExecutionResult:
        """Execute the compiled FFmpeg argument vector as a subprocess."""
        start_time = time.monotonic()
        argv = list(command.argv)

        # Allow overriding ffmpeg binary path
        if self.ffmpeg_path != "ffmpeg" and argv and argv[0] == "ffmpeg":
            argv[0] = self.ffmpeg_path

        try:
            proc = subprocess.run(
                argv,
                shell=False,
                check=False,
                capture_output=True,
                text=True,
                timeout=timeout_seconds,
            )
            elapsed = time.monotonic() - start_time

            output_exists = command.output_path.is_file() and command.output_path.stat().st_size > 0

            if proc.returncode != 0:
                err_msg = f"FFmpeg failed with exit code {proc.returncode}: {proc.stderr[-500:] if proc.stderr else 'No stderr'}"
                return RenderExecutionResult(
                    success=False,
                    exit_code=proc.returncode,
                    stdout=proc.stdout,
                    stderr=proc.stderr,
                    wall_clock_seconds=elapsed,
                    output_path=command.output_path,
                    error_message=err_msg,
                )

            if not output_exists:
                return RenderExecutionResult(
                    success=False,
                    exit_code=proc.returncode,
                    stdout=proc.stdout,
                    stderr=proc.stderr,
                    wall_clock_seconds=elapsed,
                    output_path=command.output_path,
                    error_message="FFmpeg exited with code 0 but output file was not created or is empty.",
                )

            return RenderExecutionResult(
                success=True,
                exit_code=proc.returncode,
                stdout=proc.stdout,
                stderr=proc.stderr,
                wall_clock_seconds=elapsed,
                output_path=command.output_path,
            )

        except subprocess.TimeoutExpired as e:
            elapsed = time.monotonic() - start_time
            return RenderExecutionResult(
                success=False,
                exit_code=-1,
                stdout=e.stdout if isinstance(e.stdout, str) else "",
                stderr=e.stderr if isinstance(e.stderr, str) else "",
                wall_clock_seconds=elapsed,
                output_path=command.output_path,
                error_message=f"FFmpeg process timed out after {timeout_seconds}s.",
            )
        except FileNotFoundError:
            elapsed = time.monotonic() - start_time
            return RenderExecutionResult(
                success=False,
                exit_code=-1,
                wall_clock_seconds=elapsed,
                output_path=command.output_path,
                error_message=f"FFmpeg binary not found at '{argv[0]}'.",
            )
        except Exception as e:
            elapsed = time.monotonic() - start_time
            return RenderExecutionResult(
                success=False,
                exit_code=-1,
                wall_clock_seconds=elapsed,
                output_path=command.output_path,
                error_message=f"Subprocess execution error: {e}",
            )
