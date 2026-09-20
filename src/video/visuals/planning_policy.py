"""Declarative Planning Policies, Rules, and Templates for Phase 6C.

Architectural Guarantees:
- Declarative Policies: Interpretation rules are data-driven policies rather than hardcoded logic.
- Precedence Hierarchy: Story specifics > Template defaults > Baseline requirements.
- Extensibility: Custom policies can be plugged in without modifying the core planner.
"""
from typing import Any
from pydantic import BaseModel, ConfigDict, Field

from video.visuals.models import AssetScope, VisualAssetType
from video.visuals.planner_models import VisualRequirementPriority


class SpeakerCharacterMapping(BaseModel):
    """Maps a spoken speaker identity to a canonical character."""
    model_config = ConfigDict(frozen=True)

    speaker_key: str
    character_id: str
    canonical_version: str = "v1"
    default_expression: str | None = None
    default_pose: str | None = None


class KeywordPropMapping(BaseModel):
    """Declarative keyword match triggering a prop requirement."""
    model_config = ConfigDict(frozen=True)

    keywords: list[str]
    prop_asset_id: str
    scope: AssetScope = AssetScope.REUSABLE
    priority: VisualRequirementPriority = VisualRequirementPriority.IMPORTANT


class BeatCardMapping(BaseModel):
    """Maps narrative beats or scene features to graphics/cards/markers."""
    model_config = ConfigDict(frozen=True)

    beat: str
    card_asset_id: str
    asset_type: VisualAssetType
    priority: VisualRequirementPriority = VisualRequirementPriority.IMPORTANT


class LocationEnvironmentMapping(BaseModel):
    """Maps scene location keywords to environment assets."""
    model_config = ConfigDict(frozen=True)

    keywords: list[str]
    environment_asset_id: str
    scope: AssetScope = AssetScope.REUSABLE


class VisualTemplate(BaseModel):
    """Declarative visual template providing structural defaults for story formats."""
    model_config = ConfigDict(frozen=True)

    template_name: str
    default_environment: str = "ENV_NEWSROOM_001"
    default_props: list[str] = Field(default_factory=list)
    default_cards: list[str] = Field(default_factory=list)
    beat_defaults: dict[str, dict[str, Any]] = Field(default_factory=dict)


class VisualPlanningPolicy(BaseModel):
    """Configurable collection of declarative rules and templates governing requirement extraction."""
    model_config = ConfigDict(frozen=True)

    policy_id: str = "DEFAULT_NEWSROOM_POLICY"
    speaker_mappings: list[SpeakerCharacterMapping] = Field(default_factory=list)
    keyword_prop_mappings: list[KeywordPropMapping] = Field(default_factory=list)
    beat_card_mappings: list[BeatCardMapping] = Field(default_factory=list)
    location_mappings: list[LocationEnvironmentMapping] = Field(default_factory=list)
    templates: dict[str, VisualTemplate] = Field(default_factory=dict)


# Standard Declarative Templates
TEMPLATES_REGISTRY: dict[str, VisualTemplate] = {
    "STANDARD_7_BEAT": VisualTemplate(
        template_name="STANDARD_7_BEAT",
        default_environment="ENV_NEWSROOM_001",
        default_props=[],
        default_cards=["CARD_LOWER_THIRD_001"],
        beat_defaults={
            "HOOK": {"primary_speaker": "JESTER_001", "expression": "smug"},
            "LEAD_FACT": {"primary_speaker": "SENIOR_001", "expression": "deadpan"},
            "REACTION": {"primary_speaker": "JESTER_001", "expression": "outraged"},
            "CONTEXT_DISPUTE": {"primary_speaker": "SENIOR_001", "expression": "skeptical"},
            "INTERPRETATION": {"primary_speaker": "JESTER_001", "expression": "confused"},
            "TAKEAWAY": {"primary_speaker": "SENIOR_001", "expression": "deadpan"},
            "PUNCHLINE": {"primary_speaker": "JESTER_001", "expression": "smug"},
        },
    ),
    "NEWSROOM_REACTION": VisualTemplate(
        template_name="NEWSROOM_REACTION",
        default_environment="ENV_NEWSROOM_001",
        default_props=["PROP_MICROPHONE_001"],
        default_cards=["CARD_LOWER_THIRD_001"],
    ),
    "FIELD_REPORT": VisualTemplate(
        template_name="FIELD_REPORT",
        default_environment="ENV_STREET_001",
        default_props=["PROP_MICROPHONE_001"],
        default_cards=["CARD_LOWER_THIRD_001"],
    ),
    "BREAKING_NEWS": VisualTemplate(
        template_name="BREAKING_NEWS",
        default_environment="ENV_NEWSROOM_001",
        default_props=["PROP_NEWSPAPER_001"],
        default_cards=["CARD_LOWER_THIRD_001", "MARKER_VERIFIED_001"],
    ),
    "INTERVIEW": VisualTemplate(
        template_name="INTERVIEW",
        default_environment="ENV_NEWSROOM_001",
        default_props=["PROP_MICROPHONE_001"],
        default_cards=[],
    ),
    "OPINION_MONOLOGUE": VisualTemplate(
        template_name="OPINION_MONOLOGUE",
        default_environment="ENV_NEWSROOM_001",
        default_props=[],
        default_cards=[],
    ),
    "EXPLAINER": VisualTemplate(
        template_name="EXPLAINER",
        default_environment="ENV_NEWSROOM_001",
        default_props=[],
        default_cards=["CARD_LOWER_THIRD_001"],
    ),
}

DEFAULT_PLANNING_POLICY = VisualPlanningPolicy(
    policy_id="DEFAULT_NEWSROOM_POLICY",
    speaker_mappings=[
        SpeakerCharacterMapping(
            speaker_key="JESTER",
            character_id="JESTER_001",
            canonical_version="v1",
            default_expression="smug",
            default_pose="anchor_desk_neutral",
        ),
        SpeakerCharacterMapping(
            speaker_key="SENIOR",
            character_id="SENIOR_001",
            canonical_version="v1",
            default_expression="deadpan",
            default_pose="anchor_desk_formal",
        ),
    ],
    keyword_prop_mappings=[
        KeywordPropMapping(
            keywords=["newspaper", "gazette", "printed record", "headline", "receipts"],
            prop_asset_id="PROP_NEWSPAPER_001",
            scope=AssetScope.REUSABLE,
            priority=VisualRequirementPriority.IMPORTANT,
        ),
        KeywordPropMapping(
            keywords=["microphone", "mic", "interview"],
            prop_asset_id="PROP_MICROPHONE_001",
            scope=AssetScope.REUSABLE,
            priority=VisualRequirementPriority.IMPORTANT,
        ),
    ],
    beat_card_mappings=[
        BeatCardMapping(
            beat="HOOK",
            card_asset_id="CARD_LOWER_THIRD_001",
            asset_type=VisualAssetType.CARD,
            priority=VisualRequirementPriority.OPTIONAL,
        ),
        BeatCardMapping(
            beat="LEAD_FACT",
            card_asset_id="CARD_LOWER_THIRD_001",
            asset_type=VisualAssetType.CARD,
            priority=VisualRequirementPriority.IMPORTANT,
        ),
    ],
    location_mappings=[
        LocationEnvironmentMapping(
            keywords=["street", "outside", "field", "protest", "avenue", "road"],
            environment_asset_id="ENV_STREET_001",
            scope=AssetScope.REUSABLE,
        ),
        LocationEnvironmentMapping(
            keywords=["newsroom", "studio", "anchor desk", "broadcast", "desk"],
            environment_asset_id="ENV_NEWSROOM_001",
            scope=AssetScope.REUSABLE,
        ),
    ],
    templates=TEMPLATES_REGISTRY,
)
