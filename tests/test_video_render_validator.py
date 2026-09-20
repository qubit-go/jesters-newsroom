"""Unit tests for RenderPlanValidator."""
from pathlib import Path
import wave
import pytest
from PIL import Image

from video.visuals.library import VisualAssetLibrary
from video.visuals.models import (
    ApprovalStatus,
    AssetScope,
    VisualAsset,
    VisualAssetType,
)
from video.rendering.models import (
    AnchorPoint,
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
from video.rendering.validator import RenderPlanValidator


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
    img = Image.new("RGBA", (100, 100), (0, 255, 0, 255))
    img.save(path)


@pytest.fixture
def valid_plan_fixture(tmp_path):
    img_path = tmp_path / "bg.png"
    _write_dummy_png(img_path)

    wav_path = tmp_path / "speech.wav"
    _write_dummy_wav(wav_path, duration_s=3.0)

    asset_ref = RenderAssetReference(
        asset_id="ENV_001",
        version="v1",
        asset_type=VisualAssetType.ENVIRONMENT,
        file_path=img_path,
    )
    layer = RenderLayer(
        layer_id="LAYER_00",
        z_index=0,
        role=LayerRole.BACKGROUND,
        fit_mode=FitMode.COVER,
        asset=asset_ref,
    )
    speech = RenderAudioClip(
        clip_id="speech_01",
        audio_path=wav_path,
        start_offset_ms=0,
        duration_ms=3000,
    )
    scene = RenderScene(
        scene_id="SCENE-001",
        sequence_index=0,
        duration_ms=3000,
        layers=[layer],
        speech_audio=speech,
    )
    timeline = RenderTimeline.from_scenes([scene])
    output = RenderOutputSpec(width=1080, height=1920, fps=30)
    plan_id = RenderPlan.compute_plan_id("STORY_001", output, timeline)
    plan = RenderPlan(
        plan_id=plan_id,
        story_id="STORY_001",
        output=output,
        timeline=timeline,
    )
    return {
        "plan": plan,
        "img_path": img_path,
        "wav_path": wav_path,
        "tmp_path": tmp_path,
    }


def test_validator_valid_plan(valid_plan_fixture):
    validator = RenderPlanValidator()
    result = validator.validate(valid_plan_fixture["plan"])
    assert result.valid is True
    assert len(result.errors) == 0


def test_validator_missing_asset_file(valid_plan_fixture):
    # Remove image file
    valid_plan_fixture["img_path"].unlink()

    validator = RenderPlanValidator()
    result = validator.validate(valid_plan_fixture["plan"])
    assert result.valid is False
    assert any(i.code == "ERR_ASSET_FILE_NOT_FOUND" for i in result.errors)


def test_validator_missing_audio_file(valid_plan_fixture):
    # Remove audio file
    valid_plan_fixture["wav_path"].unlink()

    validator = RenderPlanValidator()
    result = validator.validate(valid_plan_fixture["plan"])
    assert result.valid is False
    assert any(i.code == "ERR_AUDIO_FILE_NOT_FOUND" for i in result.errors)


def test_validator_invalid_wav_header(valid_plan_fixture):
    # Overwrite wav with corrupt bytes
    with open(valid_plan_fixture["wav_path"], "wb") as f:
        f.write(b"NOT_A_WAV_HEADER_1234567890123456789012345678901234567890")

    validator = RenderPlanValidator()
    result = validator.validate(valid_plan_fixture["plan"])
    assert result.valid is False
    assert any(i.code == "ERR_AUDIO_INVALID_WAV_HEADER" for i in result.errors)


def test_validator_asset_not_in_library(valid_plan_fixture, tmp_path):
    # Setup an empty library
    empty_lib = VisualAssetLibrary(storage_dir=tmp_path / "lib")
    validator = RenderPlanValidator(visual_library=empty_lib)

    result = validator.validate(valid_plan_fixture["plan"])
    assert result.valid is False
    assert any(i.code == "ERR_ASSET_NOT_IN_LIBRARY" for i in result.errors)
