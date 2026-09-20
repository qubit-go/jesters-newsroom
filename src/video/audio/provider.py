"""Abstract base class for Text-to-Speech providers."""
from abc import ABC, abstractmethod
from video.audio.models import TTSAudioBytes


class TTSProvider(ABC):
    """Abstract interface for speech synthesis adapters."""

    @property
    @abstractmethod
    def provider_name(self) -> str:
        """Identifier for the provider (e.g. 'azure', 'mock')."""
        pass

    @abstractmethod
    def synthesize(self, text: str, voice: str) -> TTSAudioBytes:
        """Synthesizes verbatim text into complete in-memory RIFF/WAV audio bytes.

        Must return the complete WAV payload in memory without writing to disk.
        Does not know about scenes, newsroom reports, or file paths.

        Args:
            text: The exact dialogue string to synthesize.
            voice: The voice identifier to use.

        Returns:
            TTSAudioBytes containing the WAV payload.
        """
        pass
