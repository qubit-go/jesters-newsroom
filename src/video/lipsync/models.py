"""Domain models, enums, exceptions, and timeline invariants for Phase 7A lip-sync."""

from datetime import datetime, timezone
from enum import Enum
import math
from typing import List, Optional, Tuple
from pydantic import BaseModel, ConfigDict, Field, model_validator


class MouthShape(str, Enum):
    """Visual mouth shapes for lip-sync animation (adopted from Rhubarb vocabulary for Phase 7A).
    
    Shapes represent purely visual morphology without hardcoded phonetic mappings:
      X: rest / closed smile
      A: closed lips
      B: slightly parted / teeth visible
      C: moderately open
      D: wide open
      E: rounded open
      F: puckered lips
      G: upper teeth on lower lip
      H: open with tongue visible
    """
    X = "X"
    A = "A"
    B = "B"
    C = "C"
    D = "D"
    E = "E"
    F = "F"
    G = "G"
    H = "H"


REQUIRED_MOUTH_SHAPES = frozenset(MouthShape)


def parse_mouth_shape(value: str) -> MouthShape:
    """Parses a string token into a domain MouthShape enum.
    
    Raises:
        LipSyncOutputInvalidError: If the token does not match a valid MouthShape.
    """
    cleaned = value.strip().upper()
    try:
        return MouthShape(cleaned)
    except ValueError:
        valid = ", ".join(s.value for s in MouthShape)
        raise LipSyncOutputInvalidError(
            f"Unsupported mouth shape '{value}'. Expected one of: {valid}"
        )


class MouthCue(BaseModel):
    """Timed mouth-shape annotation on a half-open interval [start, end).
    
    A frame at timestamp t belongs to this cue if start <= t < end.
    """
    start: float = Field(..., ge=0.0, description="Start timestamp in seconds (inclusive)")
    end: float = Field(..., gt=0.0, description="End timestamp in seconds (exclusive)")
    mouth_shape: MouthShape = Field(..., description="Visual mouth shape")

    @model_validator(mode="after")
    def validate_interval(self) -> "MouthCue":
        if self.end <= self.start:
            raise ValueError(f"MouthCue end ({self.end}) must be strictly greater than start ({self.start})")
        return self


class MouthPlacement(BaseModel):
    """Placement coordinates and dimensions for mouth overlay on character canvas.
    
    center_x and center_y represent the center of the mouth anchor.
    """
    model_config = ConfigDict(frozen=True)

    center_x: int = Field(..., gt=0, description="Center X coordinate on canvas")
    center_y: int = Field(..., gt=0, description="Center Y coordinate on canvas")
    width: int = Field(..., gt=0, description="Mouth sprite width in pixels")
    height: int = Field(..., gt=0, description="Mouth sprite height in pixels")

    @model_validator(mode="before")
    @classmethod
    def _map_xy_aliases(cls, data: object) -> object:
        if isinstance(data, dict):
            mapped = dict(data)
            if "x" in mapped and "center_x" not in mapped:
                mapped["center_x"] = mapped.pop("x")
            if "y" in mapped and "center_y" not in mapped:
                mapped["center_y"] = mapped.pop("y")
            return mapped
        return data

    @property
    def x(self) -> int:
        return self.center_x

    @property
    def y(self) -> int:
        return self.center_y

    @property
    def top_left(self) -> Tuple[int, int]:
        """Calculates top-left coordinate (x_min, y_min) for PIL compositing."""
        return (self.center_x - self.width // 2, self.center_y - self.height // 2)

    @property
    def bounds(self) -> Tuple[int, int, int, int]:
        """Half-open bounding box (x1, y1, x2, y2)."""
        x1, y1 = self.top_left
        return (x1, y1, x1 + self.width, y1 + self.height)


# Documented POC fixture for Jester canonical reference asset (680x850 canvas)
JESTER_POC_MOUTH_PLACEMENT = MouthPlacement(center_x=342, center_y=299, width=135, height=76)


class LipSyncProvenance(BaseModel):
    """Immutable audit trail of lip-sync cue generation."""
    character_asset_id: str = Field(..., description="Canonical character asset identifier")
    audio_asset_id: str = Field(..., description="Canonical audio asset identifier")
    source_audio_hash: str = Field(..., description="SHA-256 digest of source audio content")
    provider_name: str = Field(..., description="Name of lip-sync provider (e.g., rhubarb, mock)")
    provider_version: Optional[str] = Field(default=None, description="Reported version of provider binary/engine")
    provider_config_version: Optional[str] = Field(default=None, description="Identifier for provider invocation configuration")
    cue_count: int = Field(..., ge=0, description="Total number of mouth cues generated")
    generation_timestamp: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc),
        description="UTC timestamp of generation"
    )


class LipSyncResult(BaseModel):
    """Result of lip-sync analysis.
    
    audio_duration is the authoritative AudioAsset.duration copied into the result
    for downstream convenience; it is never independently established by the lip-sync subsystem.
    """
    audio_duration: float = Field(..., gt=0.0, description="Authoritative dialogue duration in seconds copied from Phase 5 AudioAsset")
    cues: List[MouthCue] = Field(..., description="Chronologically ordered timed mouth cues")
    provenance: LipSyncProvenance = Field(..., description="Generation provenance metadata")


# --- Domain Exceptions ---

class LipSyncError(Exception):
    """Base exception for all lip-sync subsystem errors."""
    pass


class LipSyncProviderUnavailableError(LipSyncError):
    """Raised when the configured provider binary or environment is unavailable."""
    pass


class LipSyncGenerationFailedError(LipSyncError):
    """Raised when provider execution fails or returns an error."""
    pass


class LipSyncOutputInvalidError(LipSyncError):
    """Raised when provider output violates timeline invariants, contains invalid cues, or gaps."""
    pass


class LipSyncMouthAssetIncompleteError(LipSyncError):
    """Raised when the mouth sprite set for a character is missing required shapes."""
    pass


class LipSyncCharacterIncompatibleError(LipSyncError):
    """Raised when a character asset cannot be used for lip-sync animation."""
    pass


class LipSyncRenderFailedError(LipSyncError):
    """Raised when video composition or FFmpeg rendering fails."""
    pass


# --- Timeline Validation Invariants ---

def validate_cue_timeline(
    cues: List[MouthCue],
    audio_duration: float,
    terminal_silence_tolerance: float = 0.5,
    epsilon: float = 1e-4
) -> None:
    """Validates timeline invariants for a list of mouth cues.
    
    Invariants enforced:
      1. Cues list must not be empty.
      2. Cues must be chronologically ordered: cues[i].start <= cues[i+1].start.
      3. Cues must not overlap significantly: cues[i].end <= cues[i+1].start + epsilon.
      4. No cue may extend beyond audio_duration + terminal_silence_tolerance.
      5. The final cue must reach audio_duration - terminal_silence_tolerance (terminal silence coverage).
    
    Raises:
        LipSyncOutputInvalidError: If any invariant is violated.
    """
    if not cues:
        raise LipSyncOutputInvalidError("Lip-sync cue sequence is empty; at least one cue is required.")

    if audio_duration <= 0:
        raise LipSyncOutputInvalidError(f"Audio duration must be positive, got {audio_duration}s.")

    # Check bounds and ordering
    prev_end = 0.0
    for i, cue in enumerate(cues):
        if cue.start < 0:
            raise LipSyncOutputInvalidError(f"Cue {i} has negative start time: {cue.start}")
        if cue.end <= cue.start:
            raise LipSyncOutputInvalidError(f"Cue {i} end ({cue.end}) <= start ({cue.start})")
        if i > 0 and cue.start < cues[i - 1].start:
            raise LipSyncOutputInvalidError(
                f"Cues out of chronological order at index {i}: {cues[i - 1].start} > {cue.start}"
            )
        if i > 0 and (cue.start + epsilon) < cues[i - 1].end:
            raise LipSyncOutputInvalidError(
                f"Cue {i} overlaps with cue {i - 1}: cue {i-1} ends at {cues[i-1].end}, cue {i} starts at {cue.start}"
            )
        prev_end = cue.end

    # Invariant: No cue extends beyond audio_duration + tolerance
    max_allowed_end = audio_duration + terminal_silence_tolerance
    if cues[-1].end > max_allowed_end:
        raise LipSyncOutputInvalidError(
            f"Final cue extends to {cues[-1].end:.3f}s, exceeding audio duration ({audio_duration:.3f}s) "
            f"+ tolerance ({terminal_silence_tolerance:.3f}s)."
        )

    # Invariant: Final cue must cover dialogue up to terminal silence tolerance
    min_required_end = audio_duration - terminal_silence_tolerance
    if cues[-1].end < min_required_end:
        raise LipSyncOutputInvalidError(
            f"Final cue ends prematurely at {cues[-1].end:.3f}s; dialogue must be covered "
            f"up to at least {min_required_end:.3f}s (audio duration: {audio_duration:.3f}s, "
            f"terminal silence tolerance: {terminal_silence_tolerance:.3f}s)."
        )
