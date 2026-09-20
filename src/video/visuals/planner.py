"""Core Story-Driven Visual Requirement Planner for Phase 6C.

ARCHITECTURAL PRINCIPLES:
- Pure Planning Engine: VisualRequirementPlanner is strictly unaware of VisualAssetLibrary.
- Policy-Driven Extraction: Uses declarative rules and templates rather than hardcoded logic.
- Precedence: Story-specifics > Template defaults > Baseline requirements.
- No Creative Hallucination: Extracts minimum sufficient requirements.
- Story ID vs Scope: planning_story_id captures originating story; to_asset_requirement()
  maps REUSABLE to story_id=None and STORY_SPECIFIC to story_id=planning_story_id.
"""
from typing import Any

from video.visuals.character import CANONICAL_JESTER, CANONICAL_SENIOR
from video.visuals.models import (
    AssetRequirement,
    AssetScope,
    VisualAssetType,
)
from video.visuals.planner_models import (
    RequirementDerivation,
    RequirementProvenance,
    SceneVisualContext,
    SceneVisualPlan,
    StoryVisualPlan,
    VisualPlanValidationResult,
    VisualRequirement,
    VisualRequirementPriority,
    VisualRequirementSource,
    extract_story_data,
)
from video.visuals.planner_validator import validate_story_visual_plan
from video.visuals.planning_policy import (
    DEFAULT_PLANNING_POLICY,
    VisualPlanningPolicy,
    VisualTemplate,
)


def to_asset_requirement(requirement: VisualRequirement) -> AssetRequirement:
    """Convert a story-level VisualRequirement into a Phase 6B AssetRequirement.

    INVARIANT MAPPING:
    - If scope == REUSABLE: AssetRequirement.story_id = None.
    - If scope == STORY_SPECIFIC: AssetRequirement.story_id = requirement.planning_story_id.
    """
    target_story_id = requirement.planning_story_id if requirement.scope == AssetScope.STORY_SPECIFIC else None

    return AssetRequirement(
        asset_type=requirement.asset_type,
        character_id=requirement.character_id,
        expression=requirement.expression,
        pose=requirement.pose,
        scope=requirement.scope,
        story_id=target_story_id,
        dependencies=list(requirement.dependencies),
        version=requirement.target_version,
    )


class VisualRequirementPlanner:
    """Deterministic visual requirement planner translating stories into requirement graphs."""

    def __init__(
        self,
        policy: VisualPlanningPolicy | None = None,
        planner_version: str = "v1.0.0",
    ):
        self.policy = policy or DEFAULT_PLANNING_POLICY
        self.planner_version = planner_version

    def plan_story(
        self,
        story: Any,
        script: Any = None,
        template_name: str | None = None,
    ) -> StoryVisualPlan:
        """Extract a structured, deterministic StoryVisualPlan from story or script data."""
        story_id, story_version, scenes, entities = extract_story_data(story, script=script)

        # Resolve active template
        chosen_template: VisualTemplate = self.policy.templates.get(
            template_name or "STANDARD_7_BEAT",
            self.policy.templates.get("STANDARD_7_BEAT", next(iter(self.policy.templates.values()))),
        )

        canonical_versions = {
            CANONICAL_JESTER.character_id: CANONICAL_JESTER.version,
            CANONICAL_SENIOR.character_id: CANONICAL_SENIOR.version,
        }

        scene_plans: list[SceneVisualPlan] = []
        all_story_requirements: list[VisualRequirement] = []
        story_req_registry: dict[str, VisualRequirement] = {}
        req_counter = 0

        for scene in scenes:
            scene_reqs: list[VisualRequirement] = []
            text_corpus = f"{scene.dialogue or ''} {scene.visual or ''} {scene.caption or ''}".lower()

            # 1. Environment Requirement
            env_id = chosen_template.default_environment
            env_derivation = RequirementDerivation.INFERRED
            env_rationale = f"Default environment from template '{chosen_template.template_name}'."

            # Check explicit location override from scene
            for loc_map in self.policy.location_mappings:
                if any(kw in text_corpus for kw in loc_map.keywords) or (scene.location and any(kw in scene.location.lower() for kw in loc_map.keywords)):
                    env_id = loc_map.environment_asset_id
                    env_derivation = RequirementDerivation.EXPLICIT
                    env_rationale = f"Explicit scene location matched '{env_id}'."
                    break

            req_counter += 1
            env_req_id = f"{story_id}_{scene.scene_id}_REQ_{req_counter:03d}"
            env_req = VisualRequirement(
                requirement_id=env_req_id,
                planning_story_id=story_id,
                scene_id=scene.scene_id,
                source=VisualRequirementSource.SCRIPT if env_derivation == RequirementDerivation.EXPLICIT else VisualRequirementSource.VISUAL_TEMPLATE,
                priority=VisualRequirementPriority.REQUIRED,
                asset_type=VisualAssetType.ENVIRONMENT,
                scope=AssetScope.REUSABLE,
                dependencies=[],
                context=SceneVisualContext(scene_id=scene.scene_id, location=env_id),
                rationale=env_rationale,
                derivation=env_derivation,
                provenance=RequirementProvenance(
                    source_type=VisualRequirementSource.SCRIPT if env_derivation == RequirementDerivation.EXPLICIT else VisualRequirementSource.VISUAL_TEMPLATE,
                    source_id=scene.scene_id,
                    source_version=story_version,
                    source_text_reference=scene.visual or scene.location,
                    derivation=env_derivation,
                    planner_version=self.planner_version,
                ),
            )
            scene_reqs.append(env_req)

            # 2. Character Requirements (Speaker & Variations)
            speaker_key = (scene.speaker or "").upper()
            matched_spk = next(
                (m for m in self.policy.speaker_mappings if m.speaker_key in speaker_key),
                None,
            )

            if matched_spk:
                char_id = matched_spk.character_id
                char_version = matched_spk.canonical_version

                # Determine expression & pose: explicit text first, then beat default, then speaker default
                expr = matched_spk.default_expression
                pose = None
                derivation = RequirementDerivation.INFERRED

                # Check beat defaults from template
                if scene.beat and scene.beat in chosen_template.beat_defaults:
                    beat_def = chosen_template.beat_defaults[scene.beat]
                    expr = beat_def.get("expression", expr)
                    pose = beat_def.get("pose", pose)

                # Check explicit text for expression keywords
                for candidate_expr in ["smug", "outraged", "deadpan", "skeptical", "confused", "incredulous", "laughing", "puzzled"]:
                    if candidate_expr in text_corpus:
                        expr = candidate_expr
                        derivation = RequirementDerivation.EXPLICIT
                        break

                master_ref = f"{char_id}_REF_MASTER"
                req_counter += 1
                char_req_id = f"{story_id}_{scene.scene_id}_REQ_{req_counter:03d}"
                char_req = VisualRequirement(
                    requirement_id=char_req_id,
                    planning_story_id=story_id,
                    scene_id=scene.scene_id,
                    source=VisualRequirementSource.SCRIPT if derivation == RequirementDerivation.EXPLICIT else VisualRequirementSource.VISUAL_TEMPLATE,
                    priority=VisualRequirementPriority.REQUIRED,
                    asset_type=VisualAssetType.CHARACTER_VARIATION,
                    character_id=char_id,
                    expression=expr,
                    pose=pose,
                    scope=AssetScope.REUSABLE,
                    dependencies=[master_ref],
                    target_version=char_version,
                    rationale=f"Character {char_id} performing scene dialogue/action with expression '{expr}'.",
                    derivation=derivation,
                    provenance=RequirementProvenance(
                        source_type=VisualRequirementSource.SCRIPT if derivation == RequirementDerivation.EXPLICIT else VisualRequirementSource.VISUAL_TEMPLATE,
                        source_id=scene.scene_id,
                        source_version=story_version,
                        source_text_reference=scene.visual or scene.dialogue,
                        derivation=derivation,
                        planner_version=self.planner_version,
                    ),
                )
                scene_reqs.append(char_req)

            # 3. Keyword Prop Extraction
            for prop_map in self.policy.keyword_prop_mappings:
                if any(kw in text_corpus for kw in prop_map.keywords):
                    req_counter += 1
                    prop_req_id = f"{story_id}_{scene.scene_id}_REQ_{req_counter:03d}"
                    prop_req = VisualRequirement(
                        requirement_id=prop_req_id,
                        planning_story_id=story_id,
                        scene_id=scene.scene_id,
                        source=VisualRequirementSource.SCRIPT,
                        priority=prop_map.priority,
                        asset_type=VisualAssetType.PROP,
                        scope=prop_map.scope,
                        dependencies=[],
                        rationale=f"Explicit prop mention matching {prop_map.prop_asset_id}.",
                        derivation=RequirementDerivation.EXPLICIT,
                        provenance=RequirementProvenance(
                            source_type=VisualRequirementSource.SCRIPT,
                            source_id=scene.scene_id,
                            source_version=story_version,
                            source_text_reference=scene.visual or scene.dialogue,
                            derivation=RequirementDerivation.EXPLICIT,
                            planner_version=self.planner_version,
                        ),
                    )
                    scene_reqs.append(prop_req)

            # 4. Beat Cards / Epistemic Markers
            if scene.beat:
                for card_map in self.policy.beat_card_mappings:
                    if card_map.beat == scene.beat:
                        req_counter += 1
                        card_req_id = f"{story_id}_{scene.scene_id}_REQ_{req_counter:03d}"
                        card_req = VisualRequirement(
                            requirement_id=card_req_id,
                            planning_story_id=story_id,
                            scene_id=scene.scene_id,
                            source=VisualRequirementSource.VISUAL_TEMPLATE,
                            priority=card_map.priority,
                            asset_type=card_map.asset_type,
                            scope=AssetScope.REUSABLE,
                            dependencies=[],
                            rationale=f"Template card for beat '{scene.beat}'.",
                            derivation=RequirementDerivation.INFERRED,
                            provenance=RequirementProvenance(
                                source_type=VisualRequirementSource.VISUAL_TEMPLATE,
                                source_id=scene.scene_id,
                                source_version=story_version,
                                derivation=RequirementDerivation.INFERRED,
                                planner_version=self.planner_version,
                            ),
                        )
                        scene_reqs.append(card_req)

            # 5. Real-World Topical Entities (Scattered throughout story)
            for entity in entities:
                if entity.lower() in text_corpus:
                    req_counter += 1
                    entity_req_id = f"{story_id}_{scene.scene_id}_REQ_{req_counter:03d}"
                    entity_req = VisualRequirement(
                        requirement_id=entity_req_id,
                        planning_story_id=story_id,
                        scene_id=scene.scene_id,
                        source=VisualRequirementSource.STORY,
                        priority=VisualRequirementPriority.IMPORTANT,
                        asset_type=VisualAssetType.GRAPHIC,
                        scope=AssetScope.STORY_SPECIFIC,  # STRICT: Real-world entities are story-specific
                        entity_id=entity,
                        dependencies=[],
                        rationale=f"Topical real-world entity '{entity}' referenced in story.",
                        derivation=RequirementDerivation.EXPLICIT,
                        provenance=RequirementProvenance(
                            source_type=VisualRequirementSource.STORY,
                            source_id=scene.scene_id,
                            source_version=story_version,
                            source_text_reference=entity,
                            derivation=RequirementDerivation.EXPLICIT,
                            planner_version=self.planner_version,
                        ),
                    )
                    scene_reqs.append(entity_req)

            scene_plans.append(
                SceneVisualPlan(
                    scene_id=scene.scene_id,
                    requirements=scene_reqs,
                    visual_continuity_notes=[],
                )
            )
            all_story_requirements.extend(scene_reqs)

        # ARCHITECTURAL INVARIANT:
        # Asset Deduplication vs. Narrative Occurrence:
        # Every individual SceneVisualPlan (above) retains its full list of requirements (scene_reqs)
        # to ensure downstream scene composition and rendering know what appears in each scene.
        # Deduplication occurs strictly at the story dependency level (story_level_requirements) to prevent
        # redundant resolution queries or duplicate requests for the same underlying reusable asset.
        story_level_requirements: list[VisualRequirement] = []
        dedup_keys: set[str] = set()

        for req in all_story_requirements:
            if req.scope == AssetScope.REUSABLE:
                # Key based on semantic identity
                key = f"{req.asset_type.value}:{req.character_id}:{req.expression}:{req.pose}:{req.context.location if req.context else ''}"
                if key not in dedup_keys:
                    dedup_keys.add(key)
                    story_level_requirements.append(req)
            else:
                # Story-specific assets are preserved individually
                story_level_requirements.append(req)

        plan = StoryVisualPlan(
            story_id=story_id,
            story_version=story_version,
            scenes=scene_plans,
            requirements=story_level_requirements,
            canonical_versions=canonical_versions,
            planner_version=self.planner_version,
        )

        # Validate resulting plan
        val_result: VisualPlanValidationResult = validate_story_visual_plan(plan)
        if not val_result.valid:
            error_msgs = "; ".join(e.message for e in val_result.errors)
            raise ValueError(f"Generated StoryVisualPlan failed deterministic validation: {error_msgs}")

        return plan
