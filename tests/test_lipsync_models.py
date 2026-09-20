"""Unit tests for lip-sync domain models, enums, exceptions, and timeline validation."""

from pathlib import Path
import pytest

from video.lipsync.models import (
    MouthShape,
    MouthCue,
    MouthPlacement,
    JESTER_POC_MOUTH_PLACEMENT,
    LipSyncProvenance,
    LipSyncResult,
    LipSyncOutputInvalidError,
    parse_mouth_shape,
    validate_cue_timeline,
)
from video.lipsync.provenance import compute_audio_sha256, build_lipsync_provenance


def test_mouth_shape_parsing_valid():
    assert parse_mouth_shape("X") == MouthShape.X
    assert parse_mouth_shape("a") == MouthShape.A
    assert parse_mouth_shape(" B ") == MouthShape.B
    assert parse_mouth_shape("h") == MouthShape.H


def test_mouth_shape_parsing_invalid():
    with pytest.raises(LipSyncOutputInvalidError) as exc_info:
        parse_mouth_shape("Z")
    assert "Unsupported mouth shape 'Z'" in str(exc_info.value)


def test_mouth_cue_half_open_interval():
    cue = MouthCue(start=0.0, end=0.5, mouth_shape=MouthShape.X)
    assert cue.start == 0.0
    assert cue.end == 0.5
    assert cue.mouth_shape == MouthShape.X

    with pytest.raises(ValueError):
        MouthCue(start=1.0, end=1.0, mouth_shape=MouthShape.A)

    with pytest.raises(ValueError):
        MouthCue(start=1.5, end=1.0, mouth_shape=MouthShape.B)

    with pytest.raises(ValueError):
        MouthCue(start=-0.1, end=1.0, mouth_shape=MouthShape.C)


def test_mouth_placement_anchor_calculation():
    fixture = JESTER_POC_MOUTH_PLACEMENT
    assert fixture.x == 342
    assert fixture.y == 299
    assert fixture.width == 135
    assert fixture.height == 76
    # top_left = (342 - 67, 299 - 38) = (275, 261)
    assert fixture.top_left == (275, 261)


def test_validate_cue_timeline_success():
    cues = [
        MouthCue(start=0.0, end=0.5, mouth_shape=MouthShape.X),
        MouthCue(start=0.5, end=1.2, mouth_shape=MouthShape.B),
        MouthCue(start=1.2, end=1.8, mouth_shape=MouthShape.D),
    ]
    # Audio duration 2.0s with terminal silence tolerance 0.5s: 1.8 >= 2.0 - 0.5 = 1.5 -> Valid!
    validate_cue_timeline(cues, audio_duration=2.0, terminal_silence_tolerance=0.5)


def test_validate_cue_timeline_empty_fails():
    with pytest.raises(LipSyncOutputInvalidError) as exc:
        validate_cue_timeline([], audio_duration=2.0)
    assert "empty" in str(exc.value)


def test_validate_cue_timeline_negative_duration_fails():
    cues = [MouthCue(start=0.0, end=0.5, mouth_shape=MouthShape.X)]
    with pytest.raises(LipSyncOutputInvalidError) as exc:
        validate_cue_timeline(cues, audio_duration=-1.0)
    assert "positive" in str(exc.value)


def test_validate_cue_timeline_ordering_and_overlaps():
    # Out of order
    cues_out_of_order = [
        MouthCue(start=0.5, end=1.0, mouth_shape=MouthShape.A),
        MouthCue(start=0.2, end=0.6, mouth_shape=MouthShape.B),
    ]
    with pytest.raises(LipSyncOutputInvalidError) as exc:
        validate_cue_timeline(cues_out_of_order, audio_duration=2.0)
    assert "chronological order" in str(exc.value)

    # Significant overlap
    cues_overlap = [
        MouthCue(start=0.0, end=0.8, mouth_shape=MouthShape.A),
        MouthCue(start=0.5, end=1.5, mouth_shape=MouthShape.B),
    ]
    with pytest.raises(LipSyncOutputInvalidError) as exc:
        validate_cue_timeline(cues_overlap, audio_duration=2.0)
    assert "overlaps" in str(exc.value)


def test_validate_cue_timeline_exceeding_duration_fails():
    cues = [
        MouthCue(start=0.0, end=2.8, mouth_shape=MouthShape.X),
    ]
    # audio_duration=2.0, tolerance=0.5 -> max allowed end is 2.5
    with pytest.raises(LipSyncOutputInvalidError) as exc:
        validate_cue_timeline(cues, audio_duration=2.0, terminal_silence_tolerance=0.5)
    assert "exceeding audio duration" in str(exc.value)


def test_validate_cue_timeline_premature_truncation_fails():
    cues = [
        MouthCue(start=0.0, end=1.0, mouth_shape=MouthShape.X),
    ]
    # audio_duration=2.0, tolerance=0.5 -> min required end is 1.5, cue ends at 1.0
    with pytest.raises(LipSyncOutputInvalidError) as exc:
        validate_cue_timeline(cues, audio_duration=2.0, terminal_silence_tolerance=0.5)
    assert "prematurely" in str(exc.value)


def test_provenance_and_result_deduplication(tmp_path: Path):
    audio_file = tmp_path / "test.wav"
    audio_file.write_bytes(b"RIFFdummydataWAVEfmt ")

    provenance = build_lipsync_provenance(
        character_asset_id="JESTER_001_REF_MASTER",
        audio_asset_id="scene_001",
        audio_path=audio_file,
        provider_name="mock",
        provider_version="mock-1.0",
        provider_config_version="v1",
        cue_count=2,
    )
    assert provenance.character_asset_id == "JESTER_001_REF_MASTER"
    assert provenance.audio_asset_id == "scene_001"
    assert len(provenance.source_audio_hash) == 64
    assert provenance.provider_name == "mock"
    assert provenance.provider_config_version == "v1"

    cues = [
        MouthCue(start=0.0, end=0.5, mouth_shape=MouthShape.X),
        MouthCue(start=0.5, end=1.0, mouth_shape=MouthShape.B),
    ]
    result = LipSyncResult(
        audio_duration=1.0,
        cues=cues,
        provenance=provenance,
    )
    # Check that LipSyncResult does NOT have a duplicated source_audio_hash attribute
    assert not hasattr(result, "source_audio_hash")
    assert result.provenance.source_audio_hash == provenance.source_audio_hash
    assert result.audio_duration == 1.0
