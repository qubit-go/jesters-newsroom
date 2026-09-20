"""Pure storage filesystem cache for synthesized WAV audio bytes."""
import hashlib
import io
import logging
from pathlib import Path
import wave

logger = logging.getLogger("video.audio.cache")


def _validate_wav(data: bytes) -> None:
    """Validates that bytes represent a readable, non-empty RIFF/WAV file.

    Raises:
        wave.Error: If the WAV header or container structure is invalid.
        EOFError: If the byte stream terminates unexpectedly.
    """
    if len(data) < 44:
        raise wave.Error("WAV data smaller than minimum 44-byte RIFF header")
    with wave.open(io.BytesIO(data), "rb") as wf:
        if wf.getnframes() <= 0 or wf.getframerate() <= 0:
            raise wave.Error("Empty frames or invalid framerate in WAV data")


class TTSCache:
    """Filesystem cache storing synthesized WAV bytes with readable-WAV validation."""

    def __init__(
        self,
        cache_dir: Path | str = ".cache/audio",
        cache_version: str = "v1",
        enabled: bool = True,
    ):
        self.cache_dir = Path(cache_dir)
        self.cache_version = cache_version
        self.enabled = enabled

    def get_key(self, provider: str, voice: str, text: str) -> str:
        """Calculates deterministic sha256 cache key from provider, voice, text, and cache version."""
        content = f"{provider}:{voice}:{text}:{self.cache_version}"
        return hashlib.sha256(content.encode("utf-8")).hexdigest()

    def get(self, provider: str, voice: str, text: str) -> bytes | None:
        """Returns cached bytes ONLY if present and verified as a readable WAV.

        Malformed or truncated cache data is evicted and treated as a cache miss.
        """
        if not self.enabled:
            return None

        key = self.get_key(provider, voice, text)
        file_path = self.cache_dir / f"{key}.wav"

        if not file_path.exists():
            return None

        try:
            data = file_path.read_bytes()
            _validate_wav(data)
            return data
        except (wave.Error, EOFError, OSError) as e:
            logger.warning("Evicting corrupted or invalid cache entry %s: %s", file_path, e)
            try:
                file_path.unlink(missing_ok=True)
            except OSError:
                pass
            return None

    def put(self, provider: str, voice: str, text: str, audio_bytes: bytes) -> None:
        """Writes validated WAV audio bytes to cache storage."""
        if not self.enabled:
            return

        self.cache_dir.mkdir(parents=True, exist_ok=True)
        key = self.get_key(provider, voice, text)
        file_path = self.cache_dir / f"{key}.wav"
        file_path.write_bytes(audio_bytes)

    def has(self, provider: str, voice: str, text: str) -> bool:
        """Checks if a valid entry exists in cache without reading entire payload."""
        return self.get(provider, voice, text) is not None
