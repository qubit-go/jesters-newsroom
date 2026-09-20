"""Phase 5 — Video Audio Layer."""
from video.audio.azure import AzureTTSProvider
from video.audio.cache import TTSCache, _validate_wav
from video.audio.exceptions import (
    TTSConfigurationError,
    TTSError,
    TTSSynthesisError,
)
from video.audio.mock import MockTTSProvider
from video.audio.models import (
    AudioAsset,
    AudioManifest,
    TTSAudioBytes,
)
from video.audio.pipeline import (
    prepare_audio_assets,
    prepare_script_with_audio,
)
from video.audio.provider import TTSProvider
from video.audio.voices import (
    DEFAULT_JESTER_VOICE,
    DEFAULT_SENIOR_VOICE,
    VoiceConfig,
)

__all__ = [
    "AudioAsset",
    "AudioManifest",
    "AzureTTSProvider",
    "DEFAULT_JESTER_VOICE",
    "DEFAULT_SENIOR_VOICE",
    "MockTTSProvider",
    "TTSAudioBytes",
    "TTSCache",
    "TTSConfigurationError",
    "TTSError",
    "TTSProvider",
    "TTSSynthesisError",
    "VoiceConfig",
    "_validate_wav",
    "prepare_audio_assets",
    "prepare_script_with_audio",
]
