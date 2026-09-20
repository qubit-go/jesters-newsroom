"""Unit tests for RenderPlanBuilder."""
from pathlib import Path
import wave
import pytest
from PIL import Image

from newsroom.models import (
    JesterVideoScript,
    VideoBeat,
    VideoFormat,
    VideoScene,
    VideoSpeaker,
)
from video.audio.models import AudioAsset, AudioManifest
from video.visuals.library import VisualAssetLibrary
from video.visuals.models import (
    ApprovalStatus,
    AssetScope,
    VisualAsset,
    VisualAssetType,
)
from video.visuals.planner_models import (
    SceneVisualPlan,
    StoryVisualPlan,
    VisualRequirement,
    VisualRequirementPriority,
    VisualRequirementSource,
)
from video.rendering.builder import RenderPlanBuilder
from video.rendering.models import FitMode, LayerRole


def _write_dummy_wav(path: Path, duration_s: float = 2.0):
    path.parent.mkdir(parents=True, exist_ok=True)
    framerate = 44100
    nframes = int(framerate * duration_s)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(framerate)
        wf.writeframes(b"\x00\x00" * nframes)


def _write_dummy_png(path: Path):
    path.parent.mkdir(parents=True, exist_ok=True)
    img = Image.new("RGBA", (100, 100), (255, 0, 0, 255))
    img.save(path)


@pytest.fixture
def test_setup(tmp_path):
    # 1. Setup Library & seed test assets
    lib_dir = tmp_path / "library"
    lib = VisualAssetLibrary(storage_dir=lib_dir)

    bg_path = tmp_path / "assets" / "newsroom_bg.png"
    _write_dummy_png(bg_path)
    bg_asset = VisualAsset(
        asset_id="ENV_NEWSROOM_001",
        version="v1",
        asset_type=VisualAssetType.ENVIRONMENT,
        scope=AssetScope.REUSABLE,
        asset_path=bg_path,
        status=ApprovalStatus.APPROVED,
    )
    lib.register_asset(bg_asset)

    jester_path = tmp_path / "assets" / "jester_smug.png"
    _write_dummy_png(jester_path)
    jester_asset = VisualAsset(
        asset_id="JESTER_001_EXPR_SMUG",
        version="v1",
        asset_type=VisualAssetType.CHARACTER_VARIATION,
        scope=AssetScope.REUSABLE,
        character_id="JESTER_001",
        expression="smug",
        asset_path=jester_path,
        status=ApprovalStatus.APPROVED,
    )
    lib.register_asset(jester_asset)

    # 2. Setup Audio
    audio_path = tmp_path / "audio" / "scene_001.wav"
    _write_dummy_wav(audio_path, duration_s=3.5)
    audio_asset = AudioAsset(
        scene_id="SCENE-001",
        speaker=VideoSpeaker.JESTER,
        text="Hello world!",
        audio_path=audio_path,
        duration=3.5,
        provider="mock",
        voice="jester_voice",
    )
    manifest = AudioManifest(assets=[audio_asset], total_duration=3.5)

    # 3. Setup Script
    script = JesterVideoScript(
        title="Test Story",
        hook="Opening hook",
        target_duration=3.5,
        format=VideoFormat.STANDARD_7_BEAT,
        scenes=[
            VideoScene(
                scene_id="SCENE-001",
                target_duration=3.5,
                speaker=VideoSpeaker.JESTER,
                beat=VideoBeat.HOOK,
                dialogue="Hello world!",
                visual="Newsroom background with Jester",
            )
        ],
    )

    # 4. Setup StoryVisualPlan
    req_bg = VisualRequirement(
        requirement_id="REQ_BG_01",
        planning_story_id="STORY_TEST",
        scene_id="SCENE-001",
        source=VisualRequirementSource.STORY,
        priority=VisualRequirementPriority.REQUIRED,
        asset_type=VisualAssetType.ENVIRONMENT,
        scope=AssetScope.REUSABLE,
    )
    req_char = VisualRequirement(
        requirement_id="REQ_CHAR_01",
        planning_story_id="STORY_TEST",
        scene_id="SCENE-001",
        source=VisualRequirementSource.STORY,
        priority=VisualRequirementPriority.REQUIRED,
        asset_type=VisualAssetType.CHARACTER_VARIATION,
        character_id="JESTER_001",
        expression="smug",
        scope=AssetScope.REUSABLE,
    )
    visual_plan = StoryVisualPlan(
        story_id="STORY_TEST",
        scenes=[
            SceneVisualPlan(
                scene_id="SCENE-001",
                requirements=[req_bg, req_char],
            )
        ],
    )

    return {
        "lib": lib,
        "manifest": manifest,
        "script": script,
        "visual_plan": visual_plan,
        "tmp_path": tmp_path,
    }


def test_builder_successful_assembly(test_setup):
    builder = RenderPlanBuilder()
    plan = builder.build(
        script=test_setup["script"],
        audio_manifest=test_setup["manifest"],
        story_visual_plan=test_setup["visual_plan"],
        visual_library=test_setup["lib"],
    )

    assert plan.story_id == "STORY_TEST"
    assert len(plan.timeline.scenes) == 1
    scene = plan.timeline.scenes[0]
    assert scene.scene_id == "SCENE-001"
    assert scene.duration_ms == 3500  # exact 3.5s -> 3500ms
    assert scene.speech_audio.duration_ms == 3500
    assert scene.speech_audio.start_offset_ms == 0

    # Verify layers
    sorted_layers = scene.sorted_layers
    assert len(sorted_layers) == 2
    bg_layer = sorted_layers[0]
    assert bg_layer.role == LayerRole.BACKGROUND
    assert bg_layer.fit_mode == FitMode.COVER
    assert bg_layer.z_index == 0

    char_layer = sorted_layers[1]
    assert char_layer.role == LayerRole.CHARACTER
    assert char_layer.fit_mode == FitMode.NONE
    assert char_layer.z_index == 10

    # Verify plan ID determinism
    plan_2 = builder.build(
        script=test_setup["script"],
        audio_manifest=test_setup["manifest"],
        story_visual_plan=test_setup["visual_plan"],
        visual_library=test_setup["lib"],
    )
    assert plan.plan_id == plan_2.plan_id


def test_builder_missing_speech_audio_fails(test_setup):
    empty_manifest = AudioManifest(assets=[], total_duration=0.0)
    builder = RenderPlanBuilder()
    with pytest.raises(ValueError, match="Missing speech audio for scene 'SCENE-001'"):
        builder.build(
            script=test_setup["script"],
            audio_manifest=empty_manifest,
            story_visual_plan=test_setup["visual_plan"],
            visual_library=test_setup["lib"],
        )


def test_builder_unresolved_asset_requirement_fails(test_setup):
    # Add an unseeded requirement
    unresolved_req = VisualRequirement(
        requirement_id="REQ_UNKNOWN_01",
        planning_story_id="STORY_TEST",
        scene_id="SCENE-001",
        source=VisualRequirementSource.STORY,
        asset_type=VisualAssetType.PROP,
        scope=AssetScope.REUSABLE,
    )
    bad_plan = StoryVisualPlan(
        story_id="STORY_TEST",
        scenes=[
            SceneVisualPlan(
                scene_id="SCENE-001",
                requirements=[unresolved_req],
            )
        ],
    )
    builder = RenderPlanBuilder()
    with pytest.raises(ValueError, match="Unresolved visual asset for requirement 'REQ_UNKNOWN_01'"):
        builder.build(
            script=test_setup["script"],
            audio_manifest=test_setup["manifest"],
            story_visual_plan=bad_plan,
            visual_library=test_setup["lib"],
        )
