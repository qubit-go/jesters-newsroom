"""Data models for Phase 5 — Video Audio Layer."""
from pathlib import Path
from pydantic import BaseModel, ConfigDict, Field
from newsroom.models import VideoSpeaker


class TTSAudioBytes(BaseModel):
    """Complete in-memory RIFF/WAV byte payload returned by a TTS provider."""
    model_config = ConfigDict(arbitrary_types_allowed=True)

    audio_bytes: bytes = Field(..., description="Complete RIFF/WAV byte payload.")
    provider: str = Field(..., description="Provider identifier (e.g. 'azure', 'mock').")
    voice: str = Field(..., description="Voice identifier used for synthesis.")


class AudioAsset(BaseModel):
    """Persisted, scene-correlated audio asset ready for the renderer."""
    scene_id: str = Field(..., description="Unique scene identifier.")
    speaker: VideoSpeaker = Field(..., description="Speaker identity.")
    text: str = Field(..., description="Exact verbatim spoken dialogue.")
    audio_path: Path = Field(..., description="Absolute filesystem path to the WAV file.")
    duration: float = Field(..., description="Actual measured duration in seconds.", gt=0)
    provider: str = Field(..., description="TTS provider name.")
    voice: str = Field(..., description="Voice identifier used.")


class AudioManifest(BaseModel):
    """Manifest describing all scene audio assets and total duration."""
    assets: list[AudioAsset] = Field(default_factory=list)
    total_duration: float = Field(..., description="Sum of measured scene audio durations.", ge=0)
