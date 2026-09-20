"""High-level orchestration facade for Phase 7 Video Rendering.

Coordinates the complete rendering lifecycle:
RenderPlan -> Pre-Flight Validation -> FFmpeg Compilation -> Subprocess Execution -> Output Probing -> RenderResult
"""
from pathlib import Path
from typing import Any

from video.rendering.compiler import FFmpegCompiler
from video.rendering.executor import FFmpegExecutor
from video.rendering.models import (
    RenderDiagnostics,
    RenderPlan,
    RenderResult,
    RenderStatus,
)
from video.rendering.probe import OutputValidator
from video.rendering.validator import RenderPlanValidator
from video.visuals.library import VisualAssetLibrary


class VideoRenderingService:
    """Production orchestration facade for rendering Jester's Newsroom videos."""

    def __init__(
        self,
        visual_library: VisualAssetLibrary | None = None,
        validator: RenderPlanValidator | None = None,
        compiler: FFmpegCompiler | None = None,
        executor: FFmpegExecutor | None = None,
        probe: OutputValidator | None = None,
    ):
        self.visual_library = visual_library
        self.validator = validator or RenderPlanValidator(visual_library=visual_library)
        self.compiler = compiler or FFmpegCompiler()
        self.executor = executor or FFmpegExecutor()
        self.probe = probe or OutputValidator()

    def render(
        self,
        plan: RenderPlan,
        output_path: Path | str,
        timeout_seconds: float = 180.0,
    ) -> RenderResult:
        """Render a video from an immutable RenderPlan.

        Pipeline Flow:
        1. Pre-flight deterministic validation
        2. FFmpeg command compilation
        3. Subprocess execution
        4. Output probe validation
        """
        dest_path = Path(output_path).resolve()
        dest_path.parent.mkdir(parents=True, exist_ok=True)
        request_id = f"RENDER_{plan.plan_id}"

        # 1. Pre-Flight Validation
        val_res = self.validator.validate(plan)
        if not val_res.valid:
            error_details = "; ".join(f"[{i.code}] {i.message}" for i in val_res.errors)
            return RenderResult(
                request_id=request_id,
                story_id=plan.story_id,
                status=RenderStatus.FAILED_VALIDATION,
                output_path=None,
                duration_ms=None,
                error_message=f"Pre-flight validation failed: {error_details}",
            )

        # 2. FFmpeg Compilation
        try:
            command = self.compiler.compile(plan, output_path=dest_path)
        except Exception as e:
            return RenderResult(
                request_id=request_id,
                story_id=plan.story_id,
                status=RenderStatus.FAILED_COMPILATION,
                output_path=None,
                duration_ms=None,
                error_message=f"FFmpeg compilation failed: {e}",
            )

        # 3. Execution
        exec_res = self.executor.execute(command, timeout_seconds=timeout_seconds)
        if not exec_res.success:
            return RenderResult(
                request_id=request_id,
                story_id=plan.story_id,
                status=RenderStatus.FAILED_EXECUTION,
                output_path=None,
                duration_ms=None,
                diagnostics=RenderDiagnostics(
                    wall_clock_seconds=exec_res.wall_clock_seconds,
                    input_file_count=len(command.input_files),
                    ffmpeg_exit_code=exec_res.exit_code,
                    ffmpeg_stderr_snippet=exec_res.stderr[-500:] if exec_res.stderr else "",
                ),
                error_message=exec_res.error_message or "Subprocess execution failed.",
            )

        # 4. Output Validation & Probing
        probe_res = self.probe.probe(
            output_path=dest_path,
            expected_spec=plan.output,
            expected_duration_ms=plan.timeline.total_duration_ms,
        )
        if not probe_res.valid:
            return RenderResult(
                request_id=request_id,
                story_id=plan.story_id,
                status=RenderStatus.FAILED_OUTPUT_VALIDATION,
                output_path=dest_path,
                duration_ms=probe_res.duration_ms,
                diagnostics=RenderDiagnostics(
                    wall_clock_seconds=exec_res.wall_clock_seconds,
                    input_file_count=len(command.input_files),
                    ffmpeg_exit_code=exec_res.exit_code,
                    output_file_size_bytes=dest_path.stat().st_size if dest_path.is_file() else 0,
                    actual_video_duration_ms=probe_res.duration_ms,
                ),
                error_message=probe_res.error_message or "Output video probing failed.",
            )

        # 5. Success
        return RenderResult(
            request_id=request_id,
            story_id=plan.story_id,
            status=RenderStatus.SUCCESS,
            output_path=dest_path,
            duration_ms=probe_res.duration_ms or plan.timeline.total_duration_ms,
            diagnostics=RenderDiagnostics(
                wall_clock_seconds=exec_res.wall_clock_seconds,
                input_file_count=len(command.input_files),
                ffmpeg_exit_code=exec_res.exit_code,
                output_file_size_bytes=dest_path.stat().st_size,
                actual_video_duration_ms=probe_res.duration_ms or plan.timeline.total_duration_ms,
            ),
        )
