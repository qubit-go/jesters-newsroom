"""Tests for Phase 6D GenerationStrategy."""
import hashlib
from pathlib import Path
import pytest

from video.visuals.consistency import DEFAULT_NEWSROOM_PROFILE, VisualConsistencyProfile
from video.visuals.generation.strategy import GenerationStrategy
from video.visuals.library import VisualAssetLibrary
from video.visuals.models import AssetRequest, AssetScope, VisualAssetType


@pytest.fixture
def strategy():
    return GenerationStrategy(consistency_profile=DEFAULT_NEWSROOM_PROFILE)


def test_strategy_character_variation_geometry_and_references(strategy):
    request = AssetRequest(
        request_id="REQ_JESTER_CONFUSED",
        scope=AssetScope.REUSABLE,
        asset_type=VisualAssetType.CHARACTER_VARIATION,
        character_id="JESTER_001",
        expression="confused",
        pose="scratching_head",
    )

    gen_req = strategy.derive_request(
        asset_request=request,
        desired_valid_candidates=2,
        max_attempts=3,
    )

    # 1. Geometry derivation: portrait 3:4, waist-up anchor framing, transparent alpha
    assert gen_req.aspect_ratio == "3:4"
    assert gen_req.orientation == "portrait"
    assert gen_req.framing == "waist_up"
    assert gen_req.transparency_required is True

    # 2. Canonical reference ID resolution
    assert "JESTER_001_REF_MASTER" in gen_req.canonical_reference_asset_ids

    # 3. Animation readiness metadata
    assert gen_req.character_animation_metadata is not None
    assert gen_req.character_animation_metadata.facing == "front"
    assert gen_req.character_animation_metadata.mouth_unobstructed is True
    assert gen_req.character_animation_metadata.animation_compatible is True

    # 4. Prompt formulation & hash
    assert gen_req.prompt is not None
    assert "modern digital newsroom satire" in gen_req.prompt
    assert "JESTER_001" in gen_req.prompt
    assert "CONFUSED" in gen_req.prompt
    assert "transparent alpha" in gen_req.prompt

    expected_hash = hashlib.sha256(gen_req.prompt.encode("utf-8")).hexdigest()
    assert gen_req.prompt_hash == expected_hash


def test_strategy_environment_geometry_and_forbids(strategy):
    request = AssetRequest(
        request_id="REQ_ENV_STUDIO",
        scope=AssetScope.REUSABLE,
        asset_type=VisualAssetType.ENVIRONMENT,
    )

    gen_req = strategy.derive_request(asset_request=request)

    # Landscape 16:9, opaque, wide shot
    assert gen_req.aspect_ratio == "16:9"
    assert gen_req.orientation == "landscape"
    assert gen_req.framing == "wide_shot"
    assert gen_req.transparency_required is False

    # Forbids human anchors in background scenery
    assert "people" in gen_req.forbidden_elements
    assert "news anchors" in gen_req.forbidden_elements


def test_strategy_prop_geometry(strategy):
    request = AssetRequest(
        request_id="REQ_PROP_MIC",
        scope=AssetScope.REUSABLE,
        asset_type=VisualAssetType.PROP,
    )

    gen_req = strategy.derive_request(asset_request=request)

    assert gen_req.aspect_ratio == "1:1"
    assert gen_req.orientation == "square"
    assert gen_req.transparency_required is True
