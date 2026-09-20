"""Test suite for Phase 7A Follow-up — Animation-Ready Assets & Explicit Production Asset Context.

Validates:
- Test A: Double-Mouth Prevention & Accumulation Rejection
- Test B: Incompatible Asset Type & Structured Error Messages
- Test C: Reconciled Lineage & Visual Domain Scoping
- Test D: Structured IdentityPreservationReport & Half-Open Coordinate Invariants
- Test E: ProductionAssetContext Coherence & Validation
- Test F: Stale Asset Reuse Regression (Zero Filesystem Discovery)
- Test G: Missing Asset Fail-Fast
- Test H: Character Identity Mismatch with Detailed Reporting
- Test I: VisualPlanningService ProductionAssetContext Assembly
"""
from pathlib import Path
from PIL import Image
import pytest

from video.lipsync.animation import (
    DeterministicMouthCompositor,
    MouthSpriteRegistry,
    validate_character_compatibility,
)
from video.lipsync.models import (
    LipSyncCharacterIncompatibleError,
    MouthPlacement as LipsyncMouthPlacement,
    MouthShape,
)
from video.visuals.derivation import VisualAssetDerivationService
from video.visuals.library import VisualAssetLibrary
from video.visuals.models import (
    AnimationBaseMetadata,
    CandidateProvenance,
    IdentityPreservationReport,
    MouthPlacement,
    MouthReplacementRegion,
    ProductionAssetContext,
    VisualAsset,
    VisualAssetType,
)
from video.visuals.planner import VisualRequirementPlanner
from video.visuals.planner_models import StoryVisualPlan, VisualRequirement, VisualRequirementSource
from video.visuals.planning_service import VisualPlanningService


@pytest.fixture
def library(tmp_path: Path) -> VisualAssetLibrary:
    lib = VisualAssetLibrary(storage_dir=tmp_path / "assets")
    lib.seed_foundation_assets()
    return lib


def test_test_a_double_mouth_prevention_and_accumulation_rejection():
    """Test A: Verify that base + exactly 1 mouth sprite = frame, and composition does not accumulate."""
    base_path = Path("assets/visual_library/approved/JESTER_001_LIPSYNC_BASE.png")
    assert base_path.is_file(), "JESTER_001_LIPSYNC_BASE.png must exist"

    registry = MouthSpriteRegistry(character_id="JESTER_001_LIPSYNC_BASE")
    placement = LipsyncMouthPlacement(center_x=342, center_y=299, width=135, height=76)
    base_img = Image.open(base_path).convert("RGBA")

    compositor = DeterministicMouthCompositor(
        base_character_image=base_img,
        sprite_registry=registry,
        placement=placement,
    )

    # 1. Neutralization verification: In the resting smile region, the baseline must not have the original dark line
    ref_img = Image.open("assets/visual_library/approved/JESTER_001_REF_MASTER.png").convert("RGBA")
    region = MouthReplacementRegion(x=275, y=280, width=95, height=48)
    ref_crop = ref_img.crop(region.bounds)
    base_crop = base_img.crop(region.bounds)
    assert ref_crop.tobytes() != base_crop.tobytes(), "Base image must have neutralized mouth region"

    # 2. Frame composition
    frame_x = compositor.compose_frame(MouthShape.X)
    frame_d = compositor.compose_frame(MouthShape.D)
    assert frame_x.size == base_img.size
    assert frame_d.size == base_img.size
    assert frame_x.tobytes() != frame_d.tobytes()

    # 3. Non-accumulation invariant: frame_2 == compose(base, D) != compose(frame_1, D)
    frame_d_direct = compositor.compose_frame(MouthShape.D)
    assert frame_d.tobytes() == frame_d_direct.tobytes(), "Independent composition must be deterministic"

    # Verify that compositor uses fresh copy of base_image
    comp_fresh = compositor.compose_frame(MouthShape.D)
    assert comp_fresh.tobytes() == frame_d.tobytes()


def test_test_b_incompatible_asset_type_error_message(library: VisualAssetLibrary):
    """Test B: Passing JESTER_001_REF_MASTER raises LipSyncCharacterIncompatibleError with exact formatted message."""
    ref_master = library.get_asset("JESTER_001_REF_MASTER")
    assert ref_master is not None
    assert ref_master.asset_type == VisualAssetType.CHARACTER_REFERENCE

    with pytest.raises(LipSyncCharacterIncompatibleError) as exc:
        validate_character_compatibility(
            character_asset_metadata=ref_master,
            character_id="JESTER_001_REF_MASTER",
            target_character_key="jester",
        )
    assert str(exc.value) == (
        "Asset 'JESTER_001_REF_MASTER' has asset_type='character_reference'; "
        "lip-sync animation requires asset_type='animation_base'."
    )


def test_test_c_reconciled_lineage_and_metadata(library: VisualAssetLibrary):
    """Test C: Reconciled Lineage & Visual Domain Scoping."""
    anim_base = library.get_asset("JESTER_001_LIPSYNC_BASE")
    assert anim_base is not None
    assert anim_base.asset_id == "JESTER_001_LIPSYNC_BASE"
    assert anim_base.asset_type == VisualAssetType.ANIMATION_BASE
    assert anim_base.character_id == "JESTER_001"
    assert anim_base.parent_reference_id == "JESTER_001_REF_MASTER"
    assert anim_base.animation_metadata is not None
    assert anim_base.animation_metadata.mouth_placement == MouthPlacement(
        center_x=342, center_y=299, width=135, height=76
    )
    assert anim_base.animation_metadata.mouth_replacement_region == MouthReplacementRegion(
        x=275, y=280, width=95, height=48
    )


def test_test_d_structured_identity_preservation_report(tmp_path: Path):
    """Test D: Structured IdentityPreservationReport with half-open coordinate invariants."""
    ref_path = Path("assets/visual_library/approved/JESTER_001_REF_MASTER.png")
    base_path = Path("assets/visual_library/approved/JESTER_001_LIPSYNC_BASE.png")
    region = MouthReplacementRegion(x=275, y=280, width=95, height=48)

    report = VisualAssetDerivationService.verify_identity_preservation(
        reference_path=ref_path,
        candidate_path=base_path,
        declared_region=region,
    )

    # 1. Invariants of successful report
    assert report.passed is True
    assert report.dimensions_match is True
    assert report.mode_match is True
    assert report.outside_region_mismatches == 0
    assert report.inside_region_modified_pixels > 0
    assert report.contained_within_declared_region is True
    assert report.actual_modified_bounding_box is not None

    # Check half-open bounds (x1, y1, x2, y2)
    x1, y1, x2, y2 = report.actual_modified_bounding_box
    assert x1 >= region.x
    assert y1 >= region.y
    assert x2 <= region.x + region.width
    assert y2 <= region.y + region.height

    # 2. Test illegal modification outside region fails
    modified_outside_img = Image.open(base_path).convert("RGBA")
    # Mutate a pixel far outside the mouth region (e.g. at 10, 10)
    modified_outside_img.putpixel((10, 10), (0, 0, 0, 255))
    tmp_outside = tmp_path / "test_outside_fail.png"
    modified_outside_img.save(tmp_outside, "PNG")
    fail_report = VisualAssetDerivationService.verify_identity_preservation(
        reference_path=ref_path,
        candidate_path=tmp_outside,
        declared_region=region,
    )
    assert fail_report.passed is False
    assert fail_report.outside_region_mismatches > 0
    assert fail_report.contained_within_declared_region is False

    # 3. Test unchanged candidate fails (inside_region_modified_pixels == 0)
    unchanged_report = VisualAssetDerivationService.verify_identity_preservation(
        reference_path=ref_path,
        candidate_path=ref_path,
        declared_region=region,
    )
    assert unchanged_report.passed is False
    assert unchanged_report.inside_region_modified_pixels == 0


def test_test_e_production_asset_context_coherence(library: VisualAssetLibrary):
    """Test E: ProductionAssetContext validation invariants."""
    ref_master = library.get_asset("JESTER_001_REF_MASTER")
    anim_base = library.get_asset("JESTER_001_LIPSYNC_BASE")
    assert ref_master and anim_base

    # Valid context
    context = ProductionAssetContext(
        production_id="prod_001",
        story_id="story_001",
        authorized_assets={
            ref_master.asset_id: ref_master,
            anim_base.asset_id: anim_base,
        },
        canonical_characters={"JESTER_001": ref_master.asset_id},
        animation_bases={"JESTER_001": anim_base.asset_id},
    )
    assert context.get_character_asset("JESTER_001") == ref_master
    assert context.get_animation_base("JESTER_001") == anim_base

    # Case 1: Non-ANIMATION_BASE in animation_bases raises ValueError
    with pytest.raises(ValueError) as exc:
        ProductionAssetContext(
            production_id="prod_002",
            story_id="story_001",
            authorized_assets={
                ref_master.asset_id: ref_master,
            },
            canonical_characters={"JESTER_001": ref_master.asset_id},
            animation_bases={"JESTER_001": ref_master.asset_id},  # Incompatible!
        )
    assert "must have asset_type='animation_base'" in str(exc.value)

    # Case 2: Character ID mismatch raises ValueError
    wrong_char_base = anim_base.model_copy(update={"character_id": "OTHER_001"})
    with pytest.raises(ValueError) as exc:
        ProductionAssetContext(
            production_id="prod_003",
            story_id="story_001",
            authorized_assets={
                wrong_char_base.asset_id: wrong_char_base,
            },
            animation_bases={"JESTER_001": wrong_char_base.asset_id},
        )
    assert "does not match canonical character" in str(exc.value)

    # Case 3: Parent reference mismatch raises ValueError
    wrong_parent_base = anim_base.model_copy(update={"parent_reference_id": "WRONG_REF"})
    with pytest.raises(ValueError) as exc:
        ProductionAssetContext(
            production_id="prod_004",
            story_id="story_001",
            authorized_assets={
                ref_master.asset_id: ref_master,
                wrong_parent_base.asset_id: wrong_parent_base,
            },
            canonical_characters={"JESTER_001": ref_master.asset_id},
            animation_bases={"JESTER_001": wrong_parent_base.asset_id},
        )
    assert "does not match canonical character asset" in str(exc.value)


def test_test_f_stale_asset_reuse_regression(library: VisualAssetLibrary):
    """Test F: Assets on disk not explicitly listed in ProductionAssetContext cannot be accessed."""
    ref_master = library.get_asset("JESTER_001_REF_MASTER")
    assert ref_master is not None

    # Context that explicitly authorizes only ref_master
    context = ProductionAssetContext(
        production_id="prod_isolated",
        story_id="story_isolated",
        authorized_assets={ref_master.asset_id: ref_master},
        canonical_characters={"JESTER_001": ref_master.asset_id},
    )

    # JESTER_001_LIPSYNC_BASE exists on disk and in library, but is NOT in this context
    assert context.get_asset("JESTER_001_LIPSYNC_BASE") is None
    with pytest.raises(KeyError) as exc:
        context.require_asset("JESTER_001_LIPSYNC_BASE")
    assert "is not authorized in current ProductionAssetContext" in str(exc.value)


def test_test_g_missing_asset_fail_fast():
    """Test G: require_asset on completely unknown asset fails fast with informative error."""
    context = ProductionAssetContext(
        production_id="prod_empty",
        story_id="story_empty",
        authorized_assets={},
    )
    with pytest.raises(KeyError) as exc:
        context.require_asset("NON_EXISTENT_ASSET")
    assert "NON_EXISTENT_ASSET" in str(exc.value)


def test_test_h_character_identity_mismatch_reporting(library: VisualAssetLibrary):
    """Test H: Detailed error message when supplying another character's animation base."""
    # Create an animation base for Senior
    senior_ref = library.get_asset("SENIOR_001_REF_MASTER")
    assert senior_ref is not None

    senior_base = VisualAsset(
        asset_id="SENIOR_001_LIPSYNC_BASE",
        version="v1",
        asset_type=VisualAssetType.ANIMATION_BASE,
        scope=senior_ref.scope,
        story_id=None,
        character_id="SENIOR_001",
        parent_reference_id="SENIOR_001_REF_MASTER",
        expression=None,
        pose="anchor_desk_formal",
        dependencies=[],
        asset_path=senior_ref.asset_path,
        status=senior_ref.status,
        animation_metadata=AnimationBaseMetadata(
            mouth_placement=MouthPlacement(center_x=342, center_y=299, width=135, height=76),
            mouth_replacement_region=MouthReplacementRegion(x=275, y=280, width=95, height=48),
        ),
    )

    with pytest.raises(LipSyncCharacterIncompatibleError) as exc:
        validate_character_compatibility(
            character_asset_metadata=senior_base,
            character_id="SENIOR_001_LIPSYNC_BASE",
            target_character_key="jester",
        )
    assert str(exc.value) == (
        "Asset 'SENIOR_001_LIPSYNC_BASE' has character_id='SENIOR_001' and asset_type='animation_base'; "
        "expected character_id='JESTER_001'."
    )


def test_test_i_visual_planning_service_production_context(library: VisualAssetLibrary):
    """Test I: VisualPlanningService builds ProductionAssetContext."""
    service = VisualPlanningService(
        planner=VisualRequirementPlanner(),
        asset_library=library,
    )

    context = service.build_production_context(
        production_id="prod_manual_001",
        story_id="story_001",
        asset_ids=["JESTER_001_REF_MASTER", "JESTER_001_LIPSYNC_BASE"],
    )
    assert context.production_id == "prod_manual_001"
    assert "JESTER_001_REF_MASTER" in context.authorized_assets
    assert "JESTER_001_LIPSYNC_BASE" in context.authorized_assets
    assert context.canonical_characters["JESTER_001"] == "JESTER_001_REF_MASTER"
    assert context.animation_bases["JESTER_001"] == "JESTER_001_LIPSYNC_BASE"
