"""Pre-flight validation engine for Phase 7 Video Rendering.

Evaluates an immutable RenderPlan across all physical and logical constraints
before FFmpeg compilation or execution:
- Asset integrity (files exist, non-empty, approved status in library)
- Audio integrity (speech WAV files exist, non-empty, valid RIFF header)
- Timeline bounds (scene durations match speech, offsets within bounds)
- Transition bounds (duration < outgoing scene, duration < incoming scene)
- Output specifications (even dimensions, positive fps)
"""
from pathlib import Path
from pydantic import BaseModel, ConfigDict, Field

from video.visuals.library import VisualAssetLibrary
from video.visuals.models import ApprovalStatus
from video.rendering.models import RenderPlan, TransitionType


class RenderValidationIssue(BaseModel):
    """A single diagnostic issue identified during pre-flight validation."""
    model_config = ConfigDict(frozen=True)

    code: str = Field(..., description="Machine-readable error code (e.g. ERR_ASSET_FILE_NOT_FOUND).")
    severity: str = Field(default="error", description="'error' or 'warning'.")
    message: str = Field(..., description="Human-readable explanation.")
    location: str | None = Field(default=None, description="Affected scene, layer, or track.")


class RenderValidationResult(BaseModel):
    """Structured report of pre-flight render validation."""
    model_config = ConfigDict(frozen=True)

    valid: bool = Field(..., description="True if no issues with severity 'error' exist.")
    issues: list[RenderValidationIssue] = Field(default_factory=list)

    @property
    def errors(self) -> list[RenderValidationIssue]:
        return [i for i in self.issues if i.severity == "error"]

    @property
    def warnings(self) -> list[RenderValidationIssue]:
        return [i for i in self.issues if i.severity == "warning"]


class RenderPlanValidator:
    """Deterministic validator for RenderPlan instances."""

    def __init__(self, visual_library: VisualAssetLibrary | None = None):
        self.visual_library = visual_library

    def validate(self, plan: RenderPlan) -> RenderValidationResult:
        """Validate all invariants of a RenderPlan before FFmpeg execution."""
        issues: list[RenderValidationIssue] = []

        # 1. Output Spec validation
        if plan.output.width % 2 != 0 or plan.output.height % 2 != 0:
            issues.append(
                RenderValidationIssue(
                    code="ERR_OUTPUT_DIMENSIONS_NOT_EVEN",
                    severity="error",
                    message=f"Output dimensions must be even for H.264: {plan.output.width}x{plan.output.height}",
                    location="output",
                )
            )
        if plan.output.fps <= 0:
            issues.append(
                RenderValidationIssue(
                    code="ERR_INVALID_FPS",
                    severity="error",
                    message=f"Output fps must be positive, got {plan.output.fps}",
                    location="output",
                )
            )

        # 2. Timeline validation
        scenes = plan.timeline.scenes
        if not scenes:
            issues.append(
                RenderValidationIssue(
                    code="ERR_EMPTY_TIMELINE",
                    severity="error",
                    message="RenderTimeline contains no scenes.",
                    location="timeline",
                )
            )

        for i, scene in enumerate(scenes):
            loc_scene = f"scene[{scene.scene_id}]"

            # Check scene duration
            if scene.duration_ms <= 0:
                issues.append(
                    RenderValidationIssue(
                        code="ERR_INVALID_SCENE_DURATION",
                        severity="error",
                        message=f"Scene duration must be > 0ms, got {scene.duration_ms}ms.",
                        location=loc_scene,
                    )
                )

            # Check speech audio
            speech = scene.speech_audio
            if speech.start_offset_ms != 0:
                issues.append(
                    RenderValidationIssue(
                        code="ERR_SPEECH_OFFSET_NONZERO",
                        severity="error",
                        message=f"speech_audio.start_offset_ms must be 0, got {speech.start_offset_ms}ms.",
                        location=f"{loc_scene}.speech_audio",
                    )
                )
            if speech.duration_ms != scene.duration_ms:
                issues.append(
                    RenderValidationIssue(
                        code="ERR_SPEECH_DURATION_MISMATCH",
                        severity="error",
                        message=(
                            f"speech_audio duration ({speech.duration_ms}ms) does not match "
                            f"scene duration ({scene.duration_ms}ms)."
                        ),
                        location=f"{loc_scene}.speech_audio",
                    )
                )

            # Check speech audio file existence & header
            if not speech.audio_path.is_file():
                issues.append(
                    RenderValidationIssue(
                        code="ERR_AUDIO_FILE_NOT_FOUND",
                        severity="error",
                        message=f"Speech audio file does not exist: {speech.audio_path}",
                        location=f"{loc_scene}.speech_audio",
                    )
                )
            else:
                try:
                    if speech.audio_path.stat().st_size < 44:
                        issues.append(
                            RenderValidationIssue(
                                code="ERR_AUDIO_FILE_TOO_SMALL",
                                severity="error",
                                message=f"Audio file is too small to be a valid WAV: {speech.audio_path}",
                                location=f"{loc_scene}.speech_audio",
                            )
                        )
                    else:
                        with open(speech.audio_path, "rb") as f:
                            header = f.read(12)
                            if not (header.startswith(b"RIFF") and header[8:12] == b"WAVE"):
                                issues.append(
                                    RenderValidationIssue(
                                        code="ERR_AUDIO_INVALID_WAV_HEADER",
                                        severity="error",
                                        message=f"Audio file does not have valid RIFF/WAVE header: {speech.audio_path}",
                                        location=f"{loc_scene}.speech_audio",
                                    )
                                )
                except Exception as e:
                    issues.append(
                        RenderValidationIssue(
                            code="ERR_AUDIO_READ_FAILURE",
                            severity="error",
                            message=f"Failed to read audio file {speech.audio_path}: {e}",
                            location=f"{loc_scene}.speech_audio",
                        )
                    )

            # Check layers
            for layer in scene.layers:
                loc_layer = f"{loc_scene}.layer[{layer.layer_id}]"

                # Check layer file existence
                if not layer.asset.file_path.is_file():
                    issues.append(
                        RenderValidationIssue(
                            code="ERR_ASSET_FILE_NOT_FOUND",
                            severity="error",
                            message=f"Visual asset file not found: {layer.asset.file_path}",
                            location=loc_layer,
                        )
                    )
                elif layer.asset.file_path.stat().st_size == 0:
                    issues.append(
                        RenderValidationIssue(
                            code="ERR_ASSET_FILE_EMPTY",
                            severity="error",
                            message=f"Visual asset file is empty: {layer.asset.file_path}",
                            location=loc_layer,
                        )
                    )

                # Check library approval status if library provided
                if self.visual_library:
                    lib_asset = self.visual_library.get_asset(layer.asset.asset_id, layer.asset.version)
                    if not lib_asset:
                        issues.append(
                            RenderValidationIssue(
                                code="ERR_ASSET_NOT_IN_LIBRARY",
                                severity="error",
                                message=(
                                    f"Asset '{layer.asset.asset_id}' version '{layer.asset.version}' "
                                    f"is not registered in VisualAssetLibrary."
                                ),
                                location=loc_layer,
                            )
                        )
                    elif lib_asset.status != ApprovalStatus.APPROVED:
                        issues.append(
                            RenderValidationIssue(
                                code="ERR_ASSET_NOT_APPROVED",
                                severity="error",
                                message=(
                                    f"Asset '{layer.asset.asset_id}' has status '{lib_asset.status.value}', "
                                    f"must be APPROVED."
                                ),
                                location=loc_layer,
                            )
                        )

                # Check layer timing
                if layer.timing.end_offset_ms is not None and layer.timing.end_offset_ms > scene.duration_ms:
                    issues.append(
                        RenderValidationIssue(
                            code="ERR_LAYER_TIMING_EXCEEDS_SCENE",
                            severity="error",
                            message=(
                                f"Layer end_offset_ms ({layer.timing.end_offset_ms}ms) "
                                f"exceeds scene duration ({scene.duration_ms}ms)."
                            ),
                            location=loc_layer,
                        )
                    )

            # Check transition bounds
            trans = scene.transition_out
            if trans.duration_ms >= scene.duration_ms:
                issues.append(
                    RenderValidationIssue(
                        code="ERR_TRANSITION_EXCEEDS_OUTGOING_SCENE",
                        severity="error",
                        message=(
                            f"Transition duration ({trans.duration_ms}ms) must be strictly less than "
                            f"outgoing scene duration ({scene.duration_ms}ms)."
                        ),
                        location=f"{loc_scene}.transition_out",
                    )
                )

            if i < len(scenes) - 1:
                next_scene = scenes[i + 1]
                if trans.duration_ms >= next_scene.duration_ms:
                    issues.append(
                        RenderValidationIssue(
                            code="ERR_TRANSITION_EXCEEDS_INCOMING_SCENE",
                            severity="error",
                            message=(
                                f"Transition duration ({trans.duration_ms}ms) must be strictly less than "
                                f"incoming scene duration ({next_scene.duration_ms}ms)."
                            ),
                            location=f"{loc_scene}.transition_out",
                        )
                    )

        # 3. Check Global Audio
        for track in plan.global_audio:
            loc_track = f"global_audio[{track.track_id}]"
            if not track.audio_path.is_file():
                issues.append(
                    RenderValidationIssue(
                        code="ERR_GLOBAL_AUDIO_NOT_FOUND",
                        severity="error",
                        message=f"Global audio file does not exist: {track.audio_path}",
                        location=loc_track,
                    )
                )

        has_errors = any(i.severity == "error" for i in issues)
        return RenderValidationResult(valid=not has_errors, issues=issues)
