"""Audio asset preparation pipeline for JesterVideoScript."""
import io
import logging
from pathlib import Path
import wave

from newsroom.models import JesterVideoScript, VideoSpeaker
from newsroom.tasks.video_tasks import (
    validate_dialogue_completeness,
    validate_dialogue_provenance,
)
from video.audio.cache import TTSCache, _validate_wav
from video.audio.models import AudioAsset, AudioManifest
from video.audio.provider import TTSProvider
from video.audio.voices import VoiceConfig
from video.script_generator import apply_audio_durations

logger = logging.getLogger("video.audio.pipeline")


def _measure_wav_duration(wav_path: Path) -> float:
    """Measures the exact duration in seconds from the WAV file header."""
    with wave.open(str(wav_path), "rb") as wf:
        nframes = wf.getnframes()
        framerate = wf.getframerate()
        if framerate <= 0:
            raise wave.Error(f"Invalid framerate {framerate} in {wav_path}")
        return round(float(nframes) / float(framerate), 3)


def prepare_audio_assets(
    script: JesterVideoScript,
    provider: TTSProvider,
    voice_config: VoiceConfig | None = None,
    cache: TTSCache | None = None,
    output_dir: Path | str = "artifacts/audio",
) -> AudioManifest:
    """Generates audio files for all scenes in a JesterVideoScript and returns an AudioManifest.

    - Pre-validates dialogue provenance (no claim IDs) and dialogue completeness (no trailing truncation).
    - Receives verbatim scene.dialogue (no LLM rewriting, sanitizing, or summarizing).
    - Resolves speaker voice from VoiceConfig.
    - Checks cache before synthesis; stores newly synthesized audio.
    - Writes valid RIFF/WAV files to output_dir / f"{scene.scene_id}.wav".
    - Measures actual duration from the written WAV header.
    - Assembles and returns the AudioManifest.

    Args:
        script: The candidate JesterVideoScript.
        provider: The TTSProvider (e.g. AzureTTSProvider or MockTTSProvider).
        voice_config: VoiceConfig mapping speakers to voices.
        cache: Optional TTSCache for filesystem caching.
        output_dir: Target directory where audio files will be persisted.

    Returns:
        AudioManifest containing all AudioAssets and total duration.
    """
    # 0. Pre-synthesis guardrails: malformed or incomplete script fails before any synthesis work
    validate_dialogue_provenance(script)
    validate_dialogue_completeness(script)

    voice_cfg = voice_config or VoiceConfig()
    out_path = Path(output_dir).resolve()
    out_path.mkdir(parents=True, exist_ok=True)

    assets: list[AudioAsset] = []

    for scene in script.scenes:
        voice = voice_cfg.get_voice(scene.speaker)
        text = scene.dialogue  # Exact verbatim dialogue preserved

        # 1. Check cache if available
        audio_bytes: bytes | None = None
        if cache:
            audio_bytes = cache.get(
                provider=provider.provider_name,
                voice=voice,
                text=text,
            )

        # 2. Synthesize on cache miss
        if audio_bytes is None:
            synth_result = provider.synthesize(text=text, voice=voice)
            audio_bytes = synth_result.audio_bytes
            # Validate bytes before saving
            _validate_wav(audio_bytes)
            if cache:
                cache.put(
                    provider=provider.provider_name,
                    voice=voice,
                    text=text,
                    audio_bytes=audio_bytes,
                )

        # 3. Write scene audio file
        scene_wav_file = out_path / f"{scene.scene_id}.wav"
        scene_wav_file.write_bytes(audio_bytes)

        # 4. Measure duration from written WAV
        measured_duration = _measure_wav_duration(scene_wav_file)

        assets.append(
            AudioAsset(
                scene_id=scene.scene_id,
                speaker=scene.speaker,
                text=text,
                audio_path=scene_wav_file,
                duration=measured_duration,
                provider=provider.provider_name,
                voice=voice,
            )
        )

    total_duration = round(sum(a.duration for a in assets), 3)

    return AudioManifest(
        assets=assets,
        total_duration=total_duration,
    )


def prepare_script_with_audio(
    script: JesterVideoScript,
    provider: TTSProvider,
    voice_config: VoiceConfig | None = None,
    cache: TTSCache | None = None,
    output_dir: Path | str = "artifacts/audio",
) -> tuple[JesterVideoScript, AudioManifest]:
    """Prepares audio assets and returns an immutable timing-adjusted JesterVideoScript.

    The original script remains strictly unmodified.
    The new script's scene target_durations and total target_duration are recalculated
    from actual measured audio durations via apply_audio_durations().

    Returns:
        (timing_adjusted_script, audio_manifest)
    """
    manifest = prepare_audio_assets(
        script=script,
        provider=provider,
        voice_config=voice_config,
        cache=cache,
        output_dir=output_dir,
    )

    durations_map = {asset.scene_id: asset.duration for asset in manifest.assets}
    adjusted_script = apply_audio_durations(script, durations_map)

    return adjusted_script, manifest
