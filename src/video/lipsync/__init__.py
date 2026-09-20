"""Phase 7A: Lip-Sync Subsystem."""

from video.lipsync.models import (
    MouthShape,
    REQUIRED_MOUTH_SHAPES,
    parse_mouth_shape,
    MouthCue,
    MouthPlacement,
    JESTER_POC_MOUTH_PLACEMENT,
    LipSyncProvenance,
    LipSyncResult,
    LipSyncError,
    LipSyncProviderUnavailableError,
    LipSyncGenerationFailedError,
    LipSyncOutputInvalidError,
    LipSyncMouthAssetIncompleteError,
    LipSyncCharacterIncompatibleError,
    LipSyncRenderFailedError,
    validate_cue_timeline,
)
from video.lipsync.provenance import compute_audio_sha256, build_lipsync_provenance
from video.lipsync.provider import LipSyncProvider, MockLipSyncProvider
from video.lipsync.rhubarb import RhubarbLipSyncProvider, is_rhubarb_available
from video.lipsync.animation import (
    MouthSpriteRegistry,
    DeterministicMouthCompositor,
    resolve_frame_shape,
    validate_character_compatibility,
    normalize_character_id,
    get_character_resource_key,
)
from video.lipsync.renderer import FFmpegLipSyncRenderer, probe_stream_durations
from video.lipsync.service import LipSyncService
from video.lipsync.calibration import (
    generate_candidate_placements,
    generate_mouth_calibration,
    MouthCalibrationResult,
)

__all__ = [
    "MouthShape",
    "REQUIRED_MOUTH_SHAPES",
    "parse_mouth_shape",
    "MouthCue",
    "MouthPlacement",
    "JESTER_POC_MOUTH_PLACEMENT",
    "LipSyncProvenance",
    "LipSyncResult",
    "LipSyncError",
    "LipSyncProviderUnavailableError",
    "LipSyncGenerationFailedError",
    "LipSyncOutputInvalidError",
    "LipSyncMouthAssetIncompleteError",
    "LipSyncCharacterIncompatibleError",
    "LipSyncRenderFailedError",
    "validate_cue_timeline",
    "compute_audio_sha256",
    "build_lipsync_provenance",
    "LipSyncProvider",
    "MockLipSyncProvider",
    "RhubarbLipSyncProvider",
    "is_rhubarb_available",
    "MouthSpriteRegistry",
    "DeterministicMouthCompositor",
    "resolve_frame_shape",
    "validate_character_compatibility",
    "normalize_character_id",
    "get_character_resource_key",
    "FFmpegLipSyncRenderer",
    "probe_stream_durations",
    "LipSyncService",
    "generate_candidate_placements",
    "generate_mouth_calibration",
    "MouthCalibrationResult",
]
