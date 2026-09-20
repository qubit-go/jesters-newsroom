"""Unit and integration tests for Phase 6B: Visual Asset Library & Character Consistency."""
from pathlib import Path
import pytest
from pydantic import ValidationError

from video.visuals import (
    CANONICAL_CHARACTERS,
    CANONICAL_JESTER,
    CANONICAL_SENIOR,
    ApprovalStatus,
    AssetCandidate,
    AssetManifest,
    AssetReference,
    AssetRequest,
    AssetRequirement,
    AssetReviewPackage,
    AssetScope,
    CandidateProvenance,
    ConsistencyValidationResult,
    HumanDecision,
    HumanReviewDecision,
    IdentityLockState,
    ResolutionResult,
    ResolutionStatus,
    VisualAsset,
    VisualAssetLibrary,
    VisualAssetType,
    get_canonical_character,
    validate_character_consistency,
)


# ==============================================================================
# 1. Canonical Character Definitions & Identity Constraints
# ==============================================================================

def test_canonical_jester_definition_and_locks():
    """Verify Canonical Jester definition, locks, prohibited changes, and palette."""
    jester = CANONICAL_JESTER
    assert jester.character_id == "JESTER_001"
    assert jester.canonical_reference_id == "JESTER_001_REF_MASTER"
    assert jester.version == "v1"

    # All identity dimensions must be LOCKED
    constraints = jester.identity_constraints
    assert constraints.face_structure == IdentityLockState.LOCKED
    assert constraints.body_proportions == IdentityLockState.LOCKED
    assert constraints.hairstyle == IdentityLockState.LOCKED
    assert constraints.clothing_identity == IdentityLockState.LOCKED
    assert constraints.color_palette == IdentityLockState.LOCKED

    # Permitted variations
    assert jester.allowed_variations.expression is True
    assert jester.allowed_variations.pose is True

    # Required palette keys
    assert "primary" in jester.palette
    assert jester.palette["primary"] == "#6B2D5C"
    assert "accent" in jester.palette
    assert jester.palette["accent"] == "#F4D03F"

    # Prohibited changes documented
    assert len(jester.prohibited_changes) >= 3


def test_canonical_senior_definition_and_locks():
    """Verify Canonical Senior definition, locks, prohibited changes, and palette."""
    senior = CANONICAL_SENIOR
    assert senior.character_id == "SENIOR_001"
    assert senior.canonical_reference_id == "SENIOR_001_REF_MASTER"
    assert senior.version == "v1"

    constraints = senior.identity_constraints
    assert constraints.face_structure == IdentityLockState.LOCKED
    assert constraints.body_proportions == IdentityLockState.LOCKED
    assert constraints.hairstyle == IdentityLockState.LOCKED
    assert constraints.clothing_identity == IdentityLockState.LOCKED
    assert constraints.color_palette == IdentityLockState.LOCKED

    assert "primary" in senior.palette
    assert senior.palette["primary"] == "#1B263B"
    assert len(senior.prohibited_changes) >= 3


def test_get_canonical_character_lookup():
    """Verify canonical character lookup by identifier."""
    assert get_canonical_character("JESTER_001") == CANONICAL_JESTER
    assert get_canonical_character("SENIOR_001") == CANONICAL_SENIOR
    assert get_canonical_character("UNKNOWN_001") is None


# ==============================================================================
# 2. Mandatory Scope & Story ID Invariants
# ==============================================================================

def test_visual_asset_requires_scope_and_validates_story_id():
    """Verify VisualAsset.scope is mandatory, REUSABLE forbids story_id, STORY_SPECIFIC requires story_id."""
    path = Path("test.png")

    # Scope is mandatory
    with pytest.raises(ValidationError):
        VisualAsset(
            asset_id="asset_no_scope",
            asset_path=path,
            asset_type=VisualAssetType.PROP,
        )  # type: ignore

    # REUSABLE with story_id must fail
    with pytest.raises(ValidationError, match="REUSABLE assets must not have a story_id"):
        VisualAsset(
            asset_id="reusable_with_story",
            asset_path=path,
            asset_type=VisualAssetType.PROP,
            scope=AssetScope.REUSABLE,
            story_id="STORY-101",
        )

    # REUSABLE without story_id succeeds
    valid_reusable = VisualAsset(
        asset_id="valid_reusable",
        asset_path=path,
        asset_type=VisualAssetType.PROP,
        scope=AssetScope.REUSABLE,
        story_id=None,
    )
    assert valid_reusable.scope == AssetScope.REUSABLE
    assert valid_reusable.story_id is None

    # STORY_SPECIFIC without story_id must fail
    with pytest.raises(ValidationError, match="STORY_SPECIFIC assets must specify a non-empty story_id"):
        VisualAsset(
            asset_id="story_without_story_id",
            asset_path=path,
            asset_type=VisualAssetType.PROP,
            scope=AssetScope.STORY_SPECIFIC,
            story_id=None,
        )

    # STORY_SPECIFIC with story_id succeeds
    valid_story = VisualAsset(
        asset_id="valid_story",
        asset_path=path,
        asset_type=VisualAssetType.PROP,
        scope=AssetScope.STORY_SPECIFIC,
        story_id="STORY-101",
    )
    assert valid_story.scope == AssetScope.STORY_SPECIFIC
    assert valid_story.story_id == "STORY-101"


def test_asset_requirement_requires_scope_and_validates_story_id():
    """Verify AssetRequirement.scope is mandatory and validates story_id rules."""
    # Scope is mandatory
    with pytest.raises(ValidationError):
        AssetRequirement(asset_type=VisualAssetType.PROP)  # type: ignore

    # REUSABLE with story_id must fail
    with pytest.raises(ValidationError, match="REUSABLE requirements must not have a story_id"):
        AssetRequirement(
            asset_type=VisualAssetType.PROP,
            scope=AssetScope.REUSABLE,
            story_id="STORY-101",
        )

    # STORY_SPECIFIC without story_id must fail
    with pytest.raises(ValidationError, match="STORY_SPECIFIC requirements must specify a non-empty story_id"):
        AssetRequirement(
            asset_type=VisualAssetType.PROP,
            scope=AssetScope.STORY_SPECIFIC,
            story_id=None,
        )

    # Valid requirements
    req_reusable = AssetRequirement(
        asset_type=VisualAssetType.PROP,
        scope=AssetScope.REUSABLE,
    )
    assert req_reusable.scope == AssetScope.REUSABLE
    assert req_reusable.story_id is None

    req_story = AssetRequirement(
        asset_type=VisualAssetType.PROP,
        scope=AssetScope.STORY_SPECIFIC,
        story_id="STORY-202",
    )
    assert req_story.scope == AssetScope.STORY_SPECIFIC
    assert req_story.story_id == "STORY-202"


# ==============================================================================
# 3. Deterministic Contract Validator
# ==============================================================================

def test_validator_passes_conformant_candidate():
    """Verify validate_character_consistency passes a conforming candidate."""
    jester = CANONICAL_JESTER
    valid_meta = {
        "character_id": "JESTER_001",
        "parent_reference_id": "JESTER_001_REF_MASTER",
        "visual_style_id": "JESTER_NEWSROOM_STYLE_001",
        "palette": dict(jester.palette),
        "altered_properties": [],
    }
    result = validate_character_consistency(jester, valid_meta)
    assert result.passed is True
    assert result.character_identity is True
    assert result.face_similarity is True
    assert result.body_proportions is True
    assert result.clothing is True
    assert result.hairstyle is True
    assert result.visual_style is True


def test_validator_catches_character_id_and_reference_mismatch():
    """Verify validator flags character ID and parent reference discrepancies."""
    jester = CANONICAL_JESTER

    meta_wrong_id = {
        "character_id": "SENIOR_001",
        "parent_reference_id": "JESTER_001_REF_MASTER",
        "visual_style_id": "JESTER_NEWSROOM_STYLE_001",
    }
    result_id = validate_character_consistency(jester, meta_wrong_id)
    assert result_id.passed is False
    assert result_id.character_identity is False
    assert any("Character ID mismatch" in msg for msg in result_id.details)

    meta_wrong_ref = {
        "character_id": "JESTER_001",
        "parent_reference_id": "SENIOR_001_REF_MASTER",
        "visual_style_id": "JESTER_NEWSROOM_STYLE_001",
    }
    result_ref = validate_character_consistency(jester, meta_wrong_ref)
    assert result_ref.passed is False
    assert result_ref.character_identity is False
    assert any("Parent reference mismatch" in msg for msg in result_ref.details)


def test_validator_catches_locked_identity_violations():
    """Verify validator rejects candidate attempting to alter locked dimensions."""
    senior = CANONICAL_SENIOR

    for locked_prop in ["face_structure", "body_proportions", "hairstyle", "clothing_identity", "color_palette"]:
        meta = {
            "character_id": "SENIOR_001",
            "parent_reference_id": "SENIOR_001_REF_MASTER",
            "visual_style_id": "JESTER_NEWSROOM_STYLE_001",
            "altered_properties": [locked_prop],
        }
        res = validate_character_consistency(senior, meta)
        assert res.passed is False
        assert any(locked_prop in msg for msg in res.details)


def test_validator_catches_palette_violation():
    """Verify validator flags non-matching palette values against canonical character."""
    jester = CANONICAL_JESTER
    bad_palette = dict(jester.palette)
    bad_palette["primary"] = "#00FF00"  # Bright neon green instead of jester purple

    meta = {
        "character_id": "JESTER_001",
        "parent_reference_id": "JESTER_001_REF_MASTER",
        "visual_style_id": "JESTER_NEWSROOM_STYLE_001",
        "palette": bad_palette,
    }
    res = validate_character_consistency(jester, meta)
    assert res.passed is False
    assert res.visual_style is False
    assert any("Palette mismatch" in msg for msg in res.details)


# ==============================================================================
# 4. Resolution Engine & Foundation Seeding
# ==============================================================================

def test_resolution_engine_found_partial_not_found(tmp_path):
    """Verify VisualAssetLibrary.resolve behavior for FOUND, PARTIAL, and NOT_FOUND."""
    library = VisualAssetLibrary(storage_dir=tmp_path / "assets")

    # Before seeding: NOT_FOUND
    req_jester = AssetRequirement(
        asset_type=VisualAssetType.CHARACTER_REFERENCE,
        character_id="JESTER_001",
        scope=AssetScope.REUSABLE,
    )
    res = library.resolve(req_jester)
    assert res.status == ResolutionStatus.NOT_FOUND
    assert res.matched_asset is None

    # Seed foundation assets
    seeded = library.seed_foundation_assets()
    assert len(seeded) >= 10

    # After seeding: FOUND
    res_after = library.resolve(req_jester)
    assert res_after.status == ResolutionStatus.FOUND
    assert res_after.matched_asset is not None
    assert res_after.matched_asset.asset_id == "JESTER_001_REF_MASTER"

    # Expression resolution
    req_expr = AssetRequirement(
        asset_type=VisualAssetType.EXPRESSION,
        character_id="JESTER_001",
        expression="smug",
        scope=AssetScope.REUSABLE,
    )
    res_expr = library.resolve(req_expr)
    assert res_expr.status == ResolutionStatus.FOUND
    assert res_expr.matched_asset.asset_id == "JESTER_001_EXPR_SMUG"

    # Resolution with dependencies
    req_dep = AssetRequirement(
        asset_type=VisualAssetType.EXPRESSION,
        character_id="JESTER_001",
        expression="smug",
        scope=AssetScope.REUSABLE,
        dependencies=["PROP_MICROPHONE_001"],  # Seeded prop
    )
    res_dep = library.resolve(req_dep)
    assert res_dep.status == ResolutionStatus.FOUND

    # PARTIAL: dependency missing
    req_missing_dep = AssetRequirement(
        asset_type=VisualAssetType.EXPRESSION,
        character_id="JESTER_001",
        expression="smug",
        scope=AssetScope.REUSABLE,
        dependencies=["NON_EXISTENT_PROP_999"],
    )
    res_missing = library.resolve(req_missing_dep)
    assert res_missing.status == ResolutionStatus.PARTIAL
    assert "NON_EXISTENT_PROP_999" in res_missing.missing_dependencies


# ==============================================================================
# 5. Decoupled Lifecycle: Request -> Candidates -> HITL Review
# ==============================================================================

def test_decoupled_request_and_candidate_generation(tmp_path):
    """Verify create_request does NOT generate candidates, and generate_candidates produces expected IDs."""
    library = VisualAssetLibrary(storage_dir=tmp_path / "assets")

    req_spec = AssetRequirement(
        asset_type=VisualAssetType.EXPRESSION,
        character_id="SENIOR_001",
        expression="incredulous",
        scope=AssetScope.REUSABLE,
    )

    # 1. create_request creates formal AssetRequest in REQUESTED state
    request = library.create_request(req_spec)
    assert request.request_id.startswith("REQ_")
    assert request.status == ApprovalStatus.REQUESTED
    assert request.character_id == "SENIOR_001"
    assert request.expression == "incredulous"
    assert request.parent_reference_id == CANONICAL_SENIOR.canonical_reference_id
    assert len(request.locked_properties) > 0

    # No candidates generated yet
    assert request.request_id not in library._packages

    # 2. generate_candidates generates candidates and packages for review
    pkg = library.generate_candidates(request.request_id, count=2)
    assert pkg.status == ApprovalStatus.HUMAN_REVIEW
    assert request.status == ApprovalStatus.GENERATED
    assert len(pkg.candidates) == 2

    cand1 = pkg.candidates[0]
    cand2 = pkg.candidates[1]

    # Standardized format: {request_id}_cand_{attempt}_{idx}
    assert cand1.candidate_id == f"{request.request_id}_cand_1_1"
    assert cand2.candidate_id == f"{request.request_id}_cand_1_2"
    assert cand1.asset_path.exists()
    assert cand2.asset_path.exists()
    assert cand1.validation.passed is True
    assert cand1.provenance.generation_attempt == 1


def test_lineage_preservation_on_regeneration(tmp_path):
    """Verify REGENERATE increments attempt, creates new candidate IDs, and records parent candidate IDs."""
    library = VisualAssetLibrary(storage_dir=tmp_path / "assets")

    req_spec = AssetRequirement(
        asset_type=VisualAssetType.EXPRESSION,
        character_id="JESTER_001",
        expression="laughing",
        scope=AssetScope.REUSABLE,
    )
    request = library.create_request(req_spec)
    pkg = library.generate_candidates(request.request_id, count=2)

    initial_cands = [c.candidate_id for c in pkg.candidates]
    assert len(initial_cands) == 2

    # Human requests REGENERATE
    decision = HumanReviewDecision(
        decision=HumanDecision.REGENERATE,
        notes="Expression needs more comedic teeth.",
    )
    review_result = library.submit_review(request.request_id, decision)
    assert review_result is None

    # Verify package accumulated regeneration candidates with attempt 2
    updated_pkg = library._packages[request.request_id]
    assert len(updated_pkg.candidates) == 3  # 2 original + 1 new attempt
    new_cand = updated_pkg.candidates[-1]
    assert new_cand.candidate_id == f"{request.request_id}_cand_2_1"
    assert new_cand.provenance.generation_attempt == 2
    assert new_cand.provenance.parent_candidate_ids == initial_cands


def test_hitl_approval_and_production_registration(tmp_path):
    """Verify APPROVE registers the asset in library index with status APPROVED and invariant enforcement."""
    library = VisualAssetLibrary(storage_dir=tmp_path / "assets")

    req_spec = AssetRequirement(
        asset_type=VisualAssetType.EXPRESSION,
        character_id="JESTER_001",
        expression="puzzled",
        scope=AssetScope.REUSABLE,
    )
    request = library.create_request(req_spec)
    pkg = library.generate_candidates(request.request_id, count=2)
    selected_id = pkg.candidates[0].candidate_id

    # Approving without selected candidate must fail
    with pytest.raises(ValueError, match="selected_candidate_id must be provided"):
        library.submit_review(
            request.request_id,
            HumanReviewDecision(decision=HumanDecision.APPROVE, selected_candidate_id=None),
        )

    # Approve selected candidate
    decision = HumanReviewDecision(
        decision=HumanDecision.APPROVE,
        selected_candidate_id=selected_id,
        notes="Approved for broadcast.",
    )
    asset = library.submit_review(request.request_id, decision)
    assert asset is not None
    assert asset.status == ApprovalStatus.APPROVED
    assert asset.character_id == "JESTER_001"
    assert asset.expression == "puzzled"
    assert asset.asset_path.exists()
    assert asset.asset_id == "JESTER_001_EXPR_PUZZLED"

    # Verify asset is registered in production index
    assert library.get_asset(asset.asset_id) == asset

    # Assert invariant: production library rejects non-APPROVED assets
    with pytest.raises(ValueError, match="Cannot register asset .* with non-approved status"):
        library.register_asset(
            VisualAsset(
                asset_id="illegal_unapproved",
                asset_path=asset.asset_path,
                asset_type=VisualAssetType.PROP,
                scope=AssetScope.REUSABLE,
                status=ApprovalStatus.REQUESTED,  # Not approved!
            )
        )


def test_hitl_rejection_workflow(tmp_path):
    """Verify REJECT sets rejected status and does not register any asset."""
    library = VisualAssetLibrary(storage_dir=tmp_path / "assets")

    req_spec = AssetRequirement(
        asset_type=VisualAssetType.PROP,
        scope=AssetScope.REUSABLE,
    )
    request = library.create_request(req_spec)
    library.generate_candidates(request.request_id, count=1)

    decision = HumanReviewDecision(
        decision=HumanDecision.REJECT,
        notes="Prop does not fit newsroom aesthetic.",
    )
    res = library.submit_review(request.request_id, decision)
    assert res is None

    pkg = library._packages[request.request_id]
    assert pkg.status == ApprovalStatus.REJECTED
    assert pkg.reviewer_notes == "Prop does not fit newsroom aesthetic."
    assert len(library.list_assets()) == 0


def test_hitl_modify_workflow(tmp_path):
    """Verify MODIFY sets modification status and preserves candidate history without registering."""
    library = VisualAssetLibrary(storage_dir=tmp_path / "assets")

    req_spec = AssetRequirement(
        asset_type=VisualAssetType.PROP,
        scope=AssetScope.REUSABLE,
    )
    request = library.create_request(req_spec)
    library.generate_candidates(request.request_id, count=1)

    decision = HumanReviewDecision(
        decision=HumanDecision.MODIFY,
        notes="Adjust color palette to cool gray.",
        modifications={"accent": "#95A5A6"},
    )
    res = library.submit_review(request.request_id, decision)
    assert res is None

    pkg = library._packages[request.request_id]
    assert pkg.status == ApprovalStatus.MODIFICATION_REQUESTED
    assert len(library.list_assets()) == 0


# ==============================================================================
# 6. Immutable Promotion: Story-Specific -> Reusable
# ==============================================================================

def test_immutable_promotion_from_story_to_reusable(tmp_path):
    """Verify promote_to_reusable produces a new REUSABLE asset while leaving the original STORY_SPECIFIC asset completely intact."""
    library = VisualAssetLibrary(storage_dir=tmp_path / "assets")

    # Create and approve a story-specific asset
    story_req = AssetRequirement(
        asset_type=VisualAssetType.PROP,
        scope=AssetScope.STORY_SPECIFIC,
        story_id="STORY_2026_0918_PARLIAMENT",
    )
    req = library.create_request(story_req)
    pkg = library.generate_candidates(req.request_id, count=1)
    cand_id = pkg.candidates[0].candidate_id

    story_asset = library.submit_review(
        req.request_id,
        HumanReviewDecision(decision=HumanDecision.APPROVE, selected_candidate_id=cand_id),
    )
    assert story_asset is not None
    assert story_asset.scope == AssetScope.STORY_SPECIFIC
    assert story_asset.story_id == "STORY_2026_0918_PARLIAMENT"
    original_story_asset_id = story_asset.asset_id

    # Promote to reusable
    reusable_id = "REUSABLE_PROP_PARLIAMENT_GAZETTE"
    promoted = library.promote_to_reusable(
        story_asset_id=original_story_asset_id,
        new_reusable_id=reusable_id,
        notes="Promoted for recurring legislative coverage.",
    )

    # Verify promoted asset properties
    assert promoted.asset_id == reusable_id
    assert promoted.scope == AssetScope.REUSABLE
    assert promoted.story_id is None
    assert promoted.status == ApprovalStatus.APPROVED
    assert promoted.provenance.source_reference_ids == [original_story_asset_id]
    assert promoted.provenance.generation_method == "PROMOTION_FROM_STORY"

    # IMMUTABLE SEMANTICS: verify original story asset remains in library unmutated
    original_in_lib = library.get_asset(original_story_asset_id)
    assert original_in_lib is not None
    assert original_in_lib.asset_id == original_story_asset_id
    assert original_in_lib.scope == AssetScope.STORY_SPECIFIC
    assert original_in_lib.story_id == "STORY_2026_0918_PARLIAMENT"

    # Promoting non-story asset must fail
    with pytest.raises(ValueError, match="only STORY_SPECIFIC assets can be promoted"):
        library.promote_to_reusable(reusable_id, "ANOTHER_REUSABLE_ID")


# ==============================================================================
# 7. No Proactive Story Asset Seeding Guarantee
# ==============================================================================

def test_seed_foundation_assets_contains_zero_story_assets(tmp_path):
    """Verify seed_foundation_assets generates strictly REUSABLE assets and zero story-specific assets."""
    library = VisualAssetLibrary(storage_dir=tmp_path / "assets")
    seeded = library.seed_foundation_assets()

    assert len(seeded) > 0
    for asset in seeded:
        assert asset.scope == AssetScope.REUSABLE
        assert asset.story_id is None
        assert asset.status == ApprovalStatus.APPROVED
        assert asset.asset_path.exists()

    story_assets = library.list_assets(scope=AssetScope.STORY_SPECIFIC)
    assert len(story_assets) == 0


# ==============================================================================
# 8. Declarative AssetManifest with AssetReference
# ==============================================================================

def test_asset_manifest_holds_declarative_references_and_coerces():
    """Verify AssetManifest holds AssetReference models and coerces VisualAsset inputs gracefully."""
    ref = AssetReference(
        asset_id="ref_001",
        version="v1",
        asset_type=VisualAssetType.PROP,
    )
    manifest = AssetManifest(assets=[ref])
    assert len(manifest.assets) == 1
    assert isinstance(manifest.assets[0], AssetReference)
    assert manifest.assets[0].asset_id == "ref_001"

    # Coercion from VisualAsset
    v_asset = VisualAsset(
        asset_id="v_002",
        asset_path=Path("dummy.png"),
        asset_type=VisualAssetType.PROP,
        scope=AssetScope.REUSABLE,
    )
    manifest_coerced = AssetManifest(assets=[v_asset])
    assert len(manifest_coerced.assets) == 1
    assert isinstance(manifest_coerced.assets[0], AssetReference)
    assert manifest_coerced.assets[0].asset_id == "v_002"
    assert manifest_coerced.assets[0].asset_type == VisualAssetType.PROP


# ==============================================================================
# 9. Immutability, Version Semantics & Resolution Safety Tests
# ==============================================================================

def test_approved_asset_is_immutable(tmp_path):
    """Verify approved VisualAsset records are frozen and immutable, and overwriting identical version is rejected."""
    path = tmp_path / "test.png"
    path.write_text("fake_image_data")

    asset = VisualAsset(
        asset_id="JESTER_001_EXPR_SMUG",
        version="v1",
        asset_type=VisualAssetType.EXPRESSION,
        scope=AssetScope.REUSABLE,
        character_id="JESTER_001",
        expression="smug",
        asset_path=path,
        status=ApprovalStatus.APPROVED,
    )

    # 1. In-place field mutation must raise ValidationError
    with pytest.raises(ValidationError):
        asset.expression = "outraged"  # type: ignore

    with pytest.raises(ValidationError):
        asset.scope = AssetScope.STORY_SPECIFIC  # type: ignore

    # 2. Re-registering identical asset is idempotent
    library = VisualAssetLibrary(storage_dir=tmp_path / "lib")
    library.register_asset(asset)

    # 3. Attempting to register different asset with same (asset_id, version) must fail
    modified_asset = VisualAsset(
        asset_id="JESTER_001_EXPR_SMUG",
        version="v1",
        asset_type=VisualAssetType.EXPRESSION,
        scope=AssetScope.REUSABLE,
        character_id="JESTER_001",
        expression="outraged",  # Different expression on same v1
        asset_path=path,
        status=ApprovalStatus.APPROVED,
    )
    with pytest.raises(ValueError, match="is immutable and already registered"):
        library.register_asset(modified_asset)


def test_version_semantics_revision_creation(tmp_path):
    """Verify an asset version is immutable and revisions create a new version without mutating the base version."""
    library = VisualAssetLibrary(storage_dir=tmp_path / "lib")
    img_v1 = tmp_path / "jester_v1.png"
    img_v2 = tmp_path / "jester_v2.png"
    img_v1.write_text("v1")
    img_v2.write_text("v2")

    base = VisualAsset(
        asset_id="JESTER_001_MASTER",
        version="v1",
        asset_type=VisualAssetType.CHARACTER_REFERENCE,
        scope=AssetScope.REUSABLE,
        character_id="JESTER_001",
        asset_path=img_v1,
        status=ApprovalStatus.APPROVED,
    )
    library.register_asset(base)

    # Create approved version revision v2
    revised = library.create_version_revision(
        base_asset_id="JESTER_001_MASTER",
        new_version="v2",
        new_asset_path=img_v2,
        notes="Approved character visual style refinement.",
    )

    assert revised.version == "v2"
    assert revised.asset_id == "JESTER_001_MASTER"
    assert revised.status == ApprovalStatus.APPROVED
    assert revised.provenance is not None
    assert "JESTER_001_MASTER:v1" in revised.provenance.source_reference_ids

    # Historical reproducibility: base v1 remains intact in registry
    base_retrieved = library.get_asset("JESTER_001_MASTER", version="v1")
    assert base_retrieved is not None
    assert base_retrieved.version == "v1"
    assert base_retrieved.asset_path == img_v1

    # Latest version retrieved by default
    latest_retrieved = library.get_asset("JESTER_001_MASTER")
    assert latest_retrieved is not None
    assert latest_retrieved.version == "v2"

    # Same version revision attempt must fail
    with pytest.raises(ValueError, match="must differ from existing version"):
        library.create_version_revision("JESTER_001_MASTER", "v2", img_v2)


def test_resolve_never_returns_unapproved_or_in_progress_asset(tmp_path):
    """Verify that resolution NEVER returns an unapproved candidate or in-progress request."""
    library = VisualAssetLibrary(storage_dir=tmp_path / "lib")

    # Create request and candidates for Jester "confused"
    req_spec = AssetRequirement(
        asset_type=VisualAssetType.EXPRESSION,
        character_id="JESTER_001",
        expression="confused",
        scope=AssetScope.REUSABLE,
    )
    request = library.create_request(req_spec)
    pkg = library.generate_candidates(request.request_id, count=2)

    # Package is in HUMAN_REVIEW, candidates exist, but none approved yet
    assert pkg.status == ApprovalStatus.HUMAN_REVIEW

    # Resolution MUST return NOT_FOUND
    res = library.resolve(req_spec)
    assert res.status == ResolutionStatus.NOT_FOUND
    assert res.matched_asset is None

    # Even if an unapproved asset was somehow added with status GENERATED, resolve filters it out
    unapproved_asset = VisualAsset(
        asset_id="JESTER_001_EXPR_CONFUSED",
        version="v1",
        asset_type=VisualAssetType.EXPRESSION,
        scope=AssetScope.REUSABLE,
        character_id="JESTER_001",
        expression="confused",
        asset_path=pkg.candidates[0].asset_path,
        status=ApprovalStatus.GENERATED,
    )
    # Manually insert to test safety invariant filter in resolve()
    library._assets["JESTER_001_EXPR_CONFUSED"] = unapproved_asset
    res_unapproved = library.resolve(req_spec)
    assert res_unapproved.status == ResolutionStatus.NOT_FOUND
    assert res_unapproved.matched_asset is None


def test_exact_tripartite_partial_semantics(tmp_path):
    """Verify exact tripartite semantics of FOUND, PARTIAL, and NOT_FOUND."""
    library = VisualAssetLibrary(storage_dir=tmp_path / "lib")
    library.seed_foundation_assets()

    # Case 1: NOT_FOUND - Requested asset itself does not exist in the library
    req_not_found = AssetRequirement(
        asset_type=VisualAssetType.EXPRESSION,
        character_id="JESTER_001",
        expression="non_existent_expression_xyz",
        scope=AssetScope.REUSABLE,
        dependencies=["PROP_MICROPHONE_001"],
    )
    res1 = library.resolve(req_not_found)
    assert res1.status == ResolutionStatus.NOT_FOUND
    assert res1.matched_asset is None
    assert "PROP_MICROPHONE_001" in res1.missing_dependencies

    # Case 2: PARTIAL - Requested asset itself exists and is approved, but dependency is missing
    req_partial = AssetRequirement(
        asset_type=VisualAssetType.EXPRESSION,
        character_id="JESTER_001",
        expression="smug",
        scope=AssetScope.REUSABLE,
        dependencies=["MISSING_TELEPROMPTER_001"],
    )
    res2 = library.resolve(req_partial)
    assert res2.status == ResolutionStatus.PARTIAL
    assert res2.matched_asset is not None
    assert res2.matched_asset.asset_id == "JESTER_001_EXPR_SMUG"
    assert res2.missing_dependencies == ["MISSING_TELEPROMPTER_001"]

    # Case 3: FOUND - Requested asset itself exists and is approved, AND all dependencies exist and are approved
    req_found = AssetRequirement(
        asset_type=VisualAssetType.EXPRESSION,
        character_id="JESTER_001",
        expression="smug",
        scope=AssetScope.REUSABLE,
        dependencies=["PROP_MICROPHONE_001"],  # Seeded prop exists
    )
    res3 = library.resolve(req_found)
    assert res3.status == ResolutionStatus.FOUND
    assert res3.matched_asset is not None
    assert res3.matched_asset.asset_id == "JESTER_001_EXPR_SMUG"
    assert res3.missing_dependencies == []

