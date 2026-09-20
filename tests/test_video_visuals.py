"""Unit tests for Phase 6A: Visual Design System & Contracts."""
from pathlib import Path
import pytest
from pydantic import ValidationError

from newsroom.models import (
    ClaimVerificationStatus,
    JesterVideoScript,
    VideoBeat,
    VideoFormat,
    VideoScene,
    VideoSpeaker,
)
from video.visuals import (
    AssetManifest,
    AssetScope,
    VisualAsset,
    VisualAssetType,
    VisualMotion,
    VisualPlan,
)


def test_visual_asset_construction_and_type_enforcement():
    """Verify VisualAsset construction, field preservation, Path semantics, and VisualAssetType constraint."""
    path = Path("assets/characters/jester_smug.png")
    asset = VisualAsset(
        asset_id="char_jester_smug",
        asset_path=path,
        asset_type=VisualAssetType.CHARACTER,
        scope=AssetScope.REUSABLE,
    )

    assert asset.asset_id == "char_jester_smug"
    assert asset.asset_path == path
    assert isinstance(asset.asset_path, Path)
    assert asset.asset_type == VisualAssetType.CHARACTER
    assert asset.asset_type.value == "character"
    assert asset.scope == AssetScope.REUSABLE

    # Reject invalid asset types (e.g. "banana")
    with pytest.raises(ValidationError):
        VisualAsset(
            asset_id="invalid_1",
            asset_path=Path("dummy.png"),
            asset_type="banana",  # type: ignore
            scope=AssetScope.REUSABLE,
        )


def test_visual_motion_serialization_and_values():
    """Verify all defined VisualMotion values serialize correctly to expected strings."""
    expected = {
        VisualMotion.STATIC: "static",
        VisualMotion.SLOW_ZOOM_IN: "slow_zoom_in",
        VisualMotion.SLOW_ZOOM_OUT: "slow_zoom_out",
        VisualMotion.PAN_LEFT: "pan_left",
        VisualMotion.PAN_RIGHT: "pan_right",
    }
    for motion_enum, expected_str in expected.items():
        assert motion_enum.value == expected_str
        assert motion_enum == expected_str


def test_visual_plan_contract_and_defaults():
    """Verify required fields, optional defaults, and serialization of VisualPlan."""
    plan = VisualPlan(scene_id="SCENE-001")

    assert plan.scene_id == "SCENE-001"
    assert plan.assets == []
    assert plan.primary_asset is None
    assert plan.motion == VisualMotion.STATIC
    assert plan.caption is None
    assert plan.epistemic_marker is None

    asset = VisualAsset(
        asset_id="bg_parliament",
        asset_path=Path("assets/backgrounds/parliament.png"),
        asset_type=VisualAssetType.BACKGROUND,
        scope=AssetScope.REUSABLE,
    )
    full_plan = VisualPlan(
        scene_id="SCENE-002",
        assets=[asset],
        primary_asset="bg_parliament",
        motion=VisualMotion.SLOW_ZOOM_IN,
        caption="PARLIAMENT DEBATE",
        epistemic_marker=ClaimVerificationStatus.VERIFIED,
    )
    assert len(full_plan.assets) == 1
    assert full_plan.primary_asset == "bg_parliament"
    assert full_plan.motion == VisualMotion.SLOW_ZOOM_IN
    assert full_plan.caption == "PARLIAMENT DEBATE"
    assert full_plan.epistemic_marker == ClaimVerificationStatus.VERIFIED


def test_visual_plan_scene_id_correlation():
    """Verify VisualPlan correlates directly to originating VideoScene.scene_id without modification."""
    scene = VideoScene(
        scene_id="SCENE-005",
        beat=VideoBeat.INTERPRETATION,
        target_duration=10.0,
        speaker=VideoSpeaker.JESTER,
        claim_ids=["CLM-002"],
        dialogue="So naturally everyone has an opinion and nobody checked the receipts!",
        visual="Jester delivering satirical commentary with spinning question mark icons.",
    )

    plan = VisualPlan(scene_id=scene.scene_id)
    assert plan.scene_id == scene.scene_id
    assert plan.scene_id == "SCENE-005"


def test_epistemic_marker_reuses_claim_verification_status():
    """Verify that epistemic_marker accepts existing ClaimVerificationStatus values and None."""
    statuses = [
        ClaimVerificationStatus.VERIFIED,
        ClaimVerificationStatus.PROBABLE,
        ClaimVerificationStatus.DISPUTED,
        ClaimVerificationStatus.UNSUPPORTED,
    ]

    for st in statuses:
        plan = VisualPlan(scene_id="SCENE-TEST", epistemic_marker=st)
        assert plan.epistemic_marker == st

    plan_none = VisualPlan(scene_id="SCENE-TEST", epistemic_marker=None)
    assert plan_none.epistemic_marker is None
    assert plan_none.epistemic_marker != ClaimVerificationStatus.VERIFIED


def test_visual_plan_creation_does_not_modify_scene_dialogue():
    """Verify that constructing a VisualPlan does not mutate the source VideoScene.dialogue."""
    canonical_text = (
        "In our lead investigation: Official records confirm the NDPS Act remains governing law."
    )
    scene = VideoScene(
        scene_id="SCENE-002",
        beat=VideoBeat.LEAD_FACT,
        target_duration=10.0,
        speaker=VideoSpeaker.SENIOR,
        claim_ids=["CLM-001"],
        dialogue=canonical_text,
        visual="Anchor at broadcast news desk.",
        caption="[VERIFIED] Official records confirmed",
    )

    original_dialogue = scene.dialogue

    plan = VisualPlan(
        scene_id=scene.scene_id,
        caption=scene.caption,
        epistemic_marker=ClaimVerificationStatus.VERIFIED,
    )

    assert scene.dialogue == original_dialogue
    assert scene.dialogue == canonical_text


def test_seven_beat_coverage_with_visual_plans():
    """Verify that representative scenes for all seven beats can be represented by visual plans."""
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
            target_duration=5.0 if b in (VideoBeat.HOOK, VideoBeat.PUNCHLINE) else 10.0,
            speaker=VideoSpeaker.JESTER if b in (VideoBeat.HOOK, VideoBeat.REACTION, VideoBeat.INTERPRETATION, VideoBeat.PUNCHLINE) else VideoSpeaker.SENIOR,
            dialogue=f"Dialogue for beat {b.value}",
            visual=f"Visual for beat {b.value}",
        )
        for i, b in enumerate(beats)
    ]

    script = JesterVideoScript(
        title="Seven Beat Visual Test",
        hook="Visual Hook",
        target_duration=60.0,
        format=VideoFormat.STANDARD_7_BEAT,
        scenes=scenes,
    )

    plans = [
        VisualPlan(
            scene_id=s.scene_id,
            motion=VisualMotion.SLOW_ZOOM_IN if s.beat == VideoBeat.HOOK else VisualMotion.STATIC,
            caption=f"CAPTION: {s.beat.value}",
        )
        for s in script.scenes
    ]

    assert len(plans) == 7
    for scene, plan in zip(script.scenes, plans):
        assert plan.scene_id == scene.scene_id


def test_asset_manifest_construction():
    """Verify empty and populated AssetManifest construction and serialization."""
    empty_manifest = AssetManifest()
    assert empty_manifest.assets == []

    asset1 = VisualAsset(
        asset_id="char_jester_excited",
        asset_path=Path("assets/characters/jester_excited.png"),
        asset_type=VisualAssetType.CHARACTER,
        scope=AssetScope.REUSABLE,
    )
    asset2 = VisualAsset(
        asset_id="prop_newspaper_headline",
        asset_path=Path("assets/props/newspaper_headline.png"),
        asset_type=VisualAssetType.PROP,
        scope=AssetScope.REUSABLE,
    )

    manifest = AssetManifest(assets=[asset1, asset2])
    assert len(manifest.assets) == 2
    assert manifest.assets[0].asset_id == "char_jester_excited"
    assert manifest.assets[1].asset_type == VisualAssetType.PROP

    dumped = manifest.model_dump_json()
    reloaded = AssetManifest.model_validate_json(dumped)
    assert len(reloaded.assets) == 2
    assert reloaded.assets[0].asset_id == asset1.asset_id
