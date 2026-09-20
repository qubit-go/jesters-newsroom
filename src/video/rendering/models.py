"""Domain contracts for Phase 7 — FFmpeg Video Rendering & Composition.

Architectural Principles:
- FFmpeg is an execution backend, not the application's domain model.
- Time is canonically represented in integer milliseconds (ms).
- Approved assets are referenced via RenderAssetReference with execution-time file paths.
- Mandatory speech_audio anchors each RenderScene's exact duration (no implicit padding/trimming).
- Layers are deterministically sorted by (z_index, layer_id).
- Plan identity (compute_plan_id) is derived from canonical JSON serialization of all rendering inputs,
  excluding created_at, execution telemetry, and host-specific file paths.
"""
from datetime import datetime, timezone
from enum import Enum
import hashlib
import json
from pathlib import Path
from typing import Any
from pydantic import BaseModel, ConfigDict, Field, model_validator

from video.visuals.models import VisualAssetType, VisualMotion


class LayerRole(str, Enum):
    """Semantic category of visual layer within a scene composition."""
    BACKGROUND = "background"
    CHARACTER = "character"
    PROP = "prop"
    CARD = "card"
    MARKER = "marker"
    OVERLAY = "overlay"


class FitMode(str, Enum):
    """Explicit image scaling and canvas fitting behavior."""
    COVER = "cover"       # Scale to fill canvas, crop overflow (standard for backgrounds)
    CONTAIN = "contain"   # Scale to fit inside canvas, letterbox/pillarbox if needed
    STRETCH = "stretch"   # Non-uniform scale to exact canvas dimensions
    NONE = "none"         # Native resolution scaled by LayerTransform.scale


class AnchorPoint(str, Enum):
    """Spatial anchor point for positioning and transformations."""
    CENTER = "center"
    TOP_LEFT = "top_left"
    TOP_CENTER = "top_center"
    TOP_RIGHT = "top_right"
    BOTTOM_LEFT = "bottom_left"
    BOTTOM_CENTER = "bottom_center"
    BOTTOM_RIGHT = "bottom_right"


class TransitionType(str, Enum):
    """Inter-scene visual transition vocabulary."""
    CUT = "cut"
    CROSSFADE = "crossfade"
    FADE_BLACK = "fade_black"
    DISSOLVE = "dissolve"


class AudioTrackType(str, Enum):
    """Category of audio track in timeline or global audio."""
    BACKGROUND_MUSIC = "background_music"
    AMBIENCE = "ambience"
    VOICEOVER = "voiceover"
    SOUND_EFFECT = "sound_effect"


class RenderStatus(str, Enum):
    """Lifecycle status of a video rendering job."""
    PENDING = "pending"
    VALIDATED = "validated"
    COMPILED = "compiled"
    SUCCESS = "success"
    FAILED_VALIDATION = "failed_validation"
    FAILED_COMPILATION = "failed_compilation"
    FAILED_EXECUTION = "failed_execution"
    FAILED_OUTPUT_VALIDATION = "failed_output_validation"


class Position2D(BaseModel):
    """Normalized 2D screen coordinates: (0.0, 0.0) is top-left, (1.0, 1.0) is bottom-right."""
    model_config = ConfigDict(frozen=True)

    x: float = Field(default=0.5, ge=-0.5, le=1.5, description="Normalized screen X.")
    y: float = Field(default=0.5, ge=-0.5, le=1.5, description="Normalized screen Y.")


class Scale2D(BaseModel):
    """Relative scale multipliers along X and Y axes."""
    model_config = ConfigDict(frozen=True)

    x: float = Field(default=1.0, gt=0.0, le=10.0, description="Scale multiplier on X.")
    y: float = Field(default=1.0, gt=0.0, le=10.0, description="Scale multiplier on Y.")


class LayerTransform(BaseModel):
    """Spatial presentation of a visual layer."""
    model_config = ConfigDict(frozen=True)

    position: Position2D = Field(default_factory=Position2D)
    scale: Scale2D = Field(default_factory=Scale2D)
    opacity: float = Field(default=1.0, ge=0.0, le=1.0, description="Layer opacity from 0.0 to 1.0.")
    anchor: AnchorPoint = Field(default=AnchorPoint.CENTER)


class LayerTiming(BaseModel):
    """Temporal visibility of a layer within its parent scene in integer milliseconds."""
    model_config = ConfigDict(frozen=True)

    start_offset_ms: int = Field(default=0, ge=0, description="Start offset relative to scene start in ms.")
    end_offset_ms: int | None = Field(default=None, gt=0, description="End offset relative to scene start in ms (None = full scene).")

    @model_validator(mode="after")
    def validate_offsets(self) -> "LayerTiming":
        if self.end_offset_ms is not None and self.end_offset_ms <= self.start_offset_ms:
            raise ValueError(f"end_offset_ms ({self.end_offset_ms}) must be > start_offset_ms ({self.start_offset_ms})")
        return self


class RenderAssetReference(BaseModel):
    """Resolved pointer to an approved visual asset ready for rendering.

    NOTE: file_path is an execution-time resolved filesystem location, not part of asset identity.
    Asset identity is strictly (asset_id, version).
    """
    model_config = ConfigDict(frozen=True)

    asset_id: str = Field(..., min_length=1, description="Unique visual asset identifier.")
    version: str = Field(default="v1", description="Approved asset version string.")
    asset_type: VisualAssetType = Field(..., description="Visual asset type from Phase 6 vocabulary.")
    file_path: Path = Field(..., description="Execution-time resolved filesystem path to approved image.")
    character_id: str | None = Field(default=None, description="Canonical character ID if character-related.")


class RenderLayer(BaseModel):
    """Single visual layer composed inside a scene."""
    model_config = ConfigDict(frozen=True)

    layer_id: str = Field(..., description="Deterministic layer identifier ({scene_id}_LAYER_{z_index:02d}).")
    z_index: int = Field(..., ge=0, description="Stacking tier: 0=background, 10=character, 20=prop, 30=card, 40=marker.")
    role: LayerRole = Field(..., description="Semantic layer role.")
    fit_mode: FitMode = Field(default=FitMode.NONE, description="Canvas fitting behavior (COVER for backgrounds).")
    asset: RenderAssetReference = Field(..., description="Pointer to approved asset.")
    transform: LayerTransform = Field(default_factory=LayerTransform)
    timing: LayerTiming = Field(default_factory=LayerTiming)
    motion: VisualMotion = Field(default=VisualMotion.STATIC)
    upstream_requirement_id: str | None = Field(default=None, description="Audit traceability link to Phase 6C VisualRequirement.")


class RenderTransition(BaseModel):
    """Transition between current scene and subsequent scene in integer milliseconds."""
    model_config = ConfigDict(frozen=True)

    transition_type: TransitionType = Field(default=TransitionType.CUT)
    duration_ms: int = Field(default=0, ge=0, le=5000, description="Transition duration in milliseconds.")

    @model_validator(mode="after")
    def validate_transition_duration(self) -> "RenderTransition":
        if self.transition_type == TransitionType.CUT and self.duration_ms != 0:
            raise ValueError("CUT transitions must have duration_ms = 0")
        if self.transition_type != TransitionType.CUT and self.duration_ms <= 0:
            raise ValueError(f"{self.transition_type} transitions must have duration_ms > 0")
        return self


class RenderAudioClip(BaseModel):
    """Single audio segment placed within a scene or timeline."""
    model_config = ConfigDict(frozen=True)

    clip_id: str = Field(..., min_length=1)
    audio_path: Path = Field(..., description="Execution-time resolved filesystem path to valid WAV file.")
    start_offset_ms: int = Field(default=0, ge=0, description="Start offset relative to scene start in ms.")
    duration_ms: int = Field(..., gt=0, description="Exact measured duration in integer milliseconds.")
    volume: float = Field(default=1.0, ge=0.0, le=2.0)


class RenderScene(BaseModel):
    """Deterministic render specification for an individual scene."""
    model_config = ConfigDict(frozen=True)

    scene_id: str = Field(..., min_length=1)
    sequence_index: int = Field(..., ge=0)
    duration_ms: int = Field(..., gt=0, description="Exact measured speech audio duration in milliseconds.")
    layers: list[RenderLayer] = Field(default_factory=list)
    speech_audio: RenderAudioClip = Field(..., description="Mandatory speech/dialogue audio clip.")
    sound_effects: list[RenderAudioClip] = Field(default_factory=list)
    transition_out: RenderTransition = Field(default_factory=RenderTransition)

    @property
    def sorted_layers(self) -> list[RenderLayer]:
        """Deterministic stacking order by (z_index, layer_id)."""
        return sorted(self.layers, key=lambda l: (l.z_index, l.layer_id))

    @model_validator(mode="after")
    def validate_scene_consistency(self) -> "RenderScene":
        # Speech audio must start at offset 0 and exactly match scene duration
        if self.speech_audio.start_offset_ms != 0:
            raise ValueError(
                f"Scene {self.scene_id} speech_audio.start_offset_ms must be 0, got {self.speech_audio.start_offset_ms}"
            )
        if self.duration_ms != self.speech_audio.duration_ms:
            raise ValueError(
                f"Scene {self.scene_id} duration_ms ({self.duration_ms}) must exactly match "
                f"speech_audio.duration_ms ({self.speech_audio.duration_ms})"
            )
        # Outgoing transition duration must be strictly less than own scene duration
        if self.transition_out.duration_ms >= self.duration_ms:
            raise ValueError(
                f"Transition duration ({self.transition_out.duration_ms}ms) must be strictly less than "
                f"outgoing scene duration ({self.duration_ms}ms)"
            )
        # Sound effects bounds check
        for sfx in self.sound_effects:
            if sfx.start_offset_ms + sfx.duration_ms > self.duration_ms:
                raise ValueError(
                    f"Sound effect {sfx.clip_id} bounds ({sfx.start_offset_ms + sfx.duration_ms}ms) "
                    f"exceed scene duration ({self.duration_ms}ms)"
                )
        # Layer timing check
        for layer in self.layers:
            if layer.timing.end_offset_ms is not None and layer.timing.end_offset_ms > self.duration_ms:
                raise ValueError(
                    f"Layer {layer.layer_id} end_offset_ms ({layer.timing.end_offset_ms}ms) "
                    f"exceeds scene duration ({self.duration_ms}ms)"
                )
        return self


class AudioDuckingPolicy(BaseModel):
    """Declarative timeline-driven ducking configuration for background audio."""
    model_config = ConfigDict(frozen=True)

    enabled: bool = Field(default=True)
    ducked_volume: float = Field(default=0.05, ge=0.0, le=1.0, description="Volume multiplier when speech is active.")
    attack_ms: int = Field(default=200, ge=0, description="Ducking attack time in milliseconds.")
    release_ms: int = Field(default=500, ge=0, description="Ducking release time in milliseconds.")


class RenderAudioTrack(BaseModel):
    """Global audio track spanning multiple scenes (e.g. background music)."""
    model_config = ConfigDict(frozen=True)

    track_id: str = Field(..., min_length=1)
    track_type: AudioTrackType = Field(default=AudioTrackType.BACKGROUND_MUSIC)
    audio_path: Path = Field(..., description="Execution-time resolved path to audio file.")
    volume: float = Field(default=0.18, ge=0.0, le=1.0)
    loop: bool = Field(default=True)
    ducking: AudioDuckingPolicy = Field(default_factory=AudioDuckingPolicy)


class SceneTimelineInterval(BaseModel):
    """Calculated timeline interval for a scene in global timeline time."""
    model_config = ConfigDict(frozen=True)

    scene_id: str
    sequence_index: int
    start_ms: int
    end_ms: int

    @property
    def duration_ms(self) -> int:
        return self.end_ms - self.start_ms


class RenderTimeline(BaseModel):
    """Chronological timeline of all scenes."""
    model_config = ConfigDict(frozen=True)

    scenes: list[RenderScene] = Field(..., min_length=1)
    total_duration_ms: int = Field(..., gt=0)

    @classmethod
    def from_scenes(cls, scenes: list[RenderScene]) -> "RenderTimeline":
        # Validate adjacent scene transition bounds: transition < incoming scene duration
        for i in range(len(scenes) - 1):
            trans_dur = scenes[i].transition_out.duration_ms
            if trans_dur >= scenes[i + 1].duration_ms:
                raise ValueError(
                    f"Transition from scene {scenes[i].scene_id} ({trans_dur}ms) "
                    f"exceeds or equals incoming scene {scenes[i+1].scene_id} duration ({scenes[i+1].duration_ms}ms)"
                )

        current_time_ms = 0
        for i, s in enumerate(scenes):
            current_time_ms += s.duration_ms
            if i < len(scenes) - 1 and s.transition_out.transition_type != TransitionType.CUT:
                current_time_ms -= s.transition_out.duration_ms
        return cls(scenes=scenes, total_duration_ms=current_time_ms)

    def get_scene_intervals(self) -> list[SceneTimelineInterval]:
        """Deterministic calculation of scene start and end times in ms."""
        intervals = []
        current_ms = 0
        for i, s in enumerate(self.scenes):
            start = current_ms
            end = start + s.duration_ms
            intervals.append(
                SceneTimelineInterval(
                    scene_id=s.scene_id,
                    sequence_index=s.sequence_index,
                    start_ms=start,
                    end_ms=end,
                )
            )
            if i < len(self.scenes) - 1 and s.transition_out.transition_type != TransitionType.CUT:
                current_ms = end - s.transition_out.duration_ms
            else:
                current_ms = end
        return intervals


class RenderOutputSpec(BaseModel):
    """Technical specification for the target video render output."""
    model_config = ConfigDict(frozen=True)

    width: int = Field(default=1080, gt=0, description="Video width in pixels (must be even).")
    height: int = Field(default=1920, gt=0, description="Video height in pixels (must be even).")
    fps: int = Field(default=30, gt=0, le=120, description="Frames per second.")
    video_codec: str = Field(default="libx264")
    audio_codec: str = Field(default="aac")
    pixel_format: str = Field(default="yuv420p")
    audio_sample_rate: int = Field(default=44100, gt=0)
    audio_channels: int = Field(default=2, ge=1, le=2)
    container: str = Field(default="mp4")

    @model_validator(mode="after")
    def validate_even_dimensions(self) -> "RenderOutputSpec":
        if self.width % 2 != 0 or self.height % 2 != 0:
            raise ValueError(f"Output dimensions must be even for H.264: {self.width}x{self.height}")
        return self


def build_canonical_payload(
    story_id: str,
    output: RenderOutputSpec,
    timeline: RenderTimeline,
    global_audio: list[RenderAudioTrack] | None = None,
) -> dict[str, Any]:
    """Build a canonical dictionary representation of all rendering inputs.

    Strictly excludes:
    - plan_id (avoids circular identity)
    - created_at
    - execution metadata
    - host-specific file_path values (preserves asset_id, version, clip_id)
    """
    return {
        "story_id": story_id,
        "output": {
            "width": output.width,
            "height": output.height,
            "fps": output.fps,
            "video_codec": output.video_codec,
            "audio_codec": output.audio_codec,
            "pixel_format": output.pixel_format,
            "audio_sample_rate": output.audio_sample_rate,
            "audio_channels": output.audio_channels,
            "container": output.container,
        },
        "timeline": {
            "total_duration_ms": timeline.total_duration_ms,
            "scenes": [
                {
                    "scene_id": s.scene_id,
                    "sequence_index": s.sequence_index,
                    "duration_ms": s.duration_ms,
                    "speech_audio": {
                        "clip_id": s.speech_audio.clip_id,
                        "start_offset_ms": s.speech_audio.start_offset_ms,
                        "duration_ms": s.speech_audio.duration_ms,
                        "volume": s.speech_audio.volume,
                    },
                    "sound_effects": [
                        {
                            "clip_id": sfx.clip_id,
                            "start_offset_ms": sfx.start_offset_ms,
                            "duration_ms": sfx.duration_ms,
                            "volume": sfx.volume,
                        }
                        for sfx in sorted(s.sound_effects, key=lambda x: (x.start_offset_ms, x.clip_id))
                    ],
                    "transition_out": {
                        "transition_type": s.transition_out.transition_type.value,
                        "duration_ms": s.transition_out.duration_ms,
                    },
                    "layers": [
                        {
                            "layer_id": l.layer_id,
                            "z_index": l.z_index,
                            "role": l.role.value,
                            "fit_mode": l.fit_mode.value,
                            "asset": {
                                "asset_id": l.asset.asset_id,
                                "version": l.asset.version,
                                "asset_type": l.asset.asset_type.value,
                                "character_id": l.asset.character_id,
                            },
                            "transform": {
                                "position": {"x": l.transform.position.x, "y": l.transform.position.y},
                                "scale": {"x": l.transform.scale.x, "y": l.transform.scale.y},
                                "opacity": l.transform.opacity,
                                "anchor": l.transform.anchor.value,
                            },
                            "timing": {
                                "start_offset_ms": l.timing.start_offset_ms,
                                "end_offset_ms": l.timing.end_offset_ms,
                            },
                            "motion": l.motion.value,
                            "upstream_requirement_id": l.upstream_requirement_id,
                        }
                        for l in s.sorted_layers
                    ],
                }
                for s in sorted(timeline.scenes, key=lambda sc: sc.sequence_index)
            ],
        },
        "global_audio": [
            {
                "track_id": ga.track_id,
                "track_type": ga.track_type.value,
                "volume": ga.volume,
                "loop": ga.loop,
                "ducking": {
                    "enabled": ga.ducking.enabled,
                    "ducked_volume": ga.ducking.ducked_volume,
                    "attack_ms": ga.ducking.attack_ms,
                    "release_ms": ga.ducking.release_ms,
                },
            }
            for ga in sorted(global_audio or [], key=lambda t: t.track_id)
        ],
    }


class RenderPlan(BaseModel):
    """Deterministic, immutable specification for video rendering."""
    model_config = ConfigDict(frozen=True)

    plan_id: str = Field(..., description="Deterministic plan identifier.")
    story_id: str = Field(..., min_length=1)
    output: RenderOutputSpec = Field(default_factory=RenderOutputSpec)
    timeline: RenderTimeline
    global_audio: list[RenderAudioTrack] = Field(default_factory=list)
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc), exclude=True)

    def to_canonical_dict(self) -> dict[str, Any]:
        """Produce the canonical payload for this plan."""
        return build_canonical_payload(
            story_id=self.story_id,
            output=self.output,
            timeline=self.timeline,
            global_audio=self.global_audio,
        )

    @classmethod
    def compute_plan_id(
        cls,
        story_id: str,
        output: RenderOutputSpec,
        timeline: RenderTimeline,
        global_audio: list[RenderAudioTrack] | None = None,
    ) -> str:
        """Deterministic plan identity derived from canonical JSON serialization using separators=(',', ':')."""
        payload = build_canonical_payload(
            story_id=story_id,
            output=output,
            timeline=timeline,
            global_audio=global_audio,
        )
        canonical_json = json.dumps(payload, sort_keys=True, separators=(",", ":"))
        sha = hashlib.sha256(canonical_json.encode("utf-8")).hexdigest()
        return f"PLAN_{story_id}_{sha[:12]}"


class CompiledFFmpegCommand(BaseModel):
    """Executable output of the FFmpegCompiler boundary."""
    model_config = ConfigDict(frozen=True)

    command_id: str
    plan_id: str
    argv: list[str] = Field(..., description="Explicit argument vector for subprocess execution. Never a shell string.")
    input_files: list[Path] = Field(default_factory=list)
    filter_graph: str = Field(..., description="The complete -filter_complex string.")
    output_path: Path = Field(..., description="Destination MP4 filesystem path.")
    estimated_duration_ms: int = Field(..., gt=0)


class RenderDiagnostics(BaseModel):
    """Audit diagnostics capturing execution telemetry."""
    model_config = ConfigDict(frozen=True)

    wall_clock_seconds: float = 0.0
    input_file_count: int = 0
    filter_node_count: int = 0
    ffmpeg_exit_code: int = 0
    ffmpeg_stderr_snippet: str = ""
    output_file_size_bytes: int = 0
    actual_video_duration_ms: int | None = None


class RenderResult(BaseModel):
    """Final result returned to caller after compilation and execution."""
    model_config = ConfigDict(frozen=True)

    request_id: str
    story_id: str
    status: RenderStatus
    output_path: Path | None = None
    duration_ms: int | None = None
    diagnostics: RenderDiagnostics = Field(default_factory=RenderDiagnostics)
    error_message: str | None = None
