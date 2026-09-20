"""Speaker to voice mapping configuration."""
import os
from newsroom.models import VideoSpeaker

# Default verified Azure Neural voices:
# - Senior: authoritative, clear, formal broadcast tone
# - Jester: dynamic, expressive, comedic tone
DEFAULT_SENIOR_VOICE = "en-US-AndrewMultilingualNeural"
DEFAULT_JESTER_VOICE = "en-US-BrianMultilingualNeural"


class VoiceConfig:
    """Configurable speaker-to-voice mapping."""

    def __init__(
        self,
        senior_voice: str | None = None,
        jester_voice: str | None = None,
    ):
        self.senior_voice = (
            senior_voice
            or os.environ.get("AZURE_VOICE_SENIOR")
            or DEFAULT_SENIOR_VOICE
        )
        self.jester_voice = (
            jester_voice
            or os.environ.get("AZURE_VOICE_JESTER")
            or DEFAULT_JESTER_VOICE
        )

    def get_voice(self, speaker: VideoSpeaker) -> str:
        """Resolves speaker to configured voice name."""
        if speaker == VideoSpeaker.SENIOR:
            return self.senior_voice
        elif speaker == VideoSpeaker.JESTER:
            return self.jester_voice
        return self.senior_voice
