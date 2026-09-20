"""End-to-end integration test gate for Phase 7 Video Rendering.

Verifies the complete pipeline:
RenderPlan -> RenderPlanValidator -> FFmpegCompiler -> FFmpegExecutor -> OutputValidator -> MP4 Output.
"""
from pathlib import Path
import shutil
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
from video.rendering.models import RenderStatus
from video.rendering.service import VideoRenderingService


def _create_wav(path: Path, duration_s: float = 1.0):
    path.parent.mkdir(parents=True, exist_ok=True)
    framerate = 44100
    nframes = int(framerate * duration_s)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(framerate)
        wf.writeframes(b"\x00\x00" * nframes)


def _create_png(path: Path, color=(200, 50, 50, 255)):
    path.parent.mkdir(parents=True, exist_ok=True)
    img = Image.new("RGBA", (100, 100), color)
    img.save(path)


@pytest.fixture
def e2e_pipeline_fixture(tmp_path):
    # 1. Setup Library
    lib = VisualAssetLibrary(storage_dir=tmp_path / "lib")

    bg_path = tmp_path / "assets" / "bg.png"
    _create_png(bg_path, color=(50, 50, 100, 255))
    lib.register_asset(
        VisualAsset(
            asset_id="ENV_NEWSROOM_001",
            version="v1",
            asset_type=VisualAssetType.ENVIRONMENT,
            scope=AssetScope.REUSABLE,
            asset_path=bg_path,
            status=ApprovalStatus.APPROVED,
        )
    )

    char_path = tmp_path / "assets" / "jester.png"
    _create_png(char_path, color=(200, 100, 50, 255))
    lib.register_asset(
        VisualAsset(
            asset_id="JESTER_001_SMUG",
            version="v1",
            asset_type=VisualAssetType.CHARACTER_VARIATION,
            scope=AssetScope.REUSABLE,
            character_id="JESTER_001",
            expression="smug",
            asset_path=char_path,
            status=ApprovalStatus.APPROVED,
        )
    )

    # 2. Setup Audio
    audio1 = tmp_path / "audio" / "scene_001.wav"
    _create_wav(audio1, duration_s=1.0)
    audio2 = tmp_path / "audio" / "scene_002.wav"
    _create_wav(audio2, duration_s=1.0)

    manifest = AudioManifest(
        assets=[
            AudioAsset(
                scene_id="SCENE-001",
                speaker=VideoSpeaker.JESTER,
                text="Opening fact.",
                audio_path=audio1,
                duration=1.0,
                provider="mock",
                voice="jester",
            ),
            AudioAsset(
                scene_id="SCENE-002",
                speaker=VideoSpeaker.JESTER,
                text="Closing fact.",
                audio_path=audio2,
                duration=1.0,
                provider="mock",
                voice="jester",
            ),
        ],
        total_duration=2.0,
    )

    # 3. Setup Script
    script = JesterVideoScript(
        title="Integration Story",
        hook="Hook",
        target_duration=2.0,
        format=VideoFormat.STANDARD_7_BEAT,
        scenes=[
            VideoScene(
                scene_id="SCENE-001",
                target_duration=1.0,
                speaker=VideoSpeaker.JESTER,
                beat=VideoBeat.HOOK,
                dialogue="Opening fact.",
                visual="Newsroom background with Jester",
            ),
            VideoScene(
                scene_id="SCENE-002",
                target_duration=1.0,
                speaker=VideoSpeaker.JESTER,
                beat=VideoBeat.LEAD_FACT,
                dialogue="Closing fact.",
                visual="Newsroom background",
            ),
        ],
    )

    # 4. Setup Visual Plan
    req_bg = VisualRequirement(
        requirement_id="REQ_BG",
        planning_story_id="STORY_INT_001",
        scene_id="SCENE-001",
        source=VisualRequirementSource.STORY,
        asset_type=VisualAssetType.ENVIRONMENT,
        scope=AssetScope.REUSABLE,
    )
    req_char = VisualRequirement(
        requirement_id="REQ_CHAR",
        planning_story_id="STORY_INT_001",
        scene_id="SCENE-001",
        source=VisualRequirementSource.STORY,
        asset_type=VisualAssetType.CHARACTER_VARIATION,
        character_id="JESTER_001",
        expression="smug",
        scope=AssetScope.REUSABLE,
    )
    req_bg2 = VisualRequirement(
        requirement_id="REQ_BG_2",
        planning_story_id="STORY_INT_001",
        scene_id="SCENE-002",
        source=VisualRequirementSource.STORY,
        asset_type=VisualAssetType.ENVIRONMENT,
        scope=AssetScope.REUSABLE,
    )

    visual_plan = StoryVisualPlan(
        story_id="STORY_INT_001",
        scenes=[
            SceneVisualPlan(scene_id="SCENE-001", requirements=[req_bg, req_char]),
            SceneVisualPlan(scene_id="SCENE-002", requirements=[req_bg2]),
        ],
    )

    return {
        "lib": lib,
        "manifest": manifest,
        "script": script,
        "visual_plan": visual_plan,
        "tmp_path": tmp_path,
    }


def test_e2e_contract_assembly_and_validation(e2e_pipeline_fixture):
    """Verifies that the entire upstream chain compiles and validates into an executable plan without FFmpeg."""
    builder = RenderPlanBuilder()
    plan = builder.build(
        script=e2e_pipeline_fixture["script"],
        audio_manifest=e2e_pipeline_fixture["manifest"],
        story_visual_plan=e2e_pipeline_fixture["visual_plan"],
        visual_library=e2e_pipeline_fixture["lib"],
    )

    service = VideoRenderingService(visual_library=e2e_pipeline_fixture["lib"])
    val_res = service.validator.validate(plan)
    assert val_res.valid is True
    assert len(val_res.errors) == 0

    # Ensure compiler compiles cleanly
    cmd = service.compiler.compile(plan, output_path=e2e_pipeline_fixture["tmp_path"] / "out.mp4")
    assert len(cmd.argv) > 10
    assert "-filter_complex" in cmd.argv
    assert cmd.estimated_duration_ms == 2000


@pytest.mark.skipif(
    shutil.which("ffmpeg") is None or shutil.which("ffprobe") is None,
    reason="ffmpeg and/or ffprobe binary not found in system PATH",
)
def test_e2e_real_ffmpeg_rendering_gate(e2e_pipeline_fixture):
    """The integration gate: proves contract -> compiler -> real ffmpeg executor -> ffprobe validation."""
    builder = RenderPlanBuilder()
    plan = builder.build(
        script=e2e_pipeline_fixture["script"],
        audio_manifest=e2e_pipeline_fixture["manifest"],
        story_visual_plan=e2e_pipeline_fixture["visual_plan"],
        visual_library=e2e_pipeline_fixture["lib"],
    )

    service = VideoRenderingService(visual_library=e2e_pipeline_fixture["lib"])
    out_file = e2e_pipeline_fixture["tmp_path"] / "rendered_output.mp4"

    result = service.render(plan, output_path=out_file)

    assert result.status == RenderStatus.SUCCESS, f"Rendering failed: {result.error_message}"
    assert result.output_path.is_file()
    assert result.output_path.stat().st_size > 1024
    assert result.duration_ms is not None
    assert abs(result.duration_ms - 2000) <= 250
