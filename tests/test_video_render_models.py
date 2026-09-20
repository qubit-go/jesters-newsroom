"""Unit tests for Phase 7 Video Rendering models, contracts, and layout policy."""
from pathlib import Path
import pytest
from pydantic import ValidationError

from video.visuals.models import VisualAssetType, VisualMotion
from video.rendering.models import (
    AnchorPoint,
    AudioDuckingPolicy,
    AudioTrackType,
    FitMode,
    LayerRole,
    LayerTiming,
    LayerTransform,
    Position2D,
    RenderAssetReference,
    RenderAudioClip,
    RenderAudioTrack,
    RenderOutputSpec,
    RenderPlan,
    RenderScene,
    RenderTimeline,
    RenderTransition,
    Scale2D,
    TransitionType,
    build_canonical_payload,
)
from video.rendering.layout_policy import DEFAULT_SCENE_LAYOUT_POLICY


def create_test_asset(asset_id: str = "TEST_ASSET_001", asset_type: VisualAssetType = VisualAssetType.ENVIRONMENT) -> RenderAssetReference:
    return RenderAssetReference(
        asset_id=asset_id,
        version="v1",
        asset_type=asset_type,
        file_path=Path(f"/tmp/assets/{asset_id}.png"),
    )


def create_test_speech(clip_id: str = "speech_001", duration_ms: int = 4000) -> RenderAudioClip:
    return RenderAudioClip(
        clip_id=clip_id,
        audio_path=Path(f"/tmp/audio/{clip_id}.wav"),
        start_offset_ms=0,
        duration_ms=duration_ms,
        volume=1.0,
    )


def test_output_spec_even_dimensions():
    spec = RenderOutputSpec(width=1080, height=1920, fps=30)
    assert spec.width == 1080
    assert spec.height == 1920

    with pytest.raises(ValidationError, match="Output dimensions must be even"):
        RenderOutputSpec(width=1081, height=1920)

    with pytest.raises(ValidationError, match="Output dimensions must be even"):
        RenderOutputSpec(width=1080, height=1921)


def test_output_spec_frozen():
    spec = RenderOutputSpec()
    with pytest.raises(ValidationError):
        spec.width = 720


def test_layer_timing_validation():
    timing = LayerTiming(start_offset_ms=0, end_offset_ms=3000)
    assert timing.start_offset_ms == 0
    assert timing.end_offset_ms == 3000

    # Negative start offset
    with pytest.raises(ValidationError):
        LayerTiming(start_offset_ms=-10)

    # end_offset <= start_offset
    with pytest.raises(ValidationError, match="must be > start_offset_ms"):
        LayerTiming(start_offset_ms=2000, end_offset_ms=2000)

    with pytest.raises(ValidationError, match="must be > start_offset_ms"):
        LayerTiming(start_offset_ms=2000, end_offset_ms=1000)


def test_transition_validation():
    cut = RenderTransition(transition_type=TransitionType.CUT, duration_ms=0)
    assert cut.duration_ms == 0

    # CUT cannot have duration > 0
    with pytest.raises(ValidationError, match="CUT transitions must have duration_ms = 0"):
        RenderTransition(transition_type=TransitionType.CUT, duration_ms=500)

    # Non-CUT requires duration > 0
    with pytest.raises(ValidationError, match="transitions must have duration_ms > 0"):
        RenderTransition(transition_type=TransitionType.CROSSFADE, duration_ms=0)


def test_scene_speech_audio_mandatory_and_exact():
    speech = create_test_speech("speech_001", duration_ms=4500)

    # Valid scene: speech start is 0, duration matches exactly
    scene = RenderScene(
        scene_id="SCENE-001",
        sequence_index=0,
        duration_ms=4500,
        speech_audio=speech,
    )
    assert scene.duration_ms == 4500
    assert scene.speech_audio.duration_ms == 4500

    # Mismatched duration
    with pytest.raises(ValidationError, match="must exactly match speech_audio.duration_ms"):
        RenderScene(
            scene_id="SCENE-001",
            sequence_index=0,
            duration_ms=5000,
            speech_audio=speech,
        )

    # Non-zero speech start offset
    speech_offset = RenderAudioClip(
        clip_id="speech_bad",
        audio_path=Path("/tmp/speech.wav"),
        start_offset_ms=500,
        duration_ms=4500,
    )
    with pytest.raises(ValidationError, match="speech_audio.start_offset_ms must be 0"):
        RenderScene(
            scene_id="SCENE-001",
            sequence_index=0,
            duration_ms=4500,
            speech_audio=speech_offset,
        )


def test_scene_transition_bounds():
    speech = create_test_speech("speech_001", duration_ms=2000)
    # Transition >= scene duration fails on RenderScene
    trans = RenderTransition(transition_type=TransitionType.CROSSFADE, duration_ms=2000)
    with pytest.raises(ValidationError, match="strictly less than outgoing scene duration"):
        RenderScene(
            scene_id="SCENE-001",
            sequence_index=0,
            duration_ms=2000,
            speech_audio=speech,
            transition_out=trans,
        )


def test_scene_layer_timing_bounds():
    speech = create_test_speech("speech_001", duration_ms=3000)
    from video.rendering.models import RenderLayer

    bad_layer = RenderLayer(
        layer_id="LAYER_01",
        z_index=10,
        role=LayerRole.CHARACTER,
        asset=create_test_asset("JESTER_001", VisualAssetType.CHARACTER_VARIATION),
        timing=LayerTiming(start_offset_ms=0, end_offset_ms=3500),
    )
    with pytest.raises(ValidationError, match="exceeds scene duration"):
        RenderScene(
            scene_id="SCENE-001",
            sequence_index=0,
            duration_ms=3000,
            speech_audio=speech,
            layers=[bad_layer],
        )


def test_deterministic_layer_sorting():
    from video.rendering.models import RenderLayer
    speech = create_test_speech("speech_001", duration_ms=3000)

    l1 = RenderLayer(
        layer_id="CARD_01",
        z_index=30,
        role=LayerRole.CARD,
        asset=create_test_asset("CARD_001", VisualAssetType.CARD),
    )
    l2 = RenderLayer(
        layer_id="BG_01",
        z_index=0,
        role=LayerRole.BACKGROUND,
        fit_mode=FitMode.COVER,
        asset=create_test_asset("ENV_001", VisualAssetType.ENVIRONMENT),
    )
    l3 = RenderLayer(
        layer_id="PROP_B",
        z_index=20,
        role=LayerRole.PROP,
        asset=create_test_asset("PROP_002", VisualAssetType.PROP),
    )
    l4 = RenderLayer(
        layer_id="PROP_A",
        z_index=20,
        role=LayerRole.PROP,
        asset=create_test_asset("PROP_001", VisualAssetType.PROP),
    )

    scene = RenderScene(
        scene_id="SCENE-001",
        sequence_index=0,
        duration_ms=3000,
        speech_audio=speech,
        layers=[l1, l2, l3, l4],
    )

    sorted_layers = scene.sorted_layers
    assert [l.layer_id for l in sorted_layers] == ["BG_01", "PROP_A", "PROP_B", "CARD_01"]


def test_timeline_transition_bounds_and_intervals():
    s1_speech = create_test_speech("s1", 4000)
    s2_speech = create_test_speech("s2", 5000)

    s1 = RenderScene(
        scene_id="SCENE-001",
        sequence_index=0,
        duration_ms=4000,
        speech_audio=s1_speech,
        transition_out=RenderTransition(transition_type=TransitionType.CROSSFADE, duration_ms=1000),
    )
    s2 = RenderScene(
        scene_id="SCENE-002",
        sequence_index=1,
        duration_ms=5000,
        speech_audio=s2_speech,
    )

    timeline = RenderTimeline.from_scenes([s1, s2])
    # 4000 + 5000 - 1000 = 8000 ms
    assert timeline.total_duration_ms == 8000

    intervals = timeline.get_scene_intervals()
    assert len(intervals) == 2
    assert intervals[0].start_ms == 0
    assert intervals[0].end_ms == 4000
    assert intervals[1].start_ms == 3000  # 4000 - 1000
    assert intervals[1].end_ms == 8000

    # Transition exceeds incoming scene duration fails
    s2_short_speech = create_test_speech("s2_short", 800)
    s2_short = RenderScene(
        scene_id="SCENE-002",
        sequence_index=1,
        duration_ms=800,
        speech_audio=s2_short_speech,
    )
    with pytest.raises(ValueError, match="exceeds or equals incoming scene"):
        RenderTimeline.from_scenes([s1, s2_short])


def test_audio_ducking_policy_and_track():
    ducking = AudioDuckingPolicy(
        enabled=True,
        ducked_volume=0.08,
        attack_ms=150,
        release_ms=400,
    )
    assert ducking.ducked_volume == 0.08
    assert not hasattr(ducking, "threshold_db")

    track = RenderAudioTrack(
        track_id="BGM_01",
        audio_path=Path("/tmp/music.mp3"),
        volume=0.2,
        ducking=ducking,
    )
    assert track.track_id == "BGM_01"
    assert track.ducking.attack_ms == 150


def test_canonical_payload_and_plan_id_determinism():
    s1_speech = create_test_speech("s1", 3000)
    scene1 = RenderScene(
        scene_id="SCENE-001",
        sequence_index=0,
        duration_ms=3000,
        speech_audio=s1_speech,
    )
    timeline = RenderTimeline.from_scenes([scene1])
    output = RenderOutputSpec(width=1080, height=1920, fps=30)

    # Two plans with identical inputs
    plan_id_1 = RenderPlan.compute_plan_id("STORY_001", output, timeline)
    plan_id_2 = RenderPlan.compute_plan_id("STORY_001", output, timeline)
    assert plan_id_1 == plan_id_2
    assert plan_id_1.startswith("PLAN_STORY_001_")

    # Modifying output spec changes plan_id
    output_60fps = RenderOutputSpec(width=1080, height=1920, fps=60)
    plan_id_60fps = RenderPlan.compute_plan_id("STORY_001", output_60fps, timeline)
    assert plan_id_60fps != plan_id_1

    # Modifying host file_path does NOT change plan_id
    s1_alt_speech = RenderAudioClip(
        clip_id="s1",
        audio_path=Path("/different/host/path/s1.wav"),
        start_offset_ms=0,
        duration_ms=3000,
        volume=1.0,
    )
    scene1_alt = RenderScene(
        scene_id="SCENE-001",
        sequence_index=0,
        duration_ms=3000,
        speech_audio=s1_alt_speech,
    )
    timeline_alt = RenderTimeline.from_scenes([scene1_alt])
    plan_id_alt_path = RenderPlan.compute_plan_id("STORY_001", output, timeline_alt)
    assert plan_id_alt_path == plan_id_1


def test_layout_policy_defaults():
    # BACKGROUND -> COVER
    bg_def = DEFAULT_SCENE_LAYOUT_POLICY.get_role_defaults(LayerRole.BACKGROUND)
    assert bg_def.default_fit_mode == FitMode.COVER
    assert bg_def.default_z_index == 0

    # CHARACTER -> NONE
    char_def = DEFAULT_SCENE_LAYOUT_POLICY.get_role_defaults(LayerRole.CHARACTER)
    assert char_def.default_fit_mode == FitMode.NONE
    assert char_def.default_z_index == 10
    assert char_def.default_transform.anchor == AnchorPoint.BOTTOM_CENTER

    # Two-shot desk left / right
    left_def = DEFAULT_SCENE_LAYOUT_POLICY.get_role_defaults(LayerRole.CHARACTER, character_slot="left")
    assert left_def.default_transform.position.x == 0.32
    right_def = DEFAULT_SCENE_LAYOUT_POLICY.get_role_defaults(LayerRole.CHARACTER, character_slot="right")
    assert right_def.default_transform.position.x == 0.68

    # CARD -> NONE, z_index=30
    card_def = DEFAULT_SCENE_LAYOUT_POLICY.get_role_defaults(LayerRole.CARD)
    assert card_def.default_fit_mode == FitMode.NONE
    assert card_def.default_z_index == 30
