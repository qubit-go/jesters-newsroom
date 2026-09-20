"""Data models for Phase 6C — Story-Driven Visual Requirement Planning.

Architectural Principles:
- Pure Planning Abstraction: VisualRequirement captures story intent, not generated files.
- Separation of Planning Story ID from Asset Scope:
  * planning_story_id: Always present, identifies which story originated the requirement.
  * scope: AssetScope.REUSABLE (underlying asset has story_id=None) or
           AssetScope.STORY_SPECIFIC (underlying asset carries story_id).
- Structured Validation: VisualPlanValidationResult with categorized issues and severities.
- Non-competing models: Uses lightweight adapters to accept canonical story/script models.
"""
from datetime import datetime, timezone
from enum import Enum
from typing import Any
from pydantic import BaseModel, ConfigDict, Field

from video.visuals.models import (
    AssetReference,
    AssetRequirement,
    AssetScope,
    ProductionAssetContext,
    VisualAssetType,
)


class VisualRequirementPriority(str, Enum):
    """Production priority for a visual requirement."""
    REQUIRED = "required"
    IMPORTANT = "important"
    OPTIONAL = "optional"


class VisualRequirementSource(str, Enum):
    """Provenance origin explaining why a visual requirement exists."""
    STORY = "story"
    SCRIPT = "script"
    SCENE_PLAN = "scene_plan"
    CHARACTER_DIRECTION = "character_direction"
    VISUAL_TEMPLATE = "visual_template"
    SYSTEM = "system"


class RequirementDerivation(str, Enum):
    """Classification of whether a requirement was explicitly stated or contextually inferred."""
    EXPLICIT = "explicit"
    INFERRED = "inferred"


class ValidationSeverity(str, Enum):
    """Severity classification for visual plan validation issues."""
    ERROR = "error"
    WARNING = "warning"
    INFO = "info"


class RequirementProvenance(BaseModel):
    """Detailed audit lineage for an individual visual requirement."""
    model_config = ConfigDict(frozen=True)

    source_type: VisualRequirementSource
    source_id: str
    source_version: str | None = None
    source_text_reference: str | None = None
    derivation: RequirementDerivation
    planner_version: str = "v1.0.0"


class SceneVisualContext(BaseModel):
    """Visual context and atmosphere for a scene (intent only, not rendering code)."""
    model_config = ConfigDict(frozen=True)

    scene_id: str
    location: str | None = None
    time_of_day: str | None = None
    mood: str | None = None
    lighting: str | None = None
    camera_direction: str | None = None
    visual_style_id: str | None = None


class VisualRequirement(BaseModel):
    """Story-level visual requirement representing a visual need before library resolution.

    INVARIANT:
    - planning_story_id: Tracks which story originated this requirement during planning.
    - scope: Governs asset durability (REUSABLE vs STORY_SPECIFIC).
    """
    model_config = ConfigDict(frozen=True)

    requirement_id: str = Field(..., description="Deterministic requirement ID ({story}_{scene}_REQ_{idx}).")
    planning_story_id: str = Field(..., description="The story that planned this requirement.")
    scene_id: str = Field(..., description="Scene identifier where this asset is required.")
    source: VisualRequirementSource = Field(..., description="Origin of requirement.")
    priority: VisualRequirementPriority = Field(default=VisualRequirementPriority.REQUIRED)

    asset_type: VisualAssetType = Field(..., description="Category of required visual asset.")
    character_id: str | None = Field(default=None, description="Canonical character ID if character asset.")
    expression: str | None = Field(default=None, description="Requested expression if applicable.")
    pose: str | None = Field(default=None, description="Requested pose if applicable.")

    scope: AssetScope = Field(..., description="Mandatory scope: AssetScope.REUSABLE or AssetScope.STORY_SPECIFIC.")
    dependencies: list[str] = Field(default_factory=list, description="IDs of prerequisite requirements or assets.")

    context: SceneVisualContext | None = Field(default=None, description="Scene visual context.")
    rationale: str | None = Field(default=None, description="Explanation of why this visual is required.")
    derivation: RequirementDerivation = Field(default=RequirementDerivation.EXPLICIT)
    provenance: RequirementProvenance | None = Field(default=None, description="Auditable provenance.")
    entity_id: str | None = Field(default=None, description="Topical/real-world entity ID if story-specific.")
    target_version: str | None = Field(default=None, description="Requested canonical version if specific.")


class SceneVisualPlan(BaseModel):
    """Visual requirement specification for a single scene in a story."""
    model_config = ConfigDict(frozen=True)

    scene_id: str = Field(..., description="Identifier matching originating VideoScene.")
    requirements: list[VisualRequirement] = Field(default_factory=list, description="Visual requirements for scene.")
    visual_continuity_notes: list[str] = Field(default_factory=list, description="Continuity notes across scenes.")


class StoryVisualPlan(BaseModel):
    """Comprehensive visual requirement plan for an entire story."""
    model_config = ConfigDict(frozen=True)

    story_id: str = Field(..., description="Story identifier.")
    story_version: str = Field(default="v1", description="Story version string.")
    scenes: list[SceneVisualPlan] = Field(default_factory=list, description="Sequence of scene visual plans.")
    requirements: list[VisualRequirement] = Field(default_factory=list, description="Story-level requirement list.")
    canonical_versions: dict[str, str] = Field(default_factory=dict, description="Locked canonical character versions.")
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    planner_version: str = Field(default="v1.0.0")


class VisualPlanValidationIssue(BaseModel):
    """A single structured diagnostic issue identified during plan validation."""
    model_config = ConfigDict(frozen=True)

    code: str = Field(..., description="Machine-readable issue code (e.g. ERR_VERSION_MISMATCH).")
    severity: ValidationSeverity = Field(..., description="Severity: ERROR, WARNING, INFO.")
    requirement_id: str | None = Field(default=None, description="Affected requirement ID if applicable.")
    message: str = Field(..., description="Human-readable explanation of the issue.")


class VisualPlanValidationResult(BaseModel):
    """Structured outcome of validating a StoryVisualPlan."""
    model_config = ConfigDict(frozen=True)

    valid: bool = Field(..., description="True if no issues with severity ERROR exist.")
    errors: list[VisualPlanValidationIssue] = Field(default_factory=list)
    warnings: list[VisualPlanValidationIssue] = Field(default_factory=list)
    infos: list[VisualPlanValidationIssue] = Field(default_factory=list)


class VisualPlanResolution(BaseModel):
    """Report summarizing the resolution of a StoryVisualPlan against the VisualAssetLibrary."""
    model_config = ConfigDict(frozen=True)

    story_id: str = Field(..., description="Story identifier.")
    plan: StoryVisualPlan = Field(..., description="The evaluated StoryVisualPlan.")
    resolved_assets: list[AssetReference] = Field(default_factory=list, description="Found and approved assets.")
    partial_requirements: list[VisualRequirement] = Field(default_factory=list, description="Assets found but with missing dependencies.")
    unresolved_requirements: list[VisualRequirement] = Field(default_factory=list, description="Requirements not found in library.")
    generated_request_ids: list[str] = Field(default_factory=list, description="AssetRequest IDs created if explicitly invoked.")
    production_context: ProductionAssetContext | None = Field(default=None, description="Strict ProductionAssetContext for downstream execution.")


# Lightweight Adapter Helper
class StorySceneData(BaseModel):
    """Standardized representation extracted from various canonical newsroom formats."""
    scene_id: str
    speaker: str | None = None
    beat: str | None = None
    dialogue: str | None = None
    visual: str | None = None
    caption: str | None = None
    claim_ids: list[str] = Field(default_factory=list)
    location: str | None = None


def extract_story_data(raw_story: Any, script: Any = None) -> tuple[str, str, list[StorySceneData], list[str]]:
    """Extract (story_id, story_version, scenes, entities) from canonical story/script objects or dicts.

    Supports:
    - JesterVideoScript
    - NewsroomResult
    - SeniorReport
    - dict or custom object with appropriate attributes
    """
    story_id = "STORY_UNKNOWN"
    story_version = "v1"
    entities: list[str] = []
    scenes: list[StorySceneData] = []

    # 1. Inspect raw_story type
    if isinstance(raw_story, dict):
        story_id = raw_story.get("story_id", raw_story.get("id", story_id))
        story_version = raw_story.get("story_version", raw_story.get("version", story_version))
        entities = list(raw_story.get("entities", []))
        if "scenes" in raw_story and isinstance(raw_story["scenes"], list):
            for s in raw_story["scenes"]:
                if isinstance(s, dict):
                    scenes.append(
                        StorySceneData(
                            scene_id=str(s.get("scene_id", f"SCENE-{len(scenes)+1:03d}")),
                            speaker=s.get("speaker"),
                            beat=s.get("beat"),
                            dialogue=s.get("dialogue"),
                            visual=s.get("visual"),
                            caption=s.get("caption"),
                            claim_ids=list(s.get("claim_ids", [])),
                            location=s.get("location"),
                        )
                    )
    elif hasattr(raw_story, "senior_report") and hasattr(raw_story, "video_script"):
        # NewsroomResult
        senior = raw_story.senior_report
        story_id = getattr(senior, "story_id", getattr(senior, "report_id", "STORY_NEWSROOM_001"))
        entities = [c.subject for c in getattr(senior, "claims", []) if getattr(c, "subject", None)]
        if raw_story.video_script:
            script = raw_story.video_script
    elif hasattr(raw_story, "claims"):
        # SeniorReport
        story_id = getattr(raw_story, "story_id", getattr(raw_story, "report_id", "STORY_SENIOR_001"))
        entities = [c.subject for c in raw_story.claims if getattr(c, "subject", None)]

    # 2. Extract from script (JesterVideoScript or similar)
    target_script = script or (raw_story if hasattr(raw_story, "scenes") and not hasattr(raw_story, "senior_report") else None)
    if target_script and hasattr(target_script, "scenes"):
        story_id = getattr(target_script, "title", story_id).replace(" ", "_").upper()
        if not scenes:
            for s in target_script.scenes:
                scenes.append(
                    StorySceneData(
                        scene_id=getattr(s, "scene_id", f"SCENE-{len(scenes)+1:03d}"),
                        speaker=getattr(s.speaker, "value", str(s.speaker)) if getattr(s, "speaker", None) else None,
                        beat=getattr(s.beat, "value", str(s.beat)) if getattr(s, "beat", None) else None,
                        dialogue=getattr(s, "dialogue", None),
                        visual=getattr(s, "visual", None),
                        caption=getattr(s, "caption", None),
                        claim_ids=list(getattr(s, "claim_ids", [])),
                        location=None,
                    )
                )

    if not story_id or story_id == "STORY_UNKNOWN":
        story_id = "STORY_001"

    return story_id, story_version, scenes, entities
