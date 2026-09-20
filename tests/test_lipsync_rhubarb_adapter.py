"""Tests for Rhubarb provider adapter and MockLipSyncProvider."""

import json
from pathlib import Path
import pytest

from video.lipsync.models import (
    MouthCue,
    MouthShape,
    LipSyncProviderUnavailableError,
    LipSyncOutputInvalidError,
)
from video.lipsync.provider import MockLipSyncProvider
from video.lipsync.rhubarb import (
    RhubarbLipSyncProvider,
    find_rhubarb_binary,
    is_rhubarb_available,
)


def test_mock_provider_with_explicit_fixture(tmp_path: Path):
    audio_file = tmp_path / "test.wav"
    audio_file.write_bytes(b"dummy")

    fixtures = [
        MouthCue(start=0.0, end=0.5, mouth_shape=MouthShape.X),
        MouthCue(start=0.5, end=1.0, mouth_shape=MouthShape.B),
        MouthCue(start=1.0, end=1.5, mouth_shape=MouthShape.D),
    ]
    provider = MockLipSyncProvider(cues=fixtures)
    assert provider.provider_name == "mock"
    assert provider.provider_version == "mock-1.0.0"

    cues = provider.generate(audio_file)
    assert len(cues) == 3
    assert cues[0].mouth_shape == MouthShape.X
    assert cues[1].mouth_shape == MouthShape.B
    assert cues[2].mouth_shape == MouthShape.D


def test_mock_provider_default_deterministic_generation(tmp_path: Path):
    audio_file = tmp_path / "dialogue.wav"
    # Write a simple 1.0 second WAV file
    import wave
    with wave.open(str(audio_file), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(16000)
        wf.writeframes(b"\x00\x00" * 16000)

    provider = MockLipSyncProvider()
    cues = provider.generate(audio_file)
    assert len(cues) >= 4
    # All cues valid
    for c in cues:
        assert isinstance(c.mouth_shape, MouthShape)
        assert c.end > c.start


def test_mock_provider_missing_audio_raises():
    provider = MockLipSyncProvider()
    with pytest.raises(FileNotFoundError):
        provider.generate(Path("non_existent.wav"))


def test_rhubarb_provider_missing_binary():
    with pytest.raises(LipSyncProviderUnavailableError) as exc:
        RhubarbLipSyncProvider(binary_path=Path("/invalid/path/to/rhubarb_xyz"))
    assert "not found" in str(exc.value)


def test_rhubarb_json_parsing_and_duration_discarding():
    # Construct an instance by subclassing or mocking binary
    class DummyRhubarb(RhubarbLipSyncProvider):
        def __init__(self):
            self._version = "1.13.0"
            self._config_version = "test-v1"

    provider = DummyRhubarb()
    sample_json = json.dumps({
        "metadata": {
            "soundFile": "/tmp/test.wav",
            "duration": 10.203
        },
        "mouthCues": [
            {"start": 0.00, "end": 0.35, "value": "X"},
            {"start": 0.35, "end": 0.70, "value": "B"},
            {"start": 0.70, "end": 1.20, "value": "D"},
            {"start": 1.20, "end": 1.50, "value": "X"}
        ]
    })

    cues = provider._parse_rhubarb_json(sample_json)
    assert len(cues) == 4
    assert cues[0].mouth_shape == MouthShape.X
    assert cues[1].mouth_shape == MouthShape.B
    assert cues[2].mouth_shape == MouthShape.D
    assert cues[3].mouth_shape == MouthShape.X
    # Duration was not injected into cues, proving it was cleanly discarded
    assert not hasattr(cues[0], "duration")


def test_rhubarb_json_parsing_invalid_shape():
    class DummyRhubarb(RhubarbLipSyncProvider):
        def __init__(self):
            pass

    provider = DummyRhubarb()
    invalid_json = json.dumps({
        "metadata": {"duration": 1.0},
        "mouthCues": [
            {"start": 0.0, "end": 0.5, "value": "INVALID_SHAPE"}
        ]
    })

    with pytest.raises(LipSyncOutputInvalidError) as exc:
        provider._parse_rhubarb_json(invalid_json)
    assert "Unsupported mouth shape" in str(exc.value)


def test_rhubarb_json_parsing_malformed_json():
    class DummyRhubarb(RhubarbLipSyncProvider):
        def __init__(self):
            pass

    provider = DummyRhubarb()
    with pytest.raises(LipSyncOutputInvalidError):
        provider._parse_rhubarb_json("not valid json at all")


@pytest.mark.skipif(not is_rhubarb_available(), reason="Rhubarb binary not available locally")
def test_live_rhubarb_smoke(tmp_path: Path):
    audio_file = tmp_path / "live_test.wav"
    import wave
    with wave.open(str(audio_file), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(16000)
        wf.writeframes(b"\x00\x00" * 16000)

    provider = RhubarbLipSyncProvider()
    cues = provider.generate(audio_file)
    assert len(cues) > 0
