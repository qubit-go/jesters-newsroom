"""Unit and integration tests for Phase 6C: Story-Driven Visual Requirement Planning."""
from pathlib import Path
import pytest

from newsroom.models import (
    JesterVideoScript,
    VideoBeat,
    VideoFormat,
    VideoScene,
    VideoSpeaker,
)
from video.visuals import (
    ApprovalStatus,
    AssetReference,
    AssetRequirement,
    AssetScope,
    DEFAULT_PLANNING_POLICY,
    RequirementDerivation,
    SceneVisualPlan,
    StoryVisualPlan,
    ValidationSeverity,
    VisualAssetLibrary,
    VisualAssetType,
    VisualPlanResolution,
    VisualPlanValidationResult,
    VisualPlanningPolicy,
    VisualPlanningService,
    VisualRequirement,
    VisualRequirementPlanner,
    VisualRequirementPriority,
    VisualRequirementSource,
    VisualTemplate,
    to_asset_requirement,
    validate_story_visual_plan,
)


# ==============================================================================
# 1. Basic Story Planning & Determinism
# ==============================================================================

def test_basic_story_planning():
    """Verify that a story with two scenes produces a valid, deterministic StoryVisualPlan."""
    planner = VisualRequirementPlanner()
    story_data = {
        "story_id": "STORY_CANNABIS_001",
        "story_version": "v1",
        "scenes": [
            {
                "scene_id": "SCENE-001",
                "speaker": "JESTER",
                "beat": "HOOK",
                "dialogue": "Hold onto your bongs, folks! The internet is at it again.",
                "visual": "Jester at anchor desk holding newspaper headline.",
            },
            {
                "scene_id": "SCENE-002",
                "speaker": "SENIOR",
                "beat": "LEAD_FACT",
                "dialogue": "Official legislative records confirm the NDPS Act remains governing law.",
                "visual": "Senior correspondent deadpan at anchor desk.",
            },
        ],
    }

    plan = planner.plan_story(story_data)
    assert plan.story_id == "STORY_CANNABIS_001"
    assert len(plan.scenes) == 2
    assert plan.scenes[0].scene_id == "SCENE-001"
    assert plan.scenes[1].scene_id == "SCENE-002"
    assert len(plan.requirements) > 0


def test_planner_determinism():
    """Verify that same story input and planner version produce identical requirement IDs and plans."""
    planner = VisualRequirementPlanner()
    story_data = {
        "story_id": "STORY_DETERMINISM_TEST",
        "story_version": "v1",
        "scenes": [
            {
                "scene_id": "SCENE-001",
                "speaker": "JESTER",
                "beat": "HOOK",
                "dialogue": "Testing determinism.",
                "visual": "Jester smiling at desk with microphone.",
            }
        ],
    }

    plan1 = planner.plan_story(story_data)
    plan2 = planner.plan_story(story_data)

    reqs1 = [r.requirement_id for r in plan1.requirements]
    reqs2 = [r.requirement_id for r in plan2.requirements]
    assert reqs1 == reqs2
    assert len(reqs1) > 0


# ==============================================================================
# 2. Explicit vs. Inferred Requirement Extraction
# ==============================================================================

def test_explicit_requirement_extraction():
    """Verify explicit scene visual mentions (newspaper, microphone) produce explicit requirements."""
    planner = VisualRequirementPlanner()
    story_data = {
        "story_id": "STORY_EXPLICIT_TEST",
        "scenes": [
            {
                "scene_id": "SCENE-001",
                "speaker": "JESTER",
                "beat": "HOOK",
                "dialogue": "Look at this printed newspaper!",
                "visual": "Jester holding up printed newspaper and speaking into microphone.",
            }
        ],
    }

    plan = planner.plan_story(story_data)
    prop_reqs = [r for r in plan.scenes[0].requirements if r.asset_type == VisualAssetType.PROP]
    assert len(prop_reqs) == 2

    # Verify explicit derivation and source
    for p in prop_reqs:
        assert p.derivation == RequirementDerivation.EXPLICIT
        assert p.source == VisualRequirementSource.SCRIPT
        assert p.provenance is not None
        assert p.provenance.derivation == RequirementDerivation.EXPLICIT


def test_inferred_requirement_extraction():
    """Verify template defaults produce inferred contextual requirements."""
    planner = VisualRequirementPlanner()
    story_data = {
        "story_id": "STORY_INFERRED_TEST",
        "scenes": [
            {
                "scene_id": "SCENE-001",
                "speaker": "SENIOR",
                "beat": "LEAD_FACT",
                "dialogue": "Official facts here.",
                "visual": "Anchor speaking.",  # No explicit environment mentioned
            }
        ],
    }

    plan = planner.plan_story(story_data)
    env_reqs = [r for r in plan.scenes[0].requirements if r.asset_type == VisualAssetType.ENVIRONMENT]
    assert len(env_reqs) == 1
    assert env_reqs[0].derivation == RequirementDerivation.INFERRED
    assert env_reqs[0].source == VisualRequirementSource.VISUAL_TEMPLATE


def test_no_creative_hallucination():
    """Verify planner extracts minimum sufficient requirements without inventing unmentioned elements."""
    planner = VisualRequirementPlanner()
    story_data = {
        "story_id": "STORY_MINIMAL",
        "scenes": [
            {
                "scene_id": "SCENE-001",
                "speaker": "JESTER",
                "beat": "HOOK",
                "dialogue": "The government passed a rule.",
                "visual": "Jester talking.",
            }
        ],
    }

    plan = planner.plan_story(story_data)
    req_types = [r.asset_type for r in plan.scenes[0].requirements]

    # Must NOT contain hallucinated government building, flag, crowds, or random props
    assert VisualAssetType.PROP not in req_types
    assert len(plan.scenes[0].requirements) <= 3  # Environment + Character + optional Card


# ==============================================================================
# 3. Character Continuity & Locked Variation Integrity
# ==============================================================================

def test_character_continuity_across_scenes():
    """Verify same character retains canonical identity (JESTER_001 v1) across multiple scenes."""
    planner = VisualRequirementPlanner()
    story_data = {
        "story_id": "STORY_CONTINUITY_TEST",
        "scenes": [
            {"scene_id": "SCENE-001", "speaker": "JESTER", "beat": "HOOK", "dialogue": "One", "visual": "Jester"},
            {"scene_id": "SCENE-002", "speaker": "SENIOR", "beat": "LEAD_FACT", "dialogue": "Two", "visual": "Senior"},
            {"scene_id": "SCENE-003", "speaker": "JESTER", "beat": "REACTION", "dialogue": "Three", "visual": "Jester"},
        ],
    }

    plan = planner.plan_story(story_data)
    jester_reqs = [r for r in plan.requirements if r.character_id == "JESTER_001"]
    assert len(jester_reqs) >= 1
    for req in jester_reqs:
        assert req.character_id == "JESTER_001"
        assert req.target_version == "v1"


def test_version_continuity_validation():
    """Verify validator emits ERROR when a character flips canonical version across scenes without override."""
    req1 = VisualRequirement(
        requirement_id="REQ_001",
        planning_story_id="STORY_TEST",
        scene_id="SCENE-001",
        source=VisualRequirementSource.SCRIPT,
        priority=VisualRequirementPriority.REQUIRED,
        asset_type=VisualAssetType.CHARACTER_VARIATION,
        character_id="JESTER_001",
        target_version="v1",
        scope=AssetScope.REUSABLE,
    )
    req2 = VisualRequirement(
        requirement_id="REQ_002",
        planning_story_id="STORY_TEST",
        scene_id="SCENE-002",
        source=VisualRequirementSource.SCRIPT,
        priority=VisualRequirementPriority.REQUIRED,
        asset_type=VisualAssetType.CHARACTER_VARIATION,
        character_id="JESTER_001",
        target_version="v2",  # Version flipped from v1 to v2!
        scope=AssetScope.REUSABLE,
    )

    plan = StoryVisualPlan(
        story_id="STORY_TEST",
        scenes=[
            SceneVisualPlan(scene_id="SCENE-001", requirements=[req1]),
            SceneVisualPlan(scene_id="SCENE-002", requirements=[req2]),
        ],
        requirements=[req1, req2],
    )

    val_res: VisualPlanValidationResult = validate_story_visual_plan(plan)
    assert val_res.valid is False
    assert any(e.code == "ERR_CHAR_VERSION_MISMATCH" for e in val_res.errors)


# ==============================================================================
# 4. Scope, Namespace & Entity Isolation
# ==============================================================================

def test_story_specific_namespace():
    """Verify story-specific requirements carry planning_story_id and map correctly."""
    req = VisualRequirement(
        requirement_id="STORY_001_SCENE_001_REQ_001",
        planning_story_id="STORY_PARLIAMENT_DEBATE",
        scene_id="SCENE-001",
        source=VisualRequirementSource.STORY,
        priority=VisualRequirementPriority.IMPORTANT,
        asset_type=VisualAssetType.GRAPHIC,
        scope=AssetScope.STORY_SPECIFIC,
        entity_id="MP_SPECIAL_GUEST",
    )

    asset_req = to_asset_requirement(req)
    assert asset_req.scope == AssetScope.STORY_SPECIFIC
    assert asset_req.story_id == "STORY_PARLIAMENT_DEBATE"


def test_reusable_namespace():
    """Verify reusable requirements map to AssetRequirement with story_id=None."""
    req = VisualRequirement(
        requirement_id="STORY_001_SCENE_001_REQ_002",
        planning_story_id="STORY_PARLIAMENT_DEBATE",
        scene_id="SCENE-001",
        source=VisualRequirementSource.SCRIPT,
        priority=VisualRequirementPriority.REQUIRED,
        asset_type=VisualAssetType.ENVIRONMENT,
        scope=AssetScope.REUSABLE,
    )

    asset_req = to_asset_requirement(req)
    assert asset_req.scope == AssetScope.REUSABLE
    assert asset_req.story_id is None


def test_real_world_entity_isolation():
    """Verify real-world entity tagged in story is scoped STORY_SPECIFIC, and rejects REUSABLE scope."""
    # 1. Properly isolated entity passes validation
    req_valid = VisualRequirement(
        requirement_id="REQ_VALID_ENTITY",
        planning_story_id="STORY_001",
        scene_id="SCENE-001",
        source=VisualRequirementSource.STORY,
        priority=VisualRequirementPriority.IMPORTANT,
        asset_type=VisualAssetType.GRAPHIC,
        scope=AssetScope.STORY_SPECIFIC,
        entity_id="PRIME_MINISTER_OFFICE",
    )
    plan_valid = StoryVisualPlan(
        story_id="STORY_001",
        scenes=[SceneVisualPlan(scene_id="SCENE-001", requirements=[req_valid])],
        requirements=[req_valid],
    )
    assert validate_story_visual_plan(plan_valid).valid is True

    # 2. Entity incorrectly marked REUSABLE fails validation
    req_polluted = VisualRequirement(
        requirement_id="REQ_POLLUTED_ENTITY",
        planning_story_id="STORY_001",
        scene_id="SCENE-001",
        source=VisualRequirementSource.STORY,
        priority=VisualRequirementPriority.IMPORTANT,
        asset_type=VisualAssetType.GRAPHIC,
        scope=AssetScope.REUSABLE,  # ILLEGAL: topical entity cannot be reusable
        entity_id="PRIME_MINISTER_OFFICE",
    )
    plan_polluted = StoryVisualPlan(
        story_id="STORY_001",
        scenes=[SceneVisualPlan(scene_id="SCENE-001", requirements=[req_polluted])],
        requirements=[req_polluted],
    )
    val_polluted = validate_story_visual_plan(plan_polluted)
    assert val_polluted.valid is False
    assert any(e.code == "ERR_ENTITY_SCOPE_POLLUTION" for e in val_polluted.errors)


# ==============================================================================
# 5. Dependency Graph & Cycle Detection
# ==============================================================================

def test_dependency_graph_and_cycle_detection():
    """Verify circular dependencies in visual requirements are detected and produce validation ERROR."""
    req_a = VisualRequirement(
        requirement_id="REQ_A",
        planning_story_id="STORY_001",
        scene_id="SCENE-001",
        source=VisualRequirementSource.SCRIPT,
        priority=VisualRequirementPriority.REQUIRED,
        asset_type=VisualAssetType.PROP,
        scope=AssetScope.REUSABLE,
        dependencies=["REQ_B"],
    )
    req_b = VisualRequirement(
        requirement_id="REQ_B",
        planning_story_id="STORY_001",
        scene_id="SCENE-001",
        source=VisualRequirementSource.SCRIPT,
        priority=VisualRequirementPriority.REQUIRED,
        asset_type=VisualAssetType.PROP,
        scope=AssetScope.REUSABLE,
        dependencies=["REQ_A"],  # Circular dependency!
    )

    plan = StoryVisualPlan(
        story_id="STORY_001",
        scenes=[SceneVisualPlan(scene_id="SCENE-001", requirements=[req_a, req_b])],
        requirements=[req_a, req_b],
    )

    val_res = validate_story_visual_plan(plan)
    assert val_res.valid is False
    assert any(e.code == "ERR_CIRCULAR_DEPENDENCY" for e in val_res.errors)


# ==============================================================================
# 6. Requirement Deduplication
# ==============================================================================

def test_requirement_deduplication():
    """Verify repeated reusable assets across multiple scenes are deduplicated at story level."""
    planner = VisualRequirementPlanner()
    story_data = {
        "story_id": "STORY_DEDUP_TEST",
        "scenes": [
            {"scene_id": "SCENE-001", "speaker": "JESTER", "beat": "HOOK", "dialogue": "Scene 1", "visual": "Desk"},
            {"scene_id": "SCENE-002", "speaker": "SENIOR", "beat": "LEAD_FACT", "dialogue": "Scene 2", "visual": "Desk"},
            {"scene_id": "SCENE-003", "speaker": "JESTER", "beat": "REACTION", "dialogue": "Scene 3", "visual": "Desk"},
        ],
    }

    plan = planner.plan_story(story_data)

    # INVARIANT: All 3 scenes retain their individual narrative requirement occurrences
    scene_env_req_ids = []
    for s in plan.scenes:
        env_req = next(r for r in s.requirements if r.asset_type == VisualAssetType.ENVIRONMENT)
        assert env_req.context.location == "ENV_NEWSROOM_001"
        scene_env_req_ids.append(env_req.requirement_id)

    # Every scene has its own distinct requirement ID (narrative occurrences are NOT collapsed)
    assert len(scene_env_req_ids) == 3
    assert len(set(scene_env_req_ids)) == 3
    assert "SCENE-001" in scene_env_req_ids[0]
    assert "SCENE-002" in scene_env_req_ids[1]
    assert "SCENE-003" in scene_env_req_ids[2]

    # But story-level asset dependency list deduplicates the reusable environment for library resolution
    story_envs = [r for r in plan.requirements if r.asset_type == VisualAssetType.ENVIRONMENT]
    assert len(story_envs) == 1


# ==============================================================================
# 7. Declarative Visual Templates
# ==============================================================================

def test_declarative_template_behavior():
    """Verify template defaults establish baseline structure and explicit directions override them."""
    planner = VisualRequirementPlanner()

    # 1. FIELD_REPORT template defaults to street environment
    field_story = {
        "story_id": "STORY_FIELD",
        "scenes": [{"scene_id": "SCENE-001", "speaker": "SENIOR", "beat": "LEAD_FACT", "dialogue": "Outside.", "visual": "Anchor speaking"}],
    }
    plan_field = planner.plan_story(field_story, template_name="FIELD_REPORT")
    assert plan_field.requirements[0].context.location == "ENV_STREET_001"

    # 2. Explicit scene location overrides template default
    studio_story = {
        "story_id": "STORY_OVERRIDE",
        "scenes": [{"scene_id": "SCENE-001", "speaker": "SENIOR", "beat": "LEAD_FACT", "dialogue": "Inside.", "visual": "At the newsroom studio desk."}],
    }
    plan_override = planner.plan_story(studio_story, template_name="FIELD_REPORT")
    env_req = next(r for r in plan_override.requirements if r.asset_type == VisualAssetType.ENVIRONMENT)
    assert env_req.context.location == "ENV_NEWSROOM_001"
    assert env_req.derivation == RequirementDerivation.EXPLICIT


# ==============================================================================
# 8. Asset Library Integration & Resolution Engine
# ==============================================================================

def test_reuse_first_resolution_against_foundation_library(tmp_path):
    """Verify that planning_service resolves approved seeded foundation assets as FOUND."""
    library = VisualAssetLibrary(storage_dir=tmp_path / "assets")
    library.seed_foundation_assets()

    planner = VisualRequirementPlanner()
    service = VisualPlanningService(planner=planner, asset_library=library)

    story_data = {
        "story_id": "STORY_RESOLVE_TEST",
        "scenes": [
            {
                "scene_id": "SCENE-001",
                "speaker": "JESTER",
                "beat": "HOOK",
                "dialogue": "Smug opening hook.",
                "visual": "Jester smiling smugly at desk with printed newspaper.",
            }
        ],
    }

    resolution: VisualPlanResolution = service.plan_and_resolve(story_data)
    assert resolution.story_id == "STORY_RESOLVE_TEST"

    # Seeded newsroom environment and newspaper prop should be FOUND
    resolved_ids = [a.asset_id for a in resolution.resolved_assets]
    assert "ENV_NEWSROOM_001" in resolved_ids or "PROP_NEWSPAPER_001" in resolved_ids


def test_missing_assets_reporting_without_auto_generation(tmp_path):
    """Verify that unseeded requirements appear in unresolved_requirements and are NOT auto-generated."""
    library = VisualAssetLibrary(storage_dir=tmp_path / "assets")
    planner = VisualRequirementPlanner()
    service = VisualPlanningService(planner=planner, asset_library=library)

    story_data = {
        "story_id": "STORY_UNSEEDED",
        "scenes": [
            {
                "scene_id": "SCENE-001",
                "speaker": "JESTER",
                "beat": "HOOK",
                "dialogue": "Unseeded prop requirement.",
                "visual": "Jester holding printed newspaper.",
            }
        ],
    }

    # Execute plan_and_resolve
    resolution = service.plan_and_resolve(story_data)

    # Unseeded newspaper should be in unresolved_requirements
    assert len(resolution.unresolved_requirements) > 0

    # Strict invariant: generated_request_ids must be EMPTY (no auto-creation)
    assert len(resolution.generated_request_ids) == 0
    assert len(library._requests) == 0


def test_explicit_create_missing_requests(tmp_path):
    """Verify that create_missing_requests explicitly creates AssetRequests only when deliberately called."""
    library = VisualAssetLibrary(storage_dir=tmp_path / "assets")
    planner = VisualRequirementPlanner()
    service = VisualPlanningService(planner=planner, asset_library=library)

    story_data = {
        "story_id": "STORY_REQUEST_TEST",
        "scenes": [
            {
                "scene_id": "SCENE-001",
                "speaker": "JESTER",
                "beat": "HOOK",
                "dialogue": "Hold onto your bongs!",
                "visual": "Jester at desk with printed newspaper.",
            }
        ],
    }

    resolution = service.plan_and_resolve(story_data)
    assert len(library._requests) == 0

    # Explicit orchestrator action: create requests for missing assets
    created_ids = service.create_missing_requests(resolution)
    assert len(created_ids) > 0
    assert len(library._requests) == len(created_ids)
    for rid in created_ids:
        assert rid in library._requests
        assert library._requests[rid].status == ApprovalStatus.REQUESTED


# ==============================================================================
# 9. Strict Planning & Resolution Separation
# ==============================================================================

def test_planning_and_resolution_separation(tmp_path):
    """Verify planner.plan_story() does not touch library, and plan_and_resolve() never creates requests."""
    library = VisualAssetLibrary(storage_dir=tmp_path / "assets")
    planner = VisualRequirementPlanner()

    story_data = {
        "story_id": "STORY_SEPARATION",
        "scenes": [{"scene_id": "SCENE-001", "speaker": "JESTER", "beat": "HOOK", "dialogue": "Pure planning", "visual": "Desk"}],
    }

    # 1. Pure planning
    plan = planner.plan_story(story_data)
    assert isinstance(plan, StoryVisualPlan)
    assert len(library._requests) == 0
    assert len(library._assets) == 0

    # 2. Service resolution reporting
    service = VisualPlanningService(planner=planner, asset_library=library)
    res = service.plan_and_resolve(story_data)
    assert len(res.generated_request_ids) == 0
    assert len(library._requests) == 0


# ==============================================================================
# 10. End-to-End Canonical 7-Beat JesterVideoScript Integration
# ==============================================================================

def test_end_to_end_canonical_jester_video_script_planning(tmp_path):
    """Verify end-to-end requirement extraction and resolution on an actual 7-beat JesterVideoScript."""
    library = VisualAssetLibrary(storage_dir=tmp_path / "assets")
    library.seed_foundation_assets()

    beats = [
        VideoBeat.HOOK,
        VideoBeat.LEAD_FACT,
        VideoBeat.REACTION,
        VideoBeat.CONTEXT_DISPUTE,
        VideoBeat.INTERPRETATION,
        VideoBeat.TAKEAWAY,
        VideoBeat.PUNCHLINE,
    ]
    scenes = [
        VideoScene(
            scene_id=f"SCENE-00{i+1}",
            beat=b,
            target_duration=5.0,
            speaker=VideoSpeaker.JESTER if b in (VideoBeat.HOOK, VideoBeat.REACTION, VideoBeat.INTERPRETATION, VideoBeat.PUNCHLINE) else VideoSpeaker.SENIOR,
            dialogue=f"Dialogue for {b.value}",
            visual=f"Visual direction for {b.value} with newspaper" if i == 0 else f"Visual direction for {b.value}",
        )
        for i, b in enumerate(beats)
    ]
    script = JesterVideoScript(
        title="Cannabis Legalization Fact Check",
        hook="Opening satirical hook",
        target_duration=60.0,
        format=VideoFormat.STANDARD_7_BEAT,
        scenes=scenes,
    )

    planner = VisualRequirementPlanner()
    service = VisualPlanningService(planner=planner, asset_library=library)

    resolution = service.plan_and_resolve(script)
    assert resolution.story_id == "CANNABIS_LEGALIZATION_FACT_CHECK"
    assert len(resolution.plan.scenes) == 7

    # Characters must be canonical
    canonical_chars = set(resolution.plan.canonical_versions.keys())
    assert "JESTER_001" in canonical_chars
    assert "SENIOR_001" in canonical_chars

    # Resolution should successfully identify reusable foundation assets
    assert len(resolution.resolved_assets) > 0


def test_to_asset_requirement_conversion_and_invariants():
    """Verify to_asset_requirement correctly bridges planning model to library contract."""
    # 1. REUSABLE requirement
    req_reusable = VisualRequirement(
        requirement_id="REQ_REUSABLE_001",
        planning_story_id="STORY_PARLIAMENT",
        scene_id="SCENE-001",
        source=VisualRequirementSource.SCRIPT,
        priority=VisualRequirementPriority.REQUIRED,
        asset_type=VisualAssetType.CHARACTER_VARIATION,
        character_id="JESTER_001",
        expression="smug",
        pose="leaning_in",
        scope=AssetScope.REUSABLE,
        dependencies=["JESTER_001_REF_MASTER"],
        target_version="v1",
    )
    asset_req1 = to_asset_requirement(req_reusable)
    assert asset_req1.asset_type == VisualAssetType.CHARACTER_VARIATION
    assert asset_req1.character_id == "JESTER_001"
    assert asset_req1.expression == "smug"
    assert asset_req1.pose == "leaning_in"
    assert asset_req1.scope == AssetScope.REUSABLE
    assert asset_req1.story_id is None
    assert asset_req1.version == "v1"

    # 2. STORY_SPECIFIC requirement
    req_story = VisualRequirement(
        requirement_id="REQ_STORY_002",
        planning_story_id="STORY_PARLIAMENT",
        scene_id="SCENE-002",
        source=VisualRequirementSource.STORY,
        priority=VisualRequirementPriority.IMPORTANT,
        asset_type=VisualAssetType.GRAPHIC,
        scope=AssetScope.STORY_SPECIFIC,
        entity_id="CUSTOM_CHART",
    )
    asset_req2 = to_asset_requirement(req_story)
    assert asset_req2.asset_type == VisualAssetType.GRAPHIC
    assert asset_req2.scope == AssetScope.STORY_SPECIFIC
    assert asset_req2.story_id == "STORY_PARLIAMENT"


def test_partial_dependency_resolution_surfaced(tmp_path):
    """Verify that an asset requiring missing dependencies is accurately categorized as PARTIAL."""
    library = VisualAssetLibrary(storage_dir=tmp_path / "assets")
    library.seed_foundation_assets()

    # Plan a requirement for Jester smug, but with an unseeded prerequisite dependency
    planner = VisualRequirementPlanner()
    story_data = {
        "story_id": "STORY_PARTIAL_TEST",
        "scenes": [
            {
                "scene_id": "SCENE-001",
                "speaker": "JESTER",
                "beat": "HOOK",
                "dialogue": "Opening lines.",
                "visual": "Jester smiling smugly at desk.",
            }
        ],
    }
    plan = planner.plan_story(story_data)

    # Inject an unseeded dependency into Jester's requirement
    modified_reqs = []
    for r in plan.requirements:
        if r.character_id == "JESTER_001":
            r_dict = r.model_dump()
            r_dict["dependencies"] = ["MISSING_HIGH_TECH_TELEPROMPTER_001"]
            modified_reqs.append(VisualRequirement.model_validate(r_dict))
        else:
            modified_reqs.append(r)

    modified_plan = StoryVisualPlan(
        story_id=plan.story_id,
        story_version=plan.story_version,
        scenes=plan.scenes,
        requirements=modified_reqs,
        canonical_versions=plan.canonical_versions,
    )

    service = VisualPlanningService(planner=planner, asset_library=library)

    # Custom resolution run using the modified plan
    resolved_assets = []
    partial_requirements = []
    unresolved_requirements = []
    for req in modified_plan.requirements:
        asset_req = to_asset_requirement(req)
        res = library.resolve(asset_req)
        if res.status.value == "found":
            resolved_assets.append(AssetReference(asset_id=res.matched_asset.asset_id, version=res.matched_asset.version, asset_type=res.matched_asset.asset_type))
        elif res.status.value == "partial":
            partial_requirements.append(req)
        else:
            unresolved_requirements.append(req)

    assert len(partial_requirements) == 1
    assert partial_requirements[0].character_id == "JESTER_001"


def test_invalid_character_warning():
    """Verify validator emits a WARNING when an unrecognized character ID is requested."""
    req = VisualRequirement(
        requirement_id="REQ_UNKNOWN_CHAR",
        planning_story_id="STORY_TEST",
        scene_id="SCENE-001",
        source=VisualRequirementSource.SCRIPT,
        priority=VisualRequirementPriority.REQUIRED,
        asset_type=VisualAssetType.CHARACTER_VARIATION,
        character_id="NON_CANONICAL_CLOWN_999",
        scope=AssetScope.REUSABLE,
    )
    plan = StoryVisualPlan(
        story_id="STORY_TEST",
        scenes=[SceneVisualPlan(scene_id="SCENE-001", requirements=[req])],
        requirements=[req],
    )
    val_res = validate_story_visual_plan(plan)
    assert any(w.code == "WARN_UNKNOWN_CHARACTER" for w in val_res.warnings)

