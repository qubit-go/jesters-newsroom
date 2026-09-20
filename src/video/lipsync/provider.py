"""LipSyncProvider interface and MockLipSyncProvider implementation."""

from pathlib import Path
from typing import List, Optional, Protocol, runtime_checkable
import wave

from video.lipsync.models import (
    MouthCue,
    MouthShape,
    LipSyncGenerationFailedError,
)


@runtime_checkable
class LipSyncProvider(Protocol):
    """Protocol for lip-sync providers analyzing audio to produce timed mouth cues.
    
    A provider is strictly decoupled from visual character assets and provenance.
    It receives an audio file and returns a list of MouthCue objects.
    """

    @property
    def provider_name(self) -> str:
        """Provider identifier."""
        ...

    @property
    def provider_version(self) -> Optional[str]:
        """Provider version string."""
        ...

    @property
    def provider_config_version(self) -> Optional[str]:
        """Provider configuration identifier."""
        ...

    def generate(self, audio_path: Path) -> List[MouthCue]:
        """Analyzes an audio file and emits timed mouth cues.
        
        Args:
            audio_path: Path to the input audio file (WAV).
            
        Returns:
            Chronologically ordered list of MouthCue objects.
            
        Raises:
            FileNotFoundError: If audio_path does not exist.
            LipSyncProviderUnavailableError: If provider backend is not installed/reachable.
            LipSyncGenerationFailedError: If processing fails.
            LipSyncOutputInvalidError: If output violates invariants or contains unsupported shapes.
        """
        ...


class MockLipSyncProvider:
    """Deterministic, configurable mock provider for offline testing and verification.
    
    Allows injecting explicit cue fixtures or generating a deterministic cue sequence
    covering all mouth shapes across the input audio duration.
    """

    def __init__(
        self,
        cues: Optional[List[MouthCue]] = None,
        provider_version: str = "mock-1.0.0",
        provider_config_version: str = "fixture-v1",
    ):
        self._cues = cues
        self._provider_version = provider_version
        self._provider_config_version = provider_config_version

    @property
    def provider_name(self) -> str:
        return "mock"

    @property
    def provider_version(self) -> Optional[str]:
        return self._provider_version

    @property
    def provider_config_version(self) -> Optional[str]:
        return self._provider_config_version

    def generate(self, audio_path: Path) -> List[MouthCue]:
        path = Path(audio_path)
        if not path.is_file():
            raise FileNotFoundError(f"Audio file not found: {path}")

        # If explicit fixture was provided, return a fresh copy
        if self._cues is not None:
            return [cue.model_copy() for cue in self._cues]

        # Determine approximate duration from WAV file header if possible
        duration = 2.0
        try:
            with wave.open(str(path), "rb") as wf:
                frames = wf.getnframes()
                rate = wf.getframerate()
                if rate > 0:
                    duration = frames / float(rate)
        except Exception:
            pass

        # Generate deterministic synthetic cue pattern cycling through shapes
        # Ensuring final cue covers audio up to terminal silence tolerance
        shapes_cycle = [
            MouthShape.X,
            MouthShape.B,
            MouthShape.C,
            MouthShape.D,
            MouthShape.E,
            MouthShape.B,
            MouthShape.C,
            MouthShape.D,
            MouthShape.G,
            MouthShape.H,
            MouthShape.F,
            MouthShape.A,
            MouthShape.X,
        ]

        cue_duration = 0.2
        cues: List[MouthCue] = []
        t = 0.0
        idx = 0

        # Leave small permitted terminal silence (< 0.2s)
        dialogue_end = max(0.2, duration - 0.1)

        while t < dialogue_end:
            next_t = min(t + cue_duration, dialogue_end)
            shape = shapes_cycle[idx % len(shapes_cycle)]
            cues.append(MouthCue(start=round(t, 4), end=round(next_t, 4), mouth_shape=shape))
            t = next_t
            idx += 1

        if not cues:
            cues.append(MouthCue(start=0.0, end=round(dialogue_end, 4), mouth_shape=MouthShape.X))

        return cues
