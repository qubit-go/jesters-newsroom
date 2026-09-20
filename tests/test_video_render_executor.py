"""Unit tests for FFmpegExecutor and VideoRenderingService."""
from pathlib import Path
import subprocess
from unittest.mock import MagicMock, patch
import pytest

from video.rendering.executor import FFmpegExecutor
from video.rendering.models import (
    CompiledFFmpegCommand,
    RenderAssetReference,
    RenderAudioClip,
    RenderLayer,
    RenderOutputSpec,
    RenderPlan,
    RenderResult,
    RenderScene,
    RenderStatus,
    RenderTimeline,
)
from video.rendering.probe import OutputProbeResult, OutputValidator
from video.rendering.service import VideoRenderingService
from video.rendering.validator import RenderValidationResult
from video.visuals.models import VisualAssetType


@pytest.fixture
def dummy_command(tmp_path):
    out_file = tmp_path / "dummy_out.mp4"
    return CompiledFFmpegCommand(
        command_id="CMD_001",
        plan_id="PLAN_001",
        argv=["ffmpeg", "-y", "-i", "input.png", str(out_file)],
        input_files=[Path("input.png")],
        filter_graph="",
        output_path=out_file,
        estimated_duration_ms=2000,
    )


def test_executor_successful_run(dummy_command):
    # Mock subprocess.run creating the output file and exiting with code 0
    def fake_subprocess_run(argv, **kwargs):
        dummy_command.output_path.write_bytes(b"fake_mp4_bytes")
        mock_proc = MagicMock()
        mock_proc.returncode = 0
        mock_proc.stdout = "ffmpeg output"
        mock_proc.stderr = ""
        return mock_proc

    executor = FFmpegExecutor()
    with patch("subprocess.run", side_effect=fake_subprocess_run):
        res = executor.execute(dummy_command)

    assert res.success is True
    assert res.exit_code == 0
    assert res.output_path == dummy_command.output_path


def test_executor_process_error(dummy_command):
    def fake_subprocess_run(argv, **kwargs):
        mock_proc = MagicMock()
        mock_proc.returncode = 1
        mock_proc.stdout = ""
        mock_proc.stderr = "Error: invalid filter syntax"
        return mock_proc

    executor = FFmpegExecutor()
    with patch("subprocess.run", side_effect=fake_subprocess_run):
        res = executor.execute(dummy_command)

    assert res.success is False
    assert res.exit_code == 1
    assert "FFmpeg failed with exit code 1" in res.error_message


def test_executor_timeout_handling(dummy_command):
    def fake_subprocess_run(argv, **kwargs):
        raise subprocess.TimeoutExpired(cmd=argv, timeout=10)

    executor = FFmpegExecutor()
    with patch("subprocess.run", side_effect=fake_subprocess_run):
        res = executor.execute(dummy_command, timeout_seconds=10)

    assert res.success is False
    assert res.exit_code == -1
    assert "timed out after 10s" in res.error_message


def test_executor_binary_not_found(dummy_command):
    def fake_subprocess_run(argv, **kwargs):
        raise FileNotFoundError()

    executor = FFmpegExecutor()
    with patch("subprocess.run", side_effect=fake_subprocess_run):
        res = executor.execute(dummy_command)

    assert res.success is False
    assert "not found" in res.error_message


def test_rendering_service_validation_failure(tmp_path):
    # Construct a plan pointing to non-existent files
    asset_ref = RenderAssetReference(
        asset_id="ENV_001",
        version="v1",
        asset_type=VisualAssetType.ENVIRONMENT,
        file_path=tmp_path / "non_existent.png",
    )
    layer = RenderLayer(
        layer_id="L0",
        z_index=0,
        role="background",
        asset=asset_ref,
    )
    speech = RenderAudioClip(
        clip_id="sp01",
        audio_path=tmp_path / "non_existent.wav",
        start_offset_ms=0,
        duration_ms=2000,
    )
    scene = RenderScene(
        scene_id="SCENE-001",
        sequence_index=0,
        duration_ms=2000,
        layers=[layer],
        speech_audio=speech,
    )
    timeline = RenderTimeline.from_scenes([scene])
    output = RenderOutputSpec()
    plan_id = RenderPlan.compute_plan_id("STORY_001", output, timeline)
    plan = RenderPlan(plan_id=plan_id, story_id="STORY_001", timeline=timeline)

    service = VideoRenderingService()
    result = service.render(plan, output_path=tmp_path / "out.mp4")

    assert result.status == RenderStatus.FAILED_VALIDATION
    assert "Pre-flight validation failed" in result.error_message


def test_rendering_service_success_flow(tmp_path):
    mock_validator = MagicMock()
    mock_validator.validate.return_value = RenderValidationResult(valid=True, issues=[])

    mock_compiler = MagicMock()
    mock_command = CompiledFFmpegCommand(
        command_id="CMD_001",
        plan_id="PLAN_001",
        argv=["ffmpeg"],
        filter_graph="",
        output_path=tmp_path / "out.mp4",
        estimated_duration_ms=3000,
    )
    mock_compiler.compile.return_value = mock_command

    mock_executor = MagicMock()
    mock_executor.execute.return_value = MagicMock(
        success=True,
        exit_code=0,
        wall_clock_seconds=1.5,
        stderr="",
        stdout="",
    )

    mock_probe = MagicMock()
    mock_probe.probe.return_value = OutputProbeResult(
        valid=True,
        width=1080,
        height=1920,
        duration_ms=3000,
    )

    # Write dummy file so stat() works
    (tmp_path / "out.mp4").write_bytes(b"dummy_mp4_bytes")

    service = VideoRenderingService(
        validator=mock_validator,
        compiler=mock_compiler,
        executor=mock_executor,
        probe=mock_probe,
    )

    dummy_plan = MagicMock()
    dummy_plan.plan_id = "PLAN_001"
    dummy_plan.story_id = "STORY_001"
    dummy_plan.output = RenderOutputSpec()
    dummy_plan.timeline.total_duration_ms = 3000

    result = service.render(dummy_plan, output_path=tmp_path / "out.mp4")

    assert result.status == RenderStatus.SUCCESS
    assert result.duration_ms == 3000
    assert result.diagnostics.wall_clock_seconds == 1.5
