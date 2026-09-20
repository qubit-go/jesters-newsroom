"""Deterministic, offline MockTTSProvider generating measurable PCM WAV bytes."""
import io
import math
import struct
import wave
from video.audio.models import TTSAudioBytes
from video.audio.provider import TTSProvider


class MockTTSProvider(TTSProvider):
    """Offline mock provider producing valid RIFF/WAV audio bytes with measurable durations."""

    def __init__(self, sample_rate: int = 16000):
        self.sample_rate = sample_rate

    @property
    def provider_name(self) -> str:
        return "mock"

    def synthesize(self, text: str, voice: str) -> TTSAudioBytes:
        """Synthesizes text into a valid 16-bit mono 16kHz PCM WAV byte stream.

        Duration is calculated deterministically from word count:
        expected_duration = round(max(1.5, len(text.split()) * 0.4 + 0.5), 2)
        The WAV data frames are generated so that:
        nframes / framerate == expected_duration
        """
        words = text.strip().split()
        expected_duration = round(max(1.5, len(words) * 0.4 + 0.5), 2)
        nframes = int(expected_duration * self.sample_rate)

        buf = io.BytesIO()
        with wave.open(buf, "wb") as wf:
            wf.setnchannels(1)        # mono
            wf.setsampwidth(2)        # 16-bit
            wf.setframerate(self.sample_rate)

            # Generate gentle sine tone (220 Hz) so frames contain non-zero audio samples
            freq = 220.0
            volume = 4000  # comfortable amplitude within 16-bit range (-32768 to 32767)
            samples = bytearray()
            for i in range(nframes):
                sample_val = int(volume * math.sin(2.0 * math.pi * freq * (i / self.sample_rate)))
                samples.extend(struct.pack("<h", sample_val))
            wf.writeframes(bytes(samples))

        return TTSAudioBytes(
            audio_bytes=buf.getvalue(),
            provider=self.provider_name,
            voice=voice,
        )
