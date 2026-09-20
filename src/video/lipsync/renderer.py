"""Video rendering and stream duration verification using FFmpeg."""

import json
import math
import os
from pathlib import Path
import shutil
import subprocess
from typing import Dict, Optional, Tuple

from video.lipsync.models import LipSyncRenderFailedError


# Maximum permitted difference between rendered audio stream duration and authoritative AudioAsset duration
MAX_RENDERED_DURATION_TOLERANCE_SECONDS = 0.100  # 100 ms


def probe_stream_durations(mp4_path: Path) -> Tuple[Optional[float], Optional[float], Optional[float]]:
    """Probes (audio_stream_duration, video_stream_duration, container_duration) from MP4 using ffprobe.
    
    Returns:
        Tuple of (audio_duration, video_duration, container_duration) in seconds.
    """
    ffprobe = shutil.which("ffprobe")
    if not ffprobe:
        return None, None, None

    cmd = [
        ffprobe,
        "-v", "error",
        "-show_entries", "stream=codec_type,duration:format=duration",
        "-of", "json",
        str(mp4_path.resolve()),
    ]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=10.0, check=False)
        if proc.returncode != 0:
            return None, None, None
        data = json.loads(proc.stdout)
        
        audio_dur: Optional[float] = None
        video_dur: Optional[float] = None
        for stream in data.get("streams", []):
            ctype = stream.get("codec_type")
            d_val = stream.get("duration")
            if d_val is not None:
                try:
                    d_float = float(d_val)
                    if ctype == "audio" and audio_dur is None:
                        audio_dur = d_float
                    elif ctype == "video" and video_dur is None:
                        video_dur = d_float
                except (ValueError, TypeError):
                    pass

        fmt_dur = None
        fmt_val = data.get("format", {}).get("duration")
        if fmt_val is not None:
            try:
                fmt_dur = float(fmt_val)
            except (ValueError, TypeError):
                pass

        return audio_dur, video_dur, fmt_dur
    except Exception:
        return None, None, None


class FFmpegLipSyncRenderer:
    """Renders composited frame sequences and dialogue audio into synchronized H.264/AAC MP4."""

    def __init__(
        self,
        ffmpeg_path: Optional[str] = None,
        duration_tolerance_s: float = MAX_RENDERED_DURATION_TOLERANCE_SECONDS,
    ):
        self._ffmpeg = ffmpeg_path or shutil.which("ffmpeg") or "ffmpeg"
        self._duration_tolerance_s = duration_tolerance_s

    def render(
        self,
        frames_dir: Path,
        audio_path: Path,
        authoritative_audio_duration: float,
        output_mp4_path: Path,
        fps: int = 24,
    ) -> Path:
        """Renders frames and audio into an MP4 file and asserts duration invariants.
        
        Args:
            frames_dir: Directory containing frame_00000.png, frame_00001.png, etc.
            audio_path: Path to source dialogue audio file (WAV).
            authoritative_audio_duration: Duration from Phase 5 AudioAsset.
            output_mp4_path: Destination path for rendered MP4.
            fps: Frame rate (default 24).
            
        Returns:
            Path to rendered MP4.
            
        Raises:
            LipSyncRenderFailedError: If FFmpeg fails or output violates duration tolerances.
        """
        frames_path = Path(frames_dir)
        audio_p = Path(audio_path)
        out_p = Path(output_mp4_path)

        if not frames_path.is_dir():
            raise LipSyncRenderFailedError(f"Frames directory not found: {frames_path}")
        if not audio_p.is_file():
            raise LipSyncRenderFailedError(f"Audio file not found: {audio_p}")

        out_p.parent.mkdir(parents=True, exist_ok=True)

        # Input frame pattern
        frame_pattern = str(frames_path / "frame_%05d.png")

        cmd = [
            self._ffmpeg,
            "-y",
            "-framerate", str(fps),
            "-i", frame_pattern,
            "-i", str(audio_p.resolve()),
            "-c:v", "libx264",
            "-pix_fmt", "yuv420p",
            "-c:a", "aac",
            "-shortest",
            str(out_p.resolve()),
        ]

        try:
            proc = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=120.0,
                check=False,
            )
        except subprocess.TimeoutExpired:
            raise LipSyncRenderFailedError(f"FFmpeg rendering timed out after 120s on {out_p}")
        except Exception as e:
            raise LipSyncRenderFailedError(f"Failed to invoke FFmpeg: {e}") from e

        if proc.returncode != 0:
            err = proc.stderr.strip() or proc.stdout.strip()
            raise LipSyncRenderFailedError(f"FFmpeg rendering failed with exit code {proc.returncode}: {err}")

        if not out_p.is_file() or out_p.stat().st_size == 0:
            raise LipSyncRenderFailedError(f"Rendered MP4 file missing or empty: {out_p}")

        # Post-rendering verification: Probe stream durations
        audio_dur, video_dur, container_dur = probe_stream_durations(out_p)

        # 1. Assert audio duration tolerance if ffprobe was able to measure it
        measured_audio = audio_dur if audio_dur is not None else container_dur
        if measured_audio is not None:
            drift = abs(measured_audio - authoritative_audio_duration)
            if drift > self._duration_tolerance_s:
                raise LipSyncRenderFailedError(
                    f"Rendered audio duration ({measured_audio:.3f}s) deviates by {drift:.3f}s from "
                    f"authoritative AudioAsset duration ({authoritative_audio_duration:.3f}s), "
                    f"exceeding tolerance of {self._duration_tolerance_s:.3f}s."
                )

        # 2. Assert video stream coverage
        if video_dur is not None:
            # Video duration must cover authoritative duration within one frame margin
            frame_margin = 1.0 / fps
            if video_dur < (authoritative_audio_duration - frame_margin):
                raise LipSyncRenderFailedError(
                    f"Rendered video stream ({video_dur:.3f}s) ended before authoritative "
                    f"audio duration ({authoritative_audio_duration:.3f}s)."
                )

        return out_p
