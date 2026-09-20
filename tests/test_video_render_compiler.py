"""Unit tests for FFmpegCompiler."""
from pathlib import Path
import pytest

from video.visuals.models import VisualAssetType, VisualMotion
from video.rendering.compiler import FFmpegCompiler, UnsupportedTransitionError
from video.rendering.models import (
    AnchorPoint,
    AudioDuckingPolicy,
    FitMode,
    LayerRole,
    LayerTiming,
    LayerTransform,
    Position2D,
    RenderAssetReference,
    RenderAudioClip,
    RenderAudioTrack,
    RenderLayer,
    RenderOutputSpec,
    RenderPlan,
    RenderScene,
    RenderTimeline,
    RenderTransition,
    Scale2D,
    TransitionType,
)


def create_two_scene_plan() -> RenderPlan:
    bg_asset = RenderAssetReference(
        asset_id="ENV_NEWSROOM_001",
        version="v1",
        asset_type=VisualAssetType.ENVIRONMENT,
        file_path=Path("/tmp/assets/bg.png"),
    )
    char_asset = RenderAssetReference(
        asset_id="JESTER_001_SMUG",
        version="v1",
        asset_type=VisualAssetType.CHARACTER_VARIATION,
        file_path=Path("/tmp/assets/jester.png"),
        character_id="JESTER_001",
    )

    l0 = RenderLayer(
        layer_id="SCENE_001_L0",
        z_index=0,
        role=LayerRole.BACKGROUND,
        fit_mode=FitMode.COVER,
        asset=bg_asset,
    )
    l1 = RenderLayer(
        layer_id="SCENE_001_L1",
        z_index=10,
        role=LayerRole.CHARACTER,
        fit_mode=FitMode.NONE,
        asset=char_asset,
        transform=LayerTransform(
            position=Position2D(x=0.35, y=0.65),
            scale=Scale2D(x=1.2, y=1.2),
            opacity=0.9,
            anchor=AnchorPoint.BOTTOM_CENTER,
        ),
        timing=LayerTiming(start_offset_ms=500, end_offset_ms=3500),
    )

    s1 = RenderScene(
        scene_id="SCENE-001",
        sequence_index=0,
        duration_ms=4000,
        layers=[l0, l1],
        speech_audio=RenderAudioClip(
            clip_id="speech_001",
            audio_path=Path("/tmp/audio/s1.wav"),
            start_offset_ms=0,
            duration_ms=4000,
        ),
    )

    s2 = RenderScene(
        scene_id="SCENE-002",
        sequence_index=1,
        duration_ms=3000,
        layers=[l0],
        speech_audio=RenderAudioClip(
            clip_id="speech_002",
            audio_path=Path("/tmp/audio/s2.wav"),
            start_offset_ms=0,
            duration_ms=3000,
        ),
    )

    timeline = RenderTimeline.from_scenes([s1, s2])
    output = RenderOutputSpec(width=1080, height=1920, fps=30)
    plan_id = RenderPlan.compute_plan_id("STORY_001", output, timeline)

    return RenderPlan(
        plan_id=plan_id,
        story_id="STORY_001",
        output=output,
        timeline=timeline,
    )


def test_compiler_determinism():
    plan = create_two_scene_plan()
    compiler = FFmpegCompiler()
    out_path = Path("/tmp/output.mp4")

    # Run compile 10 times; ensure identical argv and filter graph
    results = [compiler.compile(plan, out_path) for _ in range(10)]
    first_cmd = results[0]

    for res in results[1:]:
        assert res.argv == first_cmd.argv
        assert res.filter_graph == first_cmd.filter_graph
        assert res.input_files == first_cmd.input_files


def test_compiler_argv_safety_and_structure():
    plan = create_two_scene_plan()
    compiler = FFmpegCompiler()
    out_path = Path("/tmp/video with spaces.mp4")

    cmd = compiler.compile(plan, out_path)

    # argv starts with ffmpeg -y
    assert cmd.argv[0] == "ffmpeg"
    assert cmd.argv[1] == "-y"

    # output path is exact last argument
    assert cmd.argv[-1] == str(out_path)

    # -filter_complex is an individual flag followed by string argument
    fc_idx = cmd.argv.index("-filter_complex")
    assert fc_idx != -1
    filter_graph = cmd.argv[fc_idx + 1]
    assert filter_graph == cmd.filter_graph

    # Verify layer 1 scaling and positioning in filter graph
    assert "scale=iw*1.200:ih*1.200" in filter_graph
    assert "colorchannelmixer=aa=0.900" in filter_graph
    assert "between(t,0.500,3.500)" in filter_graph
    assert "concat=n=2:v=1:a=0[v_concat]" in filter_graph
    assert "concat=n=2:v=0:a=1[speech_concat]" in filter_graph


def test_compiler_with_ducking_bgm():
    plan = create_two_scene_plan()
    bgm = RenderAudioTrack(
        track_id="BGM_01",
        audio_path=Path("/tmp/audio/music.mp3"),
        volume=0.20,
        ducking=AudioDuckingPolicy(
            enabled=True,
            ducked_volume=0.06,
            attack_ms=200,
            release_ms=500,
        ),
    )
    plan_with_bgm = plan.model_copy(update={"global_audio": [bgm]})

    compiler = FFmpegCompiler()
    cmd = compiler.compile(plan_with_bgm, Path("/tmp/output.mp4"))

    # Assert ducking volume is in filter graph
    assert "volume=0.060[bgm_ducked]" in cmd.filter_graph
    assert "amix=inputs=2:duration=first" in cmd.filter_graph


def test_compiler_unsupported_transition_error():
    plan = create_two_scene_plan()
    # Inject crossfade
    s1_crossfade = plan.timeline.scenes[0].model_copy(
        update={
            "transition_out": RenderTransition(
                transition_type=TransitionType.CROSSFADE,
                duration_ms=500,
            )
        }
    )
    timeline_crossfade = RenderTimeline.from_scenes([s1_crossfade, plan.timeline.scenes[1]])
    plan_crossfade = plan.model_copy(update={"timeline": timeline_crossfade})

    compiler = FFmpegCompiler()
    with pytest.raises(UnsupportedTransitionError, match="not yet supported in POC compilation"):
        compiler.compile(plan_crossfade, Path("/tmp/output.mp4"))
