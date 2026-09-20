"""Data models for Phase 6A & 6B — Video Visual Layer Contracts & Asset Library.

VisualPlan is explicitly declarative, not generative:
- It describes what should appear in a video scene.
- It does NOT generate images, call APIs, download assets, or invoke FFmpeg.
- It does NOT modify dialogue, rewrite factual content, or determine epistemic status.

VisualAssetLibrary establishes:
- Separation of permanent/reusable foundation assets from story-specific assets.
- Immutable identity graph and versioned asset lineage.
- Strict human-in-the-loop lifecycle for candidate generation and approval.
"""
from datetime import datetime, timezone
from enum import Enum
from pathlib import Path
from typing import Any
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from newsroom.models import ClaimVerificationStatus
from video.lipsync.models import MouthPlacement


class VisualAssetType(str, Enum):
    """Constrained asset vocabulary for visual primitives and canonical assets."""
    # Canonical character & expression/pose types
    CHARACTER_REFERENCE = "character_reference"
    CHARACTER_VARIATION = "character_variation"
    ANIMATION_BASE = "animation_base"
    EXPRESSION = "expression"
    POSE = "pose"
    # Environment, props, and editorial graphics
    ENVIRONMENT = "environment"
    PROP = "prop"
    GRAPHIC = "graphic"
    CARD = "card"
    MARKER = "marker"
    # Backwards-compatibility aliases for Phase 6A
    CHARACTER = "character"
    BACKGROUND = "background"


class VisualMotion(str, Enum):
    """Deterministic camera/graphic motion instructions for downstream rendering."""
    STATIC = "static"
    SLOW_ZOOM_IN = "slow_zoom_in"
    SLOW_ZOOM_OUT = "slow_zoom_out"
    PAN_LEFT = "pan_left"
    PAN_RIGHT = "pan_right"


class AssetScope(str, Enum):
    """Scope defining asset durability and reuse boundary."""
    REUSABLE = "reusable"
    STORY_SPECIFIC = "story_specific"


class ApprovalStatus(str, Enum):
    """Lifecycle states for visual asset requests, candidates, and production assets."""
    REQUESTED = "requested"
    GENERATING = "generating"
    GENERATED = "generated"
    HUMAN_REVIEW = "human_review"
    APPROVED = "approved"
    REJECTED = "rejected"
    REGENERATION_REQUESTED = "regeneration_requested"
    MODIFICATION_REQUESTED = "modification_requested"
    ARCHIVED = "archived"


class HumanDecision(str, Enum):
    """Explicit human-in-the-loop review actions."""
    APPROVE = "approve"
    REJECT = "reject"
    REGENERATE = "regenerate"
    MODIFY = "modify"


class ResolutionStatus(str, Enum):
    """Result status of querying the VisualAssetLibrary.

    Exact tripartite semantics:
    - FOUND: The requested asset itself exists and is approved, AND all requested dependencies exist and are approved.
    - PARTIAL: The requested asset itself exists and is approved, BUT one or more dependencies do not exist or are unresolved.
    - NOT_FOUND: The requested asset itself does not exist in the approved production library.
    """
    FOUND = "found"
    PARTIAL = "partial"
    NOT_FOUND = "not_found"


class AssetReference(BaseModel):
    """Lightweight declarative pointer to an asset in the library. Immutable."""
    model_config = ConfigDict(frozen=True)

    asset_id: str = Field(..., description="Unique identifier for the visual asset.", min_length=1)
    version: str = Field(default="v1", description="Version string of the referenced asset.")
    asset_type: VisualAssetType = Field(..., description="Constrained category of the asset.")


class CandidateProvenance(BaseModel):
    """Lineage tracking how and from what references an asset candidate was created. Immutable."""
    model_config = ConfigDict(frozen=True)

    generation_method: str = Field(..., description="Method used to produce the candidate (e.g. PIL_SEED, STABLE_DIFFUSION)")
    generator_version: str = Field(..., description="Version of the generator script or model")
    source_reference_ids: list[str] = Field(default_factory=list, description="IDs of canonical assets or references used")
    prompt_version: str | None = Field(default=None, description="Prompt version identifier if generated via text prompt")
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc), description="Generation timestamp")
    generation_attempt: int = Field(default=1, description="Sequential attempt count for this request")
    parent_candidate_ids: list[str] = Field(default_factory=list, description="Candidate IDs preceding this regeneration")
    profile_id: str | None = Field(default=None, description="Visual consistency profile identifier (Phase 6A)")
    strategy_version: str | None = Field(default=None, description="Generation strategy semantic version")
    prompt_hash: str | None = Field(default=None, description="SHA-256 hash of the generated prompt text")


class ConsistencyValidationResult(BaseModel):
    """Deterministic contract verification results for an asset candidate."""
    character_identity: bool = True
    face_similarity: bool = True
    body_proportions: bool = True
    clothing: bool = True
    hairstyle: bool = True
    visual_style: bool = True
    passed: bool = True
    details: list[str] = Field(default_factory=list, description="Descriptive validation log entries or error reasons")


class MouthReplacementRegion(BaseModel):
    """Bounding region on base character canvas where the original resting mouth was neutralized."""
    model_config = ConfigDict(frozen=True)

    x: int = Field(..., description="Top-left X coordinate on canvas")
    y: int = Field(..., description="Top-left Y coordinate on canvas")
    width: int = Field(..., gt=0, description="Region width in pixels")
    height: int = Field(..., gt=0, description="Region height in pixels")

    @property
    def bounds(self) -> tuple[int, int, int, int]:
        """Half-open bounding box (x1, y1, x2, y2) with x2, y2 exclusive."""
        return (self.x, self.y, self.x + self.width, self.y + self.height)


class AnimationBaseMetadata(BaseModel):
    """Structural animation readiness geometry for an ANIMATION_BASE visual asset."""
    model_config = ConfigDict(frozen=True)

    mouth_placement: MouthPlacement
    mouth_replacement_region: MouthReplacementRegion

    def validate_within_canvas(self, canvas_width: int, canvas_height: int) -> list[str]:
        """Validates that mouth_placement and mouth_replacement_region are contained within canvas dimensions."""
        errors: list[str] = []
        px1, py1, px2, py2 = self.mouth_placement.bounds
        if px1 < 0 or py1 < 0 or px2 > canvas_width or py2 > canvas_height:
            errors.append(
                f"MouthPlacement bounds ({px1}, {py1}, {px2}, {py2}) exceed canvas dimensions ({canvas_width}, {canvas_height})."
            )
        rx1, ry1, rx2, ry2 = self.mouth_replacement_region.bounds
        if rx1 < 0 or ry1 < 0 or rx2 > canvas_width or ry2 > canvas_height:
            errors.append(
                f"MouthReplacementRegion bounds ({rx1}, {ry1}, {rx2}, {ry2}) exceed canvas dimensions ({canvas_width}, {canvas_height})."
            )
        return errors


class VisualAsset(BaseModel):
    """Filesystem-backed visual asset registered in the production library.

    IMMUTABILITY INVARIANT:
    Approved VisualAsset records are strictly immutable (frozen=True).
    Corrections or modifications create a new version/asset; they never mutate
    an approved production asset in-place.
    """
    model_config = ConfigDict(frozen=True)

    asset_id: str = Field(..., description="Unique identifier for the visual asset.", min_length=1)
    version: str = Field(default="v1", description="Semantic version of the asset.")
    asset_type: VisualAssetType = Field(..., description="Constrained category of the asset.")
    scope: AssetScope = Field(..., description="Mandatory scope: AssetScope.REUSABLE or AssetScope.STORY_SPECIFIC.")
    story_id: str | None = Field(default=None, description="Story identifier. Must be None for REUSABLE, non-empty for STORY_SPECIFIC.")
    character_id: str | None = Field(default=None, description="Associated canonical character ID if character-related.")
    parent_reference_id: str | None = Field(default=None, description="Reference asset ID this asset is derived from.")
    expression: str | None = Field(default=None, description="Expression tag if applicable.")
    pose: str | None = Field(default=None, description="Pose tag if applicable.")
    dependencies: list[AssetReference] = Field(default_factory=list, description="Prerequisite assets required alongside this asset.")
    asset_path: Path = Field(..., description="Filesystem path to the asset image.")
    provenance: CandidateProvenance | None = Field(default=None, description="Lineage metadata.")
    status: ApprovalStatus = Field(default=ApprovalStatus.APPROVED, description="Production assets must be APPROVED.")
    animation_metadata: AnimationBaseMetadata | None = Field(
        default=None,
        description="Mandatory geometry metadata for ANIMATION_BASE assets.",
    )

    @model_validator(mode="after")
    def validate_scope_and_story_id(self) -> "VisualAsset":
        if self.scope == AssetScope.REUSABLE and self.story_id is not None:
            raise ValueError("REUSABLE assets must not have a story_id (must be None).")
        if self.scope == AssetScope.STORY_SPECIFIC and not self.story_id:
            raise ValueError("STORY_SPECIFIC assets must specify a non-empty story_id.")
        if self.asset_type == VisualAssetType.ANIMATION_BASE:
            if not self.parent_reference_id:
                raise ValueError("ANIMATION_BASE assets must specify parent_reference_id pointing to canonical reference.")
            if not self.animation_metadata:
                raise ValueError("ANIMATION_BASE assets must provide animation_metadata.")
        return self


class AssetRequirement(BaseModel):
    """Specification of a visual asset required by a scene or story."""
    asset_type: VisualAssetType = Field(..., description="Category of required visual asset.")
    character_id: str | None = Field(default=None, description="Canonical character ID if character-related.")
    expression: str | None = Field(default=None, description="Specific expression requested.")
    pose: str | None = Field(default=None, description="Specific pose requested.")
    scope: AssetScope = Field(..., description="Mandatory scope: AssetScope.REUSABLE or AssetScope.STORY_SPECIFIC.")
    story_id: str | None = Field(default=None, description="Story identifier. Must be None for REUSABLE, non-empty for STORY_SPECIFIC.")
    dependencies: list[str] = Field(default_factory=list, description="IDs of prerequisite assets.")
    version: str | None = Field(default=None, description="Specific version requested, or None for latest approved.")

    @model_validator(mode="after")
    def validate_scope_and_story_id(self) -> "AssetRequirement":
        if self.scope == AssetScope.REUSABLE and self.story_id is not None:
            raise ValueError("REUSABLE requirements must not have a story_id (must be None).")
        if self.scope == AssetScope.STORY_SPECIFIC and not self.story_id:
            raise ValueError("STORY_SPECIFIC requirements must specify a non-empty story_id.")
        return self


class ResolutionResult(BaseModel):
    """Result of attempting to resolve an AssetRequirement against the library."""
    status: ResolutionStatus = Field(..., description="FOUND, PARTIAL, or NOT_FOUND.")
    matched_asset: VisualAsset | None = Field(default=None, description="The resolved approved asset if found.")
    missing_dependencies: list[str] = Field(default_factory=list, description="Unresolved prerequisite asset IDs.")


class AssetCandidate(BaseModel):
    """An unapproved candidate visual asset generated for human review."""
    candidate_id: str = Field(..., description="Candidate identifier ({request_id}_cand_{attempt}_{idx}).")
    asset_path: Path = Field(..., description="Filesystem path to the candidate image file.")
    provenance: CandidateProvenance = Field(..., description="Detailed provenance of candidate generation.")
    validation: ConsistencyValidationResult = Field(..., description="Deterministic consistency check results.")


class AssetRequest(BaseModel):
    """Formal request to generate visual assets when requirements are not satisfied."""
    request_id: str = Field(..., description="Unique request identifier (e.g. REQ_001).", min_length=1)
    scope: AssetScope = Field(..., description="Mandatory scope for requested asset.")
    story_id: str | None = Field(default=None, description="Story identifier. Must be None for REUSABLE, non-empty for STORY_SPECIFIC.")
    asset_type: VisualAssetType = Field(..., description="Category of requested asset.")
    character_id: str | None = Field(default=None, description="Associated canonical character ID.")
    expression: str | None = Field(default=None, description="Requested expression.")
    pose: str | None = Field(default=None, description="Requested pose.")
    parent_reference_id: str | None = Field(default=None, description="Canonical parent reference asset.")
    locked_properties: list[str] = Field(default_factory=list, description="Invariant constraints that must not vary.")
    allowed_properties: list[str] = Field(default_factory=list, description="Allowed variation dimensions.")
    dependencies: list[str] = Field(default_factory=list, description="Dependent asset IDs.")
    status: ApprovalStatus = Field(default=ApprovalStatus.REQUESTED, description="Current lifecycle state.")
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc), description="Creation timestamp.")

    @model_validator(mode="after")
    def validate_scope_and_story_id(self) -> "AssetRequest":
        if self.scope == AssetScope.REUSABLE and self.story_id is not None:
            raise ValueError("REUSABLE requests must not have a story_id (must be None).")
        if self.scope == AssetScope.STORY_SPECIFIC and not self.story_id:
            raise ValueError("STORY_SPECIFIC requests must specify a non-empty story_id.")
        return self


class AssetReviewPackage(BaseModel):
    """Package presented to human reviewer containing request, candidates, and review status."""
    request: AssetRequest = Field(..., description="Originating asset request.")
    candidates: list[AssetCandidate] = Field(default_factory=list, description="Generated candidate options.")
    selected_candidate_id: str | None = Field(default=None, description="ID of candidate chosen by reviewer.")
    resulting_asset_id: str | None = Field(default=None, description="Final assigned asset_id upon approval.")
    reviewer_notes: str | None = Field(default=None, description="Feedback or instructions from human reviewer.")
    status: ApprovalStatus = Field(default=ApprovalStatus.HUMAN_REVIEW, description="Review package status.")


class HumanReviewDecision(BaseModel):
    """Structured decision submitted by human reviewer."""
    decision: HumanDecision = Field(..., description="APPROVE, REJECT, REGENERATE, or MODIFY.")
    selected_candidate_id: str | None = Field(default=None, description="Required if decision is APPROVE.")
    notes: str | None = Field(default=None, description="Human reviewer notes, critique, or rationale.")
    modifications: dict[str, Any] | None = Field(default=None, description="Parameter modifications if decision is MODIFY.")


class VisualPlan(BaseModel):
    """Declarative description of what should appear in a video scene.

    This model references visual requirements and rendering instructions.
    It does not generate, download, resolve, or render visual assets.
    """
    scene_id: str = Field(..., description="Direct reference correlating to VideoScene.scene_id.", min_length=1)
    assets: list[VisualAsset] = Field(default_factory=list, description="Visual assets required for the scene.")
    primary_asset: str | None = Field(default=None, description="Dominant visual asset identifier.")
    motion: VisualMotion = Field(default=VisualMotion.STATIC, description="Motion instruction for the scene.")
    caption: str | None = Field(default=None, description="Display-only on-screen text; never replaces or modifies dialogue.")
    epistemic_marker: ClaimVerificationStatus | None = Field(
        default=None,
        description=(
            "Factual status supplied by upstream newsroom data (VERIFIED, PROBABLE, DISPUTED, UNSUPPORTED). "
            "Never inferred by the visual layer. None means no marker specified, NOT VERIFIED."
        ),
    )


class AssetManifest(BaseModel):
    """Manifest describing prepared visual assets for downstream rendering."""
    story_id: str | None = Field(default=None, description="Optional story identifier associated with this manifest.")
    assets: list[AssetReference] = Field(default_factory=list, description="Declarative asset references.")
    canonical_versions: dict[str, str] = Field(default_factory=dict, description="Versions of canonical assets employed.")

    @field_validator("assets", mode="before")
    @classmethod
    def coerce_assets(cls, v: Any) -> Any:
        """Coerce VisualAsset instances to AssetReference if provided directly."""
        if isinstance(v, list):
            coerced = []
            for item in v:
                if isinstance(item, VisualAsset):
                    coerced.append(
                        AssetReference(
                            asset_id=item.asset_id,
                            version=item.version,
                            asset_type=item.asset_type,
                        )
                    )
                else:
                    coerced.append(item)
            return coerced
        return v


class IdentityPreservationReport(BaseModel):
    """Structured audit verification of an animation-ready derived asset against its source.
    
    Proves structural invariance ("did we modify ONLY the declared region?"), separating
    technical identity preservation from subjective aesthetic acceptance.
    """
    model_config = ConfigDict(frozen=True)

    dimensions_match: bool = Field(..., description="True if width and height match source image exactly.")
    mode_match: bool = Field(..., description="True if PIL color modes match (e.g. RGBA).")
    source_dimensions: tuple[int, int] = Field(..., description="Dimensions of source canonical reference (width, height).")
    base_dimensions: tuple[int, int] = Field(..., description="Dimensions of derived animation base (width, height).")
    source_mode: str = Field(..., description="Image mode of source image.")
    base_mode: str = Field(..., description="Image mode of base image.")
    declared_replacement_region: MouthReplacementRegion = Field(..., description="The declared region where mouth was neutralized.")
    outside_region_pixel_count: int = Field(..., ge=0, description="Total pixels outside declared region.")
    outside_region_mismatches: int = Field(..., ge=0, description="Pixel value mismatches outside declared region (must be 0).")
    inside_region_pixel_count: int = Field(..., ge=0, description="Total pixels inside declared region.")
    inside_region_modified_pixels: int = Field(..., ge=0, description="Number of modified pixels inside region (must be > 0).")
    actual_modified_bounding_box: tuple[int, int, int, int] | None = Field(
        default=None,
        description="Half-open bounding box (x1, y1, x2, y2) of all modified pixels across the entire canvas.",
    )
    contained_within_declared_region: bool = Field(..., description="True if all modified pixels are inside declared bounds.")
    error_details: list[str] = Field(default_factory=list)
    passed: bool = Field(..., description="True if all structural preservation checks succeed.")

    @model_validator(mode="after")
    def validate_passed_coherence(self) -> "IdentityPreservationReport":
        expected_passed = (
            self.dimensions_match
            and self.mode_match
            and self.outside_region_mismatches == 0
            and self.inside_region_modified_pixels > 0
            and self.contained_within_declared_region
        )
        if self.passed != expected_passed:
            raise ValueError(
                f"IdentityPreservationReport.passed ({self.passed}) is inconsistent with component checks: "
                f"expected {expected_passed}."
            )
        return self


class ProductionAssetContext(BaseModel):
    """Explicit authorization manifest representing the exact assets authorized for a production run.

    INVARIANTS:
    - Zero filesystem discovery: operates purely on the already-resolved/authorized asset dictionary.
    - All assets in canonical_characters and animation_bases must exist in authorized_assets.
    - All animation_bases must be of type ANIMATION_BASE and carry animation_metadata.
    - Contradictory or disconnected mappings are rejected.
    """
    model_config = ConfigDict(frozen=True)

    production_id: str = Field(..., description="Unique production job/run identifier.")
    story_id: str = Field(..., description="Story identifier.")
    authorized_assets: dict[str, VisualAsset] = Field(default_factory=dict, description="asset_id -> VisualAsset")
    canonical_characters: dict[str, str] = Field(default_factory=dict, description="canonical_character_id -> asset_id")
    animation_bases: dict[str, str] = Field(default_factory=dict, description="canonical_character_id -> animation_base_asset_id")

    @model_validator(mode="after")
    def validate_internal_consistency(self) -> "ProductionAssetContext":
        # 1. Verify canonical characters
        for char_id, asset_id in self.canonical_characters.items():
            if asset_id not in self.authorized_assets:
                raise ValueError(
                    f"Canonical character '{char_id}' maps to asset '{asset_id}', "
                    "which is not present in authorized_assets."
                )
            asset = self.authorized_assets[asset_id]
            if asset.character_id != char_id:
                raise ValueError(
                    f"Asset '{asset_id}' character_id '{asset.character_id}' does not match canonical character '{char_id}'."
                )

        # 2. Verify animation bases (defense-in-depth)
        for char_id, base_id in self.animation_bases.items():
            if base_id not in self.authorized_assets:
                raise ValueError(
                    f"Animation base '{base_id}' for character '{char_id}' not in authorized_assets."
                )
            base_asset = self.authorized_assets[base_id]
            if base_asset.asset_type != VisualAssetType.ANIMATION_BASE:
                raise ValueError(
                    f"Animation base asset '{base_id}' must have asset_type='animation_base', got '{base_asset.asset_type.value}'."
                )
            if base_asset.character_id != char_id:
                raise ValueError(
                    f"Animation base '{base_id}' character_id '{base_asset.character_id}' does not match canonical character '{char_id}'."
                )
            if base_asset.animation_metadata is None:
                raise ValueError(
                    f"Animation base asset '{base_id}' must carry animation_metadata, but got None."
                )
            if char_id in self.canonical_characters:
                expected_parent = self.canonical_characters[char_id]
                if base_asset.parent_reference_id != expected_parent:
                    raise ValueError(
                        f"Animation base '{base_id}' parent_reference_id '{base_asset.parent_reference_id}' "
                        f"does not match canonical character asset '{expected_parent}'."
                    )
        return self

    def get_asset(self, asset_id: str) -> VisualAsset | None:
        return self.authorized_assets.get(asset_id)

    def require_asset(self, asset_id: str) -> VisualAsset:
        if asset_id not in self.authorized_assets:
            raise KeyError(
                f"Asset '{asset_id}' is not authorized in current ProductionAssetContext (production_id='{self.production_id}')."
            )
        return self.authorized_assets[asset_id]

    def get_character_asset(self, canonical_character_id: str) -> VisualAsset | None:
        asset_id = self.canonical_characters.get(canonical_character_id)
        return self.authorized_assets.get(asset_id) if asset_id else None

    def get_animation_base(self, canonical_character_id: str) -> VisualAsset | None:
        base_id = self.animation_bases.get(canonical_character_id)
        return self.authorized_assets.get(base_id) if base_id else None
