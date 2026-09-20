"""Phase 7 — FFmpeg Video Rendering & Composition package."""
from video.rendering.builder import (
    RenderPlanBuilder,
    map_asset_type_to_role,
)
from video.rendering.compiler import (
    FFmpegCompiler,
    UnsupportedTransitionError,
)
from video.rendering.executor import (
    FFmpegExecutor,
    RenderExecutionResult,
)
from video.rendering.layout_policy import (
    DEFAULT_SCENE_LAYOUT_POLICY,
    RoleLayoutDefaults,
    SceneLayoutPolicy,
)
from video.rendering.models import (
    AnchorPoint,
    AudioDuckingPolicy,
    AudioTrackType,
    CompiledFFmpegCommand,
    FitMode,
    LayerRole,
    LayerTiming,
    LayerTransform,
    Position2D,
    RenderAssetReference,
    RenderAudioClip,
    RenderAudioTrack,
    RenderDiagnostics,
    RenderLayer,
    RenderOutputSpec,
    RenderPlan,
    RenderResult,
    RenderScene,
    RenderStatus,
    RenderTimeline,
    RenderTransition,
    Scale2D,
    SceneTimelineInterval,
    TransitionType,
    build_canonical_payload,
)
from video.rendering.probe import (
    OutputProbeResult,
    OutputValidator,
)
from video.rendering.service import VideoRenderingService
from video.rendering.validator import (
    RenderPlanValidator,
    RenderValidationIssue,
    RenderValidationResult,
)

__all__ = [
    "AnchorPoint",
    "AudioDuckingPolicy",
    "AudioTrackType",
    "CompiledFFmpegCommand",
    "DEFAULT_SCENE_LAYOUT_POLICY",
    "FFmpegCompiler",
    "FFmpegExecutor",
    "FitMode",
    "LayerRole",
    "LayerTiming",
    "LayerTransform",
    "OutputProbeResult",
    "OutputValidator",
    "Position2D",
    "RenderAssetReference",
    "RenderAudioClip",
    "RenderAudioTrack",
    "RenderDiagnostics",
    "RenderExecutionResult",
    "RenderLayer",
    "RenderOutputSpec",
    "RenderPlan",
    "RenderPlanBuilder",
    "RenderPlanValidator",
    "RenderResult",
    "RenderScene",
    "RenderStatus",
    "RenderTimeline",
    "RenderTransition",
    "RenderValidationIssue",
    "RenderValidationResult",
    "RoleLayoutDefaults",
    "Scale2D",
    "SceneLayoutPolicy",
    "SceneTimelineInterval",
    "TransitionType",
    "UnsupportedTransitionError",
    "VideoRenderingService",
    "build_canonical_payload",
    "map_asset_type_to_role",
]
