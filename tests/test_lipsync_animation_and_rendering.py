"""Tests for sprite registry, frame resolution invariants, compositor, and video rendering."""

import math
from pathlib import Path
import pytest
from PIL import Image
import wave

from video.lipsync.models import (
    MouthShape,
    MouthCue,
    MouthPlacement,
    JESTER_POC_MOUTH_PLACEMENT,
    LipSyncMouthAssetIncompleteError,
    LipSyncCharacterIncompatibleError,
    LipSyncOutputInvalidError,
)
from video.lipsync.animation import (
    MouthSpriteRegistry,
    resolve_frame_shape,
    DeterministicMouthCompositor,
    validate_character_compatibility,
)
from video.lipsync.renderer import FFmpegLipSyncRenderer, probe_stream_durations
from video.lipsync.service import LipSyncService
from video.lipsync.provider import MockLipSyncProvider


def test_deterministic_frame_level_cue_assignment():
    """Verifies deterministic frame mapping on half-open intervals [start, end).
    
    Given:
      fps = 24
      cue 0: 0.0–0.5 X
      cue 1: 0.5–1.0 D
      cue 2: 1.0–1.5 X
    Verify exact frames:
      0–11  → X
      12–23 → D
      24–35 → X
    """
    fps = 24
    audio_duration = 1.5
    cues = [
        MouthCue(start=0.0, end=0.5, mouth_shape=MouthShape.X),
        MouthCue(start=0.5, end=1.0, mouth_shape=MouthShape.D),
        MouthCue(start=1.0, end=1.5, mouth_shape=MouthShape.X),
    ]

    total_frames = math.ceil(audio_duration * fps)
    assert total_frames == 36

    resolved_shapes = [
        resolve_frame_shape(frame_idx=k, fps=fps, cues=cues, audio_duration=audio_duration)
        for k in range(total_frames)
    ]

    # Frames 0..11 -> X
    for k in range(0, 12):
        assert resolved_shapes[k] == MouthShape.X, f"Frame {k} was {resolved_shapes[k]}, expected X"

    # Frames 12..23 -> D
    for k in range(12, 24):
        assert resolved_shapes[k] == MouthShape.D, f"Frame {k} was {resolved_shapes[k]}, expected D"

    # Frames 24..35 -> X
    for k in range(24, 36):
        assert resolved_shapes[k] == MouthShape.X, f"Frame {k} was {resolved_shapes[k]}, expected X"


def test_terminal_silence_resolves_to_x():
    fps = 24
    audio_duration = 1.0
    # Cues end at 0.8s; permitted terminal silence is 0.8s to 1.0s (<= 0.5s tolerance)
    cues = [
        MouthCue(start=0.0, end=0.8, mouth_shape=MouthShape.C),
    ]

    # Frames 0..19 (0.0 to 0.791s) -> C
    assert resolve_frame_shape(0, fps, cues, audio_duration) == MouthShape.C
    assert resolve_frame_shape(19, fps, cues, audio_duration) == MouthShape.C

    # Frames 20..23 (0.833s to 0.958s) fall into terminal silence -> X
    assert resolve_frame_shape(20, fps, cues, audio_duration) == MouthShape.X
    assert resolve_frame_shape(23, fps, cues, audio_duration) == MouthShape.X


def test_mid_timeline_gap_fails_fast():
    fps = 24
    audio_duration = 1.0
    # Gap between 0.4 and 0.6
    cues = [
        MouthCue(start=0.0, end=0.4, mouth_shape=MouthShape.A),
        MouthCue(start=0.6, end=1.0, mouth_shape=MouthShape.B),
    ]
    # Frame at index 12 corresponds to t = 12 / 24 = 0.5s (inside gap)
    with pytest.raises(LipSyncOutputInvalidError) as exc:
        resolve_frame_shape(12, fps, cues, audio_duration)
    assert "No mouth cue assigned" in str(exc.value)


def test_mouth_sprite_registry_jester():
    registry = MouthSpriteRegistry(character_id="JESTER_001_REF_MASTER")
    assert registry.character_key == "jester"
    for shape in MouthShape:
        sprite = registry.get_sprite(shape)
        assert sprite.size == (120, 80)
        assert sprite.mode == "RGBA"


def test_mouth_sprite_registry_incomplete_fails_fast(tmp_path: Path):
    char_dir = tmp_path / "custom_char"
    char_dir.mkdir()
    # Write only X, A, B; leave out C, D, E, F, G, H
    for s in ["X", "A", "B"]:
        img = Image.new("RGBA", (80, 45), (255, 0, 0, 255))
        img.save(char_dir / f"mouth_{s}.png")

    with pytest.raises(LipSyncMouthAssetIncompleteError) as exc:
        MouthSpriteRegistry(character_id="custom_char", sprites_base_dir=tmp_path)
    err = str(exc.value)
    assert "Missing mouth sprites for shapes:" in err
    assert "G" in err and "H" in err
    assert "custom_char" in err


def test_character_identity_mismatch_fails():
    with pytest.raises(LipSyncCharacterIncompatibleError) as exc:
        validate_character_compatibility(
            character_asset_metadata=None,
            character_id="JESTER_001_REF_MASTER",
            target_character_key="senior",
        )
    assert "mismatch" in str(exc.value)


def test_character_metadata_incompatible_fails():
    class DummyMetadata:
        face_visible = True
        mouth_unobstructed = False  # Obstructed!
        animation_compatible = True

    with pytest.raises(LipSyncCharacterIncompatibleError) as exc:
        validate_character_compatibility(
            character_asset_metadata=DummyMetadata(),
            character_id="JESTER_001_REF_MASTER",
            target_character_key="jester",
        )
    assert "mouth_unobstructed is False" in str(exc.value)


def test_short_frame_rendering_and_duration_verification(tmp_path: Path):
    """Fast short-frame test rendering a 1.0s video at 24fps and verifying duration invariants."""
    audio_path = tmp_path / "short_audio.wav"
    audio_duration = 1.0
    fps = 24

    with wave.open(str(audio_path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(16000)
        wf.writeframes(b"\x00\x00" * int(16000 * audio_duration))

    # Base character mock image (680x850 RGBA)
    base_img = Image.new("RGBA", (680, 850), (240, 190, 160, 255))
    registry = MouthSpriteRegistry(character_id="JESTER_001_REF_MASTER")
    compositor = DeterministicMouthCompositor(
        base_character_image=base_img,
        sprite_registry=registry,
        placement=JESTER_POC_MOUTH_PLACEMENT,
    )

    cues = [
        MouthCue(start=0.0, end=0.5, mouth_shape=MouthShape.X),
        MouthCue(start=0.5, end=0.9, mouth_shape=MouthShape.D),
    ]

    frames_dir = tmp_path / "frames"
    frame_paths, total_frames = compositor.render_frames(
        cues=cues,
        audio_duration=audio_duration,
        output_dir=frames_dir,
        fps=fps,
    )
    assert total_frames == 24
    assert len(frame_paths) == 24

    output_mp4 = tmp_path / "test_render.mp4"
    renderer = FFmpegLipSyncRenderer()
    rendered_path = renderer.render(
        frames_dir=frames_dir,
        audio_path=audio_path,
        authoritative_audio_duration=audio_duration,
        output_mp4_path=output_mp4,
        fps=fps,
    )
    assert rendered_path.is_file()
    assert rendered_path.stat().st_size > 0

    # Probe duration
    audio_dur, video_dur, container_dur = probe_stream_durations(rendered_path)
    if audio_dur is not None:
        assert abs(audio_dur - audio_duration) <= 0.100
    if video_dur is not None:
        assert video_dur >= (audio_duration - 1.0 / fps)


def test_service_end_to_end_integration(tmp_path: Path):
    """End-to-end integration test with LipSyncService and MockLipSyncProvider."""
    audio_path = tmp_path / "dialogue.wav"
    audio_duration = 1.2
    fps = 24

    with wave.open(str(audio_path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(16000)
        wf.writeframes(b"\x00\x00" * int(16000 * audio_duration))

    char_img_path = Path("assets/visual_library/approved/JESTER_001_REF_MASTER.png")
    out_mp4 = tmp_path / "jester_e2e.mp4"

    service = LipSyncService()
    mp4, result = service.process(
        character_asset_path=char_img_path,
        character_asset_id="JESTER_001_REF_MASTER",
        audio_source=audio_path,
        output_mp4_path=out_mp4,
        audio_duration=audio_duration,
        placement=JESTER_POC_MOUTH_PLACEMENT,
        fps=fps,
    )

    assert mp4.is_file()
    assert mp4.stat().st_size > 0
    assert result.audio_duration == audio_duration
    assert len(result.cues) > 0
    assert result.provenance.character_asset_id == "JESTER_001_REF_MASTER"
    assert len(result.provenance.source_audio_hash) == 64
