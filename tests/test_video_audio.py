"""Phase 5 — Video Audio Layer Tests.

Validates:
1. Provider contract & MockTTSProvider works offline.
2. Exact duration measurement: nframes / framerate == expected_duration.
3. Exact dialogue preservation: verbatim strings across numbers, dates, names, negations, epistemic language.
4. Scene-audio mapping: deterministic mapping for all 7 beats (SCENE-001 .. SCENE-007) with absolute Path.
5. Speaker-voice mapping: SENIOR -> Senior voice, JESTER -> Jester voice.
6. Duration propagation & immutability: apply_audio_durations() updates scene target_duration; original script is unchanged.
7. Filesystem cache behavior:
   - Cache hit on identical (provider, voice, text, cache_version).
   - Cache miss on changed text, changed voice, or changed cache version.
   - Corrupt WAV eviction: unreadable files evicted without crash, re-synthesized cleanly.
8. Failure visibility:
   - Missing credentials raises TTSConfigurationError.
   - Simulated Azure failure raises TTSSynthesisError.
   - No silent fallback to mock.
9. Live Azure Speech integration test (@pytest.mark.azure, opt-in).
"""
import io
import json
import os
from pathlib import Path
import pytest
import wave
from unittest.mock import MagicMock, patch

from newsroom.models import (
    JesterVideoScript,
    NewsroomResult,
    VideoBeat,
    VideoFormat,
    VideoScene,
    VideoSpeaker,
)
from video import (
    AudioManifest,
    AzureTTSProvider,
    DEFAULT_JESTER_VOICE,
    DEFAULT_SENIOR_VOICE,
    MockTTSProvider,
    TTSAudioBytes,
    TTSCache,
    TTSConfigurationError,
    TTSSynthesisError,
    VoiceConfig,
    generate_video_script,
    prepare_audio_assets,
    prepare_script_with_audio,
)
from video.audio.cache import _validate_wav


def build_test_script() -> JesterVideoScript:
    """Builds a deterministic 7-beat script conforming to STANDARD_7_BEAT."""
    scenes = [
        VideoScene(
            scene_id="SCENE-001",
            beat=VideoBeat.HOOK,
            target_duration=5.0,
            speaker=VideoSpeaker.JESTER,
            dialogue="Stop scrolling! Parliament did not legalize recreational cannabis on September 16, 2026.",
            visual="Jester cold open with caution tape.",
        ),
        VideoScene(
            scene_id="SCENE-002",
            beat=VideoBeat.LEAD_FACT,
            target_duration=10.0,
            speaker=VideoSpeaker.SENIOR,
            claim_ids=["CLM-001"],
            dialogue="In our lead investigation: The NDPS Act 1985 remains strictly in force with zero amendments.",
            visual="Anchor at desk with official gazette document.",
        ),
        VideoScene(
            scene_id="SCENE-003",
            beat=VideoBeat.REACTION,
            target_duration=10.0,
            speaker=VideoSpeaker.JESTER,
            claim_ids=["CLM-001"],
            dialogue="That's right, Section 8 is still the party pooper, and nobody is lighting up legally!",
            visual="Jester shaking head with siren graphic.",
        ),
        VideoScene(
            scene_id="SCENE-004",
            beat=VideoBeat.CONTEXT_DISPUTE,
            target_duration=10.0,
            speaker=VideoSpeaker.SENIOR,
            claim_ids=["CLM-002"],
            dialogue="Regarding market projections, there is active dispute: viral posts cite ₹1 trillion, but records show zero revenue.",
            visual="Split screen contrasting claims.",
        ),
        VideoScene(
            scene_id="SCENE-005",
            beat=VideoBeat.INTERPRETATION,
            target_duration=10.0,
            speaker=VideoSpeaker.JESTER,
            claim_ids=["CLM-002"],
            dialogue="So naturally the internet declared ₹1 trillion in profits on an imaginary policy!",
            visual="Jester with fake monopoly money.",
        ),
        VideoScene(
            scene_id="SCENE-006",
            beat=VideoBeat.TAKEAWAY,
            target_duration=10.0,
            speaker=VideoSpeaker.SENIOR,
            dialogue="The critical takeaway: Uttarakhand permits industrial hemp, but recreational marijuana remains illegal nationwide.",
            visual="Investigative board with state policies.",
        ),
        VideoScene(
            scene_id="SCENE-007",
            beat=VideoBeat.PUNCHLINE,
            target_duration=5.0,
            speaker=VideoSpeaker.JESTER,
            dialogue="Stay sharp, stay skeptical, and check the law before you celebrate! Good night!",
            visual="Jester bowing as lights dim.",
        ),
    ]

    return JesterVideoScript(
        title="Marijuana Legalization Fact Check",
        hook="Did Parliament legalize cannabis?",
        target_duration=60.0,
        format=VideoFormat.STANDARD_7_BEAT,
        scenes=scenes,
    )


# =========================================================================
# 1. Provider Contract & Mock Provider Offline Verification
# =========================================================================
def test_mock_provider_generates_valid_riff_wav_offline():
    """MockTTSProvider generates complete, readable RIFF/WAV audio bytes offline without network."""
    provider = MockTTSProvider(sample_rate=16000)
    assert provider.provider_name == "mock"

    text = "Parliament has not legalized recreational cannabis."
    result = provider.synthesize(text=text, voice="test-voice")

    assert isinstance(result, TTSAudioBytes)
    assert result.provider == "mock"
    assert result.voice == "test-voice"
    assert isinstance(result.audio_bytes, bytes)
    assert len(result.audio_bytes) > 44  # Greater than RIFF header

    # Validate header structure with _validate_wav
    _validate_wav(result.audio_bytes)

    # Inspect through standard wave module
    with wave.open(io.BytesIO(result.audio_bytes), "rb") as wf:
        assert wf.getnchannels() == 1
        assert wf.getsampwidth() == 2
        assert wf.getframerate() == 16000
        assert wf.getnframes() > 0


def test_mock_provider_exact_duration_measurement():
    """Verify that MockTTSProvider audio bytes produce nframes / framerate == expected_duration."""
    provider = MockTTSProvider(sample_rate=16000)
    text = "One two three four five six seven eight nine ten."
    words = text.split()
    expected_duration = round(max(1.5, len(words) * 0.4 + 0.5), 2)

    result = provider.synthesize(text=text, voice="test-voice")

    with wave.open(io.BytesIO(result.audio_bytes), "rb") as wf:
        nframes = wf.getnframes()
        framerate = wf.getframerate()
        measured_duration = round(nframes / framerate, 2)

    assert measured_duration == expected_duration


# =========================================================================
# 2. WAV Validation Helper Tests
# =========================================================================
def test_validate_wav_accepts_valid_wav_and_rejects_corrupted_data():
    """_validate_wav succeeds on valid RIFF/WAV and raises wave.Error / EOFError on malformed data."""
    # 1. Valid WAV
    provider = MockTTSProvider()
    valid_bytes = provider.synthesize("Valid dialogue text", "voice").audio_bytes
    _validate_wav(valid_bytes)  # Should not raise

    # 2. Less than 44 bytes
    with pytest.raises(wave.Error, match="smaller than minimum"):
        _validate_wav(b"RIFF1234")

    # 3. Garbage non-WAV bytes
    with pytest.raises(wave.Error):
        _validate_wav(b"NOT_A_WAV_HEADER_CORRUPT_BYTES_FOR_TESTING_123456789012345678901234567890")

    # 4. Zero frames
    empty_buf = io.BytesIO()
    with wave.open(empty_buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(16000)
        # Write 0 frames
    with pytest.raises(wave.Error, match="Empty frames"):
        _validate_wav(empty_buf.getvalue())


# =========================================================================
# 3. Exact Dialogue Preservation
# =========================================================================
def test_exact_dialogue_preservation_across_pipeline(tmp_path):
    """Verify that provider receives the exact, verbatim scene.dialogue without modification."""
    script = build_test_script()
    mock_provider = MagicMock(spec=MockTTSProvider)
    mock_provider.provider_name = "mock"

    real_mock = MockTTSProvider()
    mock_provider.synthesize.side_effect = real_mock.synthesize

    prepare_audio_assets(script=script, provider=mock_provider, output_dir=tmp_path)

    # Check every call to synthesize received exact verbatim dialogue
    assert mock_provider.synthesize.call_count == len(script.scenes)
    for idx, scene in enumerate(script.scenes):
        call_args = mock_provider.synthesize.call_args_list[idx]
        passed_text = call_args.kwargs.get("text") or call_args.args[0]
        assert passed_text == scene.dialogue
        # Test exact preservation of numbers, dates, legal terms
        if "September 16, 2026" in scene.dialogue:
            assert "September 16, 2026" in passed_text
        if "₹1 trillion" in scene.dialogue:
            assert "₹1 trillion" in passed_text
        if "NDPS Act 1985" in scene.dialogue:
            assert "NDPS Act 1985" in passed_text
        if "not legalize" in scene.dialogue:
            assert "not legalize" in passed_text


# =========================================================================
# 4. Scene-Audio Mapping & Speaker-Voice Mapping
# =========================================================================
def test_scene_audio_and_speaker_voice_mapping(tmp_path):
    """Verify deterministic scene_id to audio file mapping with absolute Path and correct voice."""
    script = build_test_script()
    provider = MockTTSProvider()
    voice_cfg = VoiceConfig(
        senior_voice="custom-senior-voice",
        jester_voice="custom-jester-voice",
    )

    manifest = prepare_audio_assets(
        script=script,
        provider=provider,
        voice_config=voice_cfg,
        output_dir=tmp_path,
    )

    assert isinstance(manifest, AudioManifest)
    assert len(manifest.assets) == 7

    for idx, asset in enumerate(manifest.assets):
        scene = script.scenes[idx]
        assert asset.scene_id == scene.scene_id
        assert asset.speaker == scene.speaker
        assert asset.text == scene.dialogue
        assert asset.provider == "mock"
        assert isinstance(asset.audio_path, Path)
        assert asset.audio_path.is_absolute()
        assert asset.audio_path.exists()
        assert asset.audio_path.name == f"{scene.scene_id}.wav"
        assert asset.duration > 0

        # Voice mapping check
        if scene.speaker == VideoSpeaker.SENIOR:
            assert asset.voice == "custom-senior-voice"
        else:
            assert asset.voice == "custom-jester-voice"


# =========================================================================
# 5. Duration Propagation & Immutability
# =========================================================================
def test_duration_propagation_and_script_immutability(tmp_path):
    """Verify prepare_script_with_audio produces timing-adjusted script while original remains immutable."""
    script = build_test_script()
    provider = MockTTSProvider()

    # Initial target durations in script
    orig_durations = [s.target_duration for s in script.scenes]
    orig_total = script.target_duration

    adjusted_script, manifest = prepare_script_with_audio(
        script=script,
        provider=provider,
        output_dir=tmp_path,
    )

    # 1. Verify original script is completely unmodified
    assert script.target_duration == orig_total
    for idx, s in enumerate(script.scenes):
        assert s.target_duration == orig_durations[idx]

    # 2. Verify adjusted script reflects actual measured durations
    for idx, scene in enumerate(adjusted_script.scenes):
        asset = manifest.assets[idx]
        assert scene.target_duration == asset.duration
        assert scene.scene_id == asset.scene_id
        assert scene.beat == script.scenes[idx].beat
        assert scene.speaker == script.scenes[idx].speaker

    expected_total = round(sum(a.duration for a in manifest.assets), 3)
    assert abs(adjusted_script.target_duration - expected_total) < 1e-4
    assert abs(manifest.total_duration - expected_total) < 1e-4


# =========================================================================
# 6. Filesystem Cache Behavior & Malformed WAV Eviction
# =========================================================================
def test_cache_hits_misses_and_corrupt_eviction(tmp_path):
    """Test cache hit on identical inputs, miss on changes, and automatic eviction on corrupted file."""
    cache_dir = tmp_path / "audio_cache"
    cache = TTSCache(cache_dir=cache_dir, cache_version="v1", enabled=True)
    provider = MockTTSProvider()

    text = "Testing cache retrieval and invalidation."
    voice = "voice-a"

    # 1. Initial state: cache miss
    assert cache.get("mock", voice, text) is None

    # 2. Put valid audio
    audio_data = provider.synthesize(text, voice).audio_bytes
    cache.put("mock", voice, text, audio_data)

    # 3. Cache hit
    cached = cache.get("mock", voice, text)
    assert cached is not None
    assert cached == audio_data

    # 4. Cache miss on changed dialogue
    assert cache.get("mock", voice, "Different dialogue") is None

    # 5. Cache miss on changed voice
    assert cache.get("mock", "voice-b", text) is None

    # 6. Cache miss on changed cache_version
    cache_v2 = TTSCache(cache_dir=cache_dir, cache_version="v2", enabled=True)
    assert cache_v2.get("mock", voice, text) is None

    # 7. Corrupted WAV in cache is automatically evicted and treated as cache miss
    key = cache.get_key("mock", voice, text)
    corrupted_file = cache_dir / f"{key}.wav"
    corrupted_file.write_bytes(b"CORRUPTED_GARBAGE_PAYLOAD_NOT_A_VALID_WAV_1234567890")

    assert cache.get("mock", voice, text) is None  # Evicted and returns None
    assert not corrupted_file.exists()             # File unlinked


def test_pipeline_uses_cache_on_repeated_runs(tmp_path):
    """Pipeline reuses cached audio on second call without invoking provider synthesis."""
    script = build_test_script()
    cache_dir = tmp_path / "pipeline_cache"
    cache = TTSCache(cache_dir=cache_dir, cache_version="v1", enabled=True)

    mock_provider = MagicMock(spec=MockTTSProvider)
    mock_provider.provider_name = "mock"
    real_mock = MockTTSProvider()
    mock_provider.synthesize.side_effect = real_mock.synthesize

    # Run 1: Cache misses, synthesizes all 7 scenes
    prepare_audio_assets(script=script, provider=mock_provider, cache=cache, output_dir=tmp_path / "run1")
    assert mock_provider.synthesize.call_count == 7

    # Run 2: Cache hits, 0 additional calls to synthesize
    prepare_audio_assets(script=script, provider=mock_provider, cache=cache, output_dir=tmp_path / "run2")
    assert mock_provider.synthesize.call_count == 7  # Unchanged!


# =========================================================================
# 7. Failure Visibility & Credential Guardrails
# =========================================================================
def test_azure_provider_raises_configuration_error_when_credentials_missing(monkeypatch):
    """AzureTTSProvider raises TTSConfigurationError if AZURE_SPEECH_KEY or AZURE_SPEECH_REGION is missing."""
    monkeypatch.delenv("AZURE_SPEECH_KEY", raising=False)
    monkeypatch.delenv("AZURE_SPEECH_REGION", raising=False)

    with pytest.raises(TTSConfigurationError, match="Missing environment variables"):
        AzureTTSProvider()


def test_azure_provider_raises_synthesis_error_on_azure_failure():
    """AzureTTSProvider raises TTSSynthesisError on cancellation without silent fallback."""
    with patch("azure.cognitiveservices.speech.SpeechSynthesizer") as mock_synth_cls, \
         patch("azure.cognitiveservices.speech.SpeechConfig"):

        mock_synth = MagicMock()
        mock_synth_cls.return_value = mock_synth

        # Mock a canceled speech synthesis result
        mock_result = MagicMock()
        import azure.cognitiveservices.speech as speechsdk
        mock_result.reason = speechsdk.ResultReason.Canceled
        mock_result.cancellation_details.reason = speechsdk.CancellationReason.Error
        mock_result.cancellation_details.error_details = "Simulated Azure quota or auth failure"
        mock_synth.speak_text_async.return_value.get.return_value = mock_result

        provider = AzureTTSProvider(key="dummy-key", region="eastus")

        with pytest.raises(TTSSynthesisError, match="Simulated Azure quota or auth failure"):
            provider.synthesize("Test dialogue", voice=DEFAULT_SENIOR_VOICE)


# =========================================================================
# 8. Live Azure Speech Integration Test (Opt-in: pytest -m azure)
# =========================================================================
@pytest.mark.azure
def test_live_azure_speech_synthesis_on_marijuana_scene(tmp_path):
    """Opt-in live Azure Speech synthesis test using environment credentials.

    Runs only when explicitly invoked: pytest -m azure
    Verifies:
    - AzureTTSProvider synthesizes a real scene dialogue into RIFF/WAV bytes.
    - WAV file is written to disk.
    - wave.open reads non-empty frames and valid framerate (> 0s).
    """
    key = os.environ.get("AZURE_SPEECH_KEY")
    region = os.environ.get("AZURE_SPEECH_REGION")

    if not key or not region:
        pytest.skip("AZURE_SPEECH_KEY or AZURE_SPEECH_REGION not set in environment.")

    # Load real scene dialogue from sample_marijuana_result.json
    sample_path = Path("sample_marijuana_result.json")
    if not sample_path.exists():
        pytest.skip("sample_marijuana_result.json not found.")

    with open(sample_path) as f:
        newsroom_res = NewsroomResult.model_validate(json.load(f))

    script = generate_video_script(newsroom_res)
    assert len(script.scenes) >= 7

    # Select Lead Fact scene (Senior speaker)
    lead_scene = script.scenes[1]
    assert lead_scene.speaker == VideoSpeaker.SENIOR

    provider = AzureTTSProvider(key=key, region=region)
    voice = DEFAULT_SENIOR_VOICE

    # Synthesize verbatim dialogue
    result = provider.synthesize(text=lead_scene.dialogue, voice=voice)

    assert isinstance(result, TTSAudioBytes)
    assert result.provider == "azure"
    assert result.voice == voice
    assert len(result.audio_bytes) > 44

    # Validate WAV integrity
    _validate_wav(result.audio_bytes)

    # Persist and measure
    out_file = tmp_path / f"{lead_scene.scene_id}.wav"
    out_file.write_bytes(result.audio_bytes)

    with wave.open(str(out_file), "rb") as wf:
        nframes = wf.getnframes()
        framerate = wf.getframerate()
        duration = nframes / framerate

    assert duration > 1.0  # Real speech is definitely > 1 second
    assert framerate == 16000
