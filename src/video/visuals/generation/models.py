"""Data models for Phase 6D — Visual Asset Generation & Curation Subsystem.

Defines the domain contracts for the Visual Production Department:
- VisualGenerationRequest: Domain statement of visual need.
- CharacterAssetMetadata: Structural animation readiness for downstream facial animation / Rhubarb.
- GeneratedCandidate: Raw provider candidate payload with content SHA-256.
- ValidationResult: Deterministic binary hard-contract validation.
- CuratedCandidate: Structured contract-adherence scored and ranked candidate.
- CandidateCurationResult: Aggregated curation package.
- CandidateQualityMetadata: Quality telemetry audit record.
"""
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from pydantic import BaseModel, ConfigDict, Field

from video.visuals.consistency import DEFAULT_NEWSROOM_PROFILE, VisualConsistencyProfile
from video.visuals.models import AssetScope, VisualAssetType


class CharacterAssetMetadata(BaseModel):
    """Deterministic structural metadata ensuring downstream animation compatibility (e.g. Rhubarb)."""
    model_config = ConfigDict(frozen=True)

    canonical_character_id: str | None = None
    pose: str | None = None
    facing: str = Field(default="front", description="Head/body orientation: 'front', 'three_quarters', or 'profile'.")
    face_visible: bool = Field(default=True, description="True if character face is unobstructed and visible.")
    mouth_unobstructed: bool = Field(default=True, description="True if mouth region is clear for lip-sync / phoneme tracking.")
    transparent_background: bool = Field(default=True, description="True if background is transparent for compositing.")
    animation_compatible: bool = Field(default=True, description="Overall suitability for downstream character animation.")


class VisualGenerationRequest(BaseModel):
    """Domain statement of visual asset generation requirements.

    Invariants:
    - prompt and prompt_hash are execution artifacts populated by GenerationStrategy.
    - Canonical references and dependencies are represented purely by asset_id strings.
    - desired_valid_candidates specifies the target number of validated candidates needed.
    """
    model_config = ConfigDict(frozen=True)

    request_id: str = Field(..., description="Unique generation request ID (derived from 6B AssetRequest.request_id).")
    asset_type: VisualAssetType = Field(..., description="Semantic category of visual asset.")
    purpose: str = Field(default="", description="Narrative or compositing purpose of the asset.")
    scope: AssetScope = Field(default=AssetScope.REUSABLE, description="REUSABLE or STORY_SPECIFIC.")
    story_id: str | None = Field(default=None, description="Story ID if story-specific.")
    character_id: str | None = Field(default=None, description="Canonical character ID if character-related.")
    canonical_reference_asset_ids: list[str] = Field(default_factory=list, description="Canonical asset IDs to reference.")
    dependency_reference_ids: list[str] = Field(default_factory=list, description="Prerequisite asset IDs.")
    consistency_profile: VisualConsistencyProfile = Field(
        default_factory=lambda: DEFAULT_NEWSROOM_PROFILE,
        description="Phase 6A visual art direction profile.",
    )
    # Execution artifacts populated by GenerationStrategy
    prompt: str | None = Field(default=None, description="Formulated generation prompt (execution artifact).")
    prompt_hash: str | None = Field(default=None, description="SHA-256 digest of prompt string.")

    # Composition & canvas geometry
    aspect_ratio: str = Field(default="1:1", description="Target aspect ratio ('1:1', '9:16', '16:9', '4:3', '3:4').")
    orientation: str = Field(default="portrait", description="'portrait', 'landscape', or 'square'.")
    transparency_required: bool = Field(default=False, description="True if true transparent RGBA alpha is required.")
    resolution_constraints: tuple[int, int, int, int] = Field(
        default=(512, 512, 2400, 2400),
        description="(min_width, min_height, max_width, max_height).",
    )
    framing: str = Field(default="standard", description="'waist_up', 'full_body', 'wide_shot', 'object', 'graphic_banner'.")
    scene_context: str | None = Field(default=None, description="Contextual scene/beat dialogue or narrative note.")
    allowed_variations: list[str] = Field(default_factory=list, description="Allowed variation dimensions.")
    forbidden_elements: list[str] = Field(default_factory=list, description="Explicitly forbidden visual elements.")
    textual_content_policy: str = Field(default="no_text", description="'no_text', 'subtitles_only', 'allow_editorial_text'.")

    # Multi-candidate generation controls
    desired_valid_candidates: int = Field(default=2, ge=1, description="Target number of validated candidates desired.")
    max_attempts: int = Field(default=3, ge=1, description="Maximum number of generation attempts.")
    generation_attempt: int = Field(default=1, ge=1, description="Current generation attempt sequence.")
    strategy_version: str = Field(default="v1.0.0", description="Semantic version of the generation strategy.")
    lineage_metadata: dict[str, Any] = Field(default_factory=dict, description="Parent lineage tracking across attempts.")
    character_animation_metadata: CharacterAssetMetadata | None = Field(
        default=None,
        description="Downstream animation readiness metadata for character assets.",
    )


class GeneratedCandidate(BaseModel):
    """Raw candidate image generated by a provider."""
    model_config = ConfigDict(frozen=True)

    candidate_id: str = Field(..., description="Unique candidate ID ({request_id}_cand_{attempt}_{idx}).")
    image_path: Path = Field(..., description="Filesystem path to generated candidate image file.")
    image_sha256: str = Field(..., description="SHA-256 digest of image content for deterministic deduplication.")
    format: str = Field(default="PNG", description="Image container format.")
    dimensions: tuple[int, int] = Field(..., description="(width, height) in pixels.")
    has_transparency: bool = Field(default=False, description="True if alpha channel contains transparent pixels.")
    generation_duration_ms: float = Field(default=0.0, description="Provider latency in milliseconds.")
    provider_name: str = Field(default="unknown", description="Name of the generating provider.")
    model_name: str = Field(default="unknown", description="Name of the underlying image model.")
    raw_metadata: dict[str, Any] = Field(default_factory=dict, description="Provider-specific raw response metadata.")


class ValidationResult(BaseModel):
    """Deterministic binary contract verification result (hard requirements)."""
    model_config = ConfigDict(frozen=True)

    passed: bool = Field(..., description="True if all hard technical requirements passed.")
    issues: list[str] = Field(default_factory=list, description="Descriptions of any validation failures.")
    checks: dict[str, bool] = Field(default_factory=dict, description="Status of individual deterministic checks.")


class CuratedCandidate(BaseModel):
    """Structured candidate evaluation record with contract adherence scoring."""
    model_config = ConfigDict(frozen=True)

    candidate: GeneratedCandidate
    contract_adherence_score: float = Field(
        ...,
        ge=0.0,
        le=1.0,
        description="Deterministic contract adherence score (aspect ratio, resolution, alpha boundaries, provenance).",
    )
    rank: int = Field(..., ge=1, description="1-based rank among valid candidates.")
    recommendation_tags: list[str] = Field(default_factory=list, description="Curation tags (e.g. 'EXACT_ASPECT_RATIO').")
    is_recommended: bool = Field(default=True, description="True if recommended for human review.")
    curation_notes: list[str] = Field(default_factory=list, description="Deterministic notes explaining the scoring.")


class RejectedCandidate(BaseModel):
    """Candidate that failed deterministic validation."""
    model_config = ConfigDict(frozen=True)

    candidate: GeneratedCandidate
    rejection_reasons: list[str] = Field(default_factory=list)


class CandidateCurationResult(BaseModel):
    """Aggregated curation outcome for an AssetRequest generation cycle."""
    model_config = ConfigDict(frozen=True)

    request_id: str
    curated_candidates: list[CuratedCandidate] = Field(default_factory=list)
    rejected_candidates: list[RejectedCandidate] = Field(default_factory=list)
    top_candidate: CuratedCandidate | None = None


class CandidateQualityMetadata(BaseModel):
    """Telemetry and audit log entry for a candidate."""
    model_config = ConfigDict(frozen=True)

    candidate_id: str
    generation_attempt: int
    provider: str
    model: str
    generation_duration_ms: float
    reference_assets: list[str] = Field(default_factory=list)
    requested_dimensions: tuple[int, int, int, int]
    actual_dimensions: tuple[int, int]
    requested_transparency: bool
    actual_transparency: bool
    contract_adherence_score: float
    validation_status: str
    human_decision: str | None = None
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
