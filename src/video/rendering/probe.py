"""Output validation and ffprobe inspection for Phase 7 Video Rendering.

Verifies generated MP4 files against RenderOutputSpec:
- File existence and non-zero size
- MP4 container header verification
- ffprobe stream inspection (dimensions, duration, codecs) when available
"""
import json
from pathlib import Path
import shutil
import subprocess
from pydantic import BaseModel, ConfigDict, Field

from video.rendering.models import RenderOutputSpec


class OutputProbeResult(BaseModel):
    """Detailed inspection report for a rendered video file."""
    model_config = ConfigDict(frozen=True)

    valid: bool
    width: int | None = None
    height: int | None = None
    duration_ms: int | None = None
    video_codec: str | None = None
    audio_codec: str | None = None
    error_message: str | None = None


class OutputValidator:
    """Validates rendered video files using filesystem checks and ffprobe."""

    def __init__(self, ffprobe_path: str = "ffprobe"):
        self.ffprobe_path = ffprobe_path

    def probe(
        self,
        output_path: Path,
        expected_spec: RenderOutputSpec | None = None,
        expected_duration_ms: int | None = None,
        duration_tolerance_ms: int = 500,
    ) -> OutputProbeResult:
        """Inspect a rendered video file and compare with expected specifications."""
        if not output_path.is_file():
            return OutputProbeResult(valid=False, error_message=f"Output file does not exist: {output_path}")

        file_size = output_path.stat().st_size
        if file_size < 1024:
            return OutputProbeResult(valid=False, error_message=f"Output file is suspiciously small ({file_size} bytes).")

        # Check MP4 signature (ftyp box at offset 4)
        try:
            with open(output_path, "rb") as f:
                header = f.read(12)
                if len(header) < 12 or header[4:8] != b"ftyp":
                    return OutputProbeResult(
                        valid=False,
                        error_message="Output file does not contain a valid MP4 ftyp box signature.",
                    )
        except Exception as e:
            return OutputProbeResult(valid=False, error_message=f"Failed to read output file header: {e}")

        # If ffprobe is available, run deep stream inspection
        ffprobe_bin = shutil.which(self.ffprobe_path)
        if not ffprobe_bin:
            # Fallback when ffprobe is not installed on host
            return OutputProbeResult(valid=True)

        cmd = [
            ffprobe_bin,
            "-v", "quiet",
            "-print_format", "json",
            "-show_format",
            "-show_streams",
            str(output_path),
        ]

        try:
            proc = subprocess.run(cmd, capture_output=True, text=True, timeout=15)
            if proc.returncode != 0:
                return OutputProbeResult(
                    valid=False,
                    error_message=f"ffprobe failed with exit code {proc.returncode}: {proc.stderr}",
                )

            data = json.loads(proc.stdout)
            streams = data.get("streams", [])
            format_info = data.get("format", {})

            video_stream = next((s for s in streams if s.get("codec_type") == "video"), None)
            audio_stream = next((s for s in streams if s.get("codec_type") == "audio"), None)

            if not video_stream:
                return OutputProbeResult(valid=False, error_message="No video stream detected in output file.")

            w = int(video_stream.get("width", 0))
            h = int(video_stream.get("height", 0))
            v_codec = video_stream.get("codec_name")
            a_codec = audio_stream.get("codec_name") if audio_stream else None

            # Calculate duration in ms
            dur_s_str = format_info.get("duration") or video_stream.get("duration")
            dur_ms = int(round(float(dur_s_str) * 1000)) if dur_s_str else None

            # Compare against expected spec
            if expected_spec:
                if w != expected_spec.width or h != expected_spec.height:
                    return OutputProbeResult(
                        valid=False,
                        width=w,
                        height=h,
                        duration_ms=dur_ms,
                        video_codec=v_codec,
                        audio_codec=a_codec,
                        error_message=f"Dimension mismatch: expected {expected_spec.width}x{expected_spec.height}, got {w}x{h}",
                    )

            if expected_duration_ms is not None and dur_ms is not None:
                diff = abs(dur_ms - expected_duration_ms)
                if diff > duration_tolerance_ms:
                    return OutputProbeResult(
                        valid=False,
                        width=w,
                        height=h,
                        duration_ms=dur_ms,
                        video_codec=v_codec,
                        audio_codec=a_codec,
                        error_message=f"Duration mismatch: expected {expected_duration_ms}ms, got {dur_ms}ms (delta {diff}ms > {duration_tolerance_ms}ms)",
                    )

            return OutputProbeResult(
                valid=True,
                width=w,
                height=h,
                duration_ms=dur_ms,
                video_codec=v_codec,
                audio_codec=a_codec,
            )

        except Exception as e:
            return OutputProbeResult(valid=False, error_message=f"ffprobe execution error: {e}")
