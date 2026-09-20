"""Azure Cognitive Services Speech Text-to-Speech provider adapter."""
import logging
import os
import azure.cognitiveservices.speech as speechsdk
from video.audio.exceptions import TTSConfigurationError, TTSSynthesisError
from video.audio.models import TTSAudioBytes
from video.audio.provider import TTSProvider

logger = logging.getLogger("video.audio.azure")


class AzureTTSProvider(TTSProvider):
    """Adapter for Azure AI Speech Text-to-Speech synthesis returning in-memory WAV bytes.

    Uses AZURE_SPEECH_KEY and AZURE_SPEECH_REGION.
    Never logs credentials or writes temporary files to disk.
    """

    def __init__(
        self,
        key: str | None = None,
        region: str | None = None,
    ):
        self._key = key or os.environ.get("AZURE_SPEECH_KEY")
        self._region = region or os.environ.get("AZURE_SPEECH_REGION")

        if not self._key or not self._region:
            missing = []
            if not self._key:
                missing.append("AZURE_SPEECH_KEY")
            if not self._region:
                missing.append("AZURE_SPEECH_REGION")
            raise TTSConfigurationError(
                f"AzureTTSProvider requires credentials. Missing environment variables: {', '.join(missing)}"
            )

    @property
    def provider_name(self) -> str:
        return "azure"

    def synthesize(self, text: str, voice: str) -> TTSAudioBytes:
        """Synthesizes text into complete in-memory RIFF/WAV audio bytes using Azure Speech SDK."""
        try:
            speech_config = speechsdk.SpeechConfig(
                subscription=self._key,
                region=self._region,
            )
            speech_config.speech_synthesis_voice_name = voice
            # Set RIFF 16kHz 16-bit mono PCM format
            speech_config.set_speech_synthesis_output_format(
                speechsdk.SpeechSynthesisOutputFormat.Riff16Khz16BitMonoPcm
            )

            # Synthesize directly to memory without speaker or file audio config
            synthesizer = speechsdk.SpeechSynthesizer(
                speech_config=speech_config,
                audio_config=None,
            )

            result = synthesizer.speak_text_async(text).get()

            if result.reason == speechsdk.ResultReason.SynthesizingAudioCompleted:
                audio_data = result.audio_data
                if not audio_data:
                    raise TTSSynthesisError(
                        f"Azure synthesis succeeded but returned empty audio payload for voice '{voice}'."
                    )
                return TTSAudioBytes(
                    audio_bytes=audio_data,
                    provider=self.provider_name,
                    voice=voice,
                )

            elif result.reason == speechsdk.ResultReason.Canceled:
                cancellation_details = result.cancellation_details
                err_msg = (
                    f"Azure TTS synthesis canceled for voice '{voice}'. "
                    f"Reason: {cancellation_details.reason}. "
                    f"ErrorDetails: {cancellation_details.error_details}"
                )
                raise TTSSynthesisError(err_msg)

            else:
                raise TTSSynthesisError(
                    f"Azure TTS synthesis failed for voice '{voice}' with unexpected result reason: {result.reason}"
                )

        except (TTSConfigurationError, TTSSynthesisError):
            raise
        except Exception as e:
            raise TTSSynthesisError(f"Azure TTS synthesis failed unexpectedly for voice '{voice}': {e}") from e
