"""Tests for Phase 6A consistency profile and Phase 6D generation models."""
import pytest
from pydantic import ValidationError

from video.visuals.consistency import DEFAULT_NEWSROOM_PROFILE, VisualConsistencyProfile
from video.visuals.generation.models import (
    CandidateCurationResult,
    CharacterAssetMetadata,
    CuratedCandidate,
    GeneratedCandidate,
    RejectedCandidate,
    ValidationResult,
    VisualGenerationRequest,
)
from video.visuals.models import AssetScope, VisualAssetType


def test_visual_consistency_profile_defaults():
    profile = VisualConsistencyProfile()
    assert profile.profile_id == "NEWSROOM_BROADCAST_V1"
    assert "crisp vector" in profile.art_style
    assert "clean vector outlines" in profile.line_work
    assert "photorealistic humans" in profile.default_forbidden_elements
    assert "faux-transparency checkerboards" in profile.default_forbidden_elements

    # Profile is immutable
    with pytest.raises(ValidationError):
        profile.profile_id = "MUTATED"


def test_visual_generation_request_defaults_and_immutability():
    req = VisualGenerationRequest(
        request_id="REQ_TEST_001",
        asset_type=VisualAssetType.CHARACTER_VARIATION,
        purpose="Jester Confused anchor reaction",
        scope=AssetScope.REUSABLE,
        character_id="JESTER_001",
        canonical_reference_asset_ids=["JESTER_001_REF_MASTER"],
        aspect_ratio="3:4",
        orientation="portrait",
        transparency_required=True,
        desired_valid_candidates=2,
        max_attempts=3,
    )
    assert req.request_id == "REQ_TEST_001"
    assert req.desired_valid_candidates == 2
    assert req.max_attempts == 3
    assert req.generation_attempt == 1
    assert req.canonical_reference_asset_ids == ["JESTER_001_REF_MASTER"]
    # Prompt is an execution artifact, defaults to None on domain request
    assert req.prompt is None
    assert req.prompt_hash is None

    # Request is immutable
    with pytest.raises(ValidationError):
        req.desired_valid_candidates = 5


def test_character_animation_metadata():
    metadata = CharacterAssetMetadata(
        canonical_character_id="JESTER_001",
        pose="news_anchor_delivery",
        facing="front",
        face_visible=True,
        mouth_unobstructed=True,
        transparent_background=True,
        animation_compatible=True,
    )
    assert metadata.canonical_character_id == "JESTER_001"
    assert metadata.mouth_unobstructed is True
    assert metadata.animation_compatible is True


def test_curated_candidate_and_curation_result(tmp_path):
    dummy_path = tmp_path / "cand_01.png"
    dummy_path.write_bytes(b"DUMMY_PNG_DATA")

    cand1 = GeneratedCandidate(
        candidate_id="REQ_001_cand_1_1",
        image_path=dummy_path,
        image_sha256="abc123hash",
        format="PNG",
        dimensions=(900, 1200),
        has_transparency=True,
        generation_duration_ms=150.0,
        provider_name="MockProvider",
        model_name="PIL-Mock",
    )

    curated1 = CuratedCandidate(
        candidate=cand1,
        contract_adherence_score=0.95,
        rank=1,
        recommendation_tags=["EXACT_ASPECT_RATIO", "OPTIMAL_ALPHA_CUTOUT"],
        is_recommended=True,
        curation_notes=["Satisfies all dimensional contracts."],
    )

    result = CandidateCurationResult(
        request_id="REQ_001",
        curated_candidates=[curated1],
        rejected_candidates=[],
        top_candidate=curated1,
    )

    assert result.request_id == "REQ_001"
    assert len(result.curated_candidates) == 1
    assert result.top_candidate.contract_adherence_score == 0.95
    assert result.top_candidate.rank == 1
