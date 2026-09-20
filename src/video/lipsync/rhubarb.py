"""Rhubarb Lip Sync provider adapter."""

import json
import os
from pathlib import Path
import re
import shutil
import subprocess
from typing import List, Optional

from video.lipsync.models import (
    MouthCue,
    parse_mouth_shape,
    LipSyncProviderUnavailableError,
    LipSyncGenerationFailedError,
    LipSyncOutputInvalidError,
)


def find_rhubarb_binary(explicit_path: Optional[Path] = None) -> Optional[Path]:
    """Finds Rhubarb executable path from explicit argument, env var, or system PATH."""
    if explicit_path:
        p = Path(explicit_path)
        if p.is_file() and os.access(p, os.X_OK):
            return p

    env_path = os.environ.get("RHUBARB_PATH")
    if env_path:
        p = Path(env_path)
        if p.is_file() and os.access(p, os.X_OK):
            return p

    which_path = shutil.which("rhubarb")
    if which_path:
        p = Path(which_path)
        if p.is_file() and os.access(p, os.X_OK):
            return p

    return None


def is_rhubarb_available() -> bool:
    """Checks whether Rhubarb executable is available on the system."""
    return find_rhubarb_binary() is not None


class RhubarbLipSyncProvider:
    """Adapter executing the Rhubarb Lip Sync command-line tool.
    
    Adheres to the LipSyncProvider protocol (audio-only, returning list[MouthCue]).
    Rhubarb's external metadata.duration is parsed strictly for sanity checking and then
    deliberately discarded, preserving Phase 5 AudioAsset as the single source of truth.
    """

    def __init__(
        self,
        binary_path: Optional[Path] = None,
        config_version: str = "json-default-v1",
        timeout_seconds: float = 60.0,
    ):
        resolved = find_rhubarb_binary(binary_path)
        if not resolved:
            raise LipSyncProviderUnavailableError(
                "Rhubarb binary not found. Set RHUBARB_PATH environment variable or install Rhubarb."
            )
        self._binary_path = resolved
        self._config_version = config_version
        self._timeout_seconds = timeout_seconds
        self._version = self._detect_version()

    @property
    def provider_name(self) -> str:
        return "rhubarb"

    @property
    def provider_version(self) -> Optional[str]:
        return self._version

    @property
    def provider_config_version(self) -> Optional[str]:
        return self._config_version

    def _detect_version(self) -> Optional[str]:
        """Queries rhubarb --version to extract version string."""
        try:
            res = subprocess.run(
                [str(self._binary_path), "--version"],
                capture_output=True,
                text=True,
                timeout=5.0,
                check=False,
            )
            out = res.stdout.strip() or res.stderr.strip()
            # Common output: "Rhubarb Lip Sync version 1.13.0"
            match = re.search(r"(\d+\.\d+(\.\d+)?)", out)
            return match.group(1) if match else out or None
        except Exception:
            return None

    def generate(self, audio_path: Path) -> List[MouthCue]:
        """Runs Rhubarb on audio file and extracts timed mouth cues."""
        path = Path(audio_path)
        if not path.is_file():
            raise FileNotFoundError(f"Audio file not found: {path}")

        cmd = [
            str(self._binary_path),
            "-f", "json",
            str(path.resolve()),
        ]

        try:
            proc = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=self._timeout_seconds,
                check=False,
            )
        except subprocess.TimeoutExpired:
            raise LipSyncGenerationFailedError(
                f"Rhubarb timed out after {self._timeout_seconds}s on {path}"
            )
        except Exception as e:
            raise LipSyncGenerationFailedError(
                f"Failed to execute Rhubarb subprocess: {e}"
            ) from e

        if proc.returncode != 0:
            err = proc.stderr.strip() or proc.stdout.strip()
            raise LipSyncGenerationFailedError(
                f"Rhubarb returned exit code {proc.returncode}: {err}"
            )

        return self._parse_rhubarb_json(proc.stdout)

    def _parse_rhubarb_json(self, raw_json: str) -> List[MouthCue]:
        """Parses Rhubarb JSON output into domain MouthCue list."""
        try:
            data = json.loads(raw_json)
        except Exception as e:
            raise LipSyncOutputInvalidError(f"Rhubarb output is not valid JSON: {e}") from e

        # Sanity-check metadata if present
        meta = data.get("metadata", {})
        if "duration" in meta:
            try:
                diag_dur = float(meta["duration"])
                if diag_dur < 0:
                    raise LipSyncOutputInvalidError(
                        f"Rhubarb reported invalid negative duration: {diag_dur}"
                    )
            except (ValueError, TypeError):
                pass
        # Note: meta["duration"] is intentionally discarded here.
        # Downstream timing authority remains strictly with Phase 5 AudioAsset.

        raw_cues = data.get("mouthCues")
        if raw_cues is None or not isinstance(raw_cues, list):
            raise LipSyncOutputInvalidError(
                "Rhubarb JSON missing 'mouthCues' array."
            )

        parsed: List[MouthCue] = []
        for i, item in enumerate(raw_cues):
            try:
                start = float(item["start"])
                end = float(item["end"])
                raw_shape = str(item["value"])
            except (KeyError, ValueError, TypeError) as e:
                raise LipSyncOutputInvalidError(
                    f"Malformed cue at index {i}: {item} ({e})"
                ) from e

            mouth_shape = parse_mouth_shape(raw_shape)
            parsed.append(MouthCue(start=start, end=end, mouth_shape=mouth_shape))

        return parsed
