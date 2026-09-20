"""Architectural Acceptance & Regression Test Suite for Multi-Character Lip-Sync Architecture.

Validates:
1. Architectural Acceptance Test: Adding a new character requires zero changes to
   DeterministicMouthCompositor, LipSyncService, Rhubarb integration, or core validation.
2. Adversarial Character B: Deliberately violates Jester assumptions (canvas 800x1000,
   placement 180x100 at 420, 480, raw sprites 100x60, distinct directory).
3. Production Mode vs Low-Level Mode Separation:
   - Supplying explicit placement in Production Mode fails fast with conflict error.
   - Missing animation_metadata in Production Mode fails fast and cannot be rescued by explicit placement.
   - Low-Level Mode strictly requires explicit placement.
4. Lineage Character Identity Preservation:
   - Animation base deriving from a reference of a different character is rejected.
5. Generic Canvas Containment:
   - Placements or replacement regions exceeding canvas bounds fail validation.
6. Generic Calibration Tooling:
   - generate_candidate_placements and generate_mouth_calibration run without auto-selecting
     winners and without mutating any production asset records.
"""

from pathlib import Path
import tempfile
import wave
import pytest
from PIL import Image

from video.lipsync.animation import (
    DeterministicMouthCompositor,
    MouthSpriteRegistry,
    get_character_resource_key,
    validate_character_compatibility,
)
from video.lipsync.calibration import (
    generate_candidate_placements,
    generate_mouth_calibration,
    MouthCalibrationResult,
)
from video.lipsync.models import (
    LipSyncCharacterIncompatibleError,
    LipSyncError,
    LipSyncMouthAssetIncompleteError,
    MouthPlacement,
    MouthShape,
    REQUIRED_MOUTH_SHAPES,
)
from video.lipsync.provider import MockLipSyncProvider
from video.lipsync.service import LipSyncService
from video.visuals.derivation import VisualAssetDerivationService, validate_animation_base
from video.visuals.library import VisualAssetLibrary
from video.visuals.models import (
    AnimationBaseMetadata,
    ApprovalStatus,
    AssetScope,
    CandidateProvenance,
    MouthReplacementRegion,
    ProductionAssetContext,
    VisualAsset,
    VisualAssetType,
)


@pytest.fixture
def multi_char_environment(tmp_path: Path):
    """Sets up a multi-character testing environment with synthetic characters A and B."""
    sprites_root = tmp_path / "sprites"

    # Helper to generate synthetic mouth sprites of custom dimensions
    def create_character_sprites(char_key: str, sprite_w: int, sprite_h: int):
        char_dir = sprites_root / char_key
        char_dir.mkdir(parents=True, exist_ok=True)
        for shape in REQUIRED_MOUTH_SHAPES:
            img = Image.new("RGBA", (sprite_w, sprite_h), (0, 0, 0, 0))
            # Put colored pixel in artwork area
            for y in range(sprite_h // 4, 3 * sprite_h // 4):
                for x in range(sprite_w // 4, 3 * sprite_w // 4):
                    img.putpixel((x, y), (200, 50, 50, 255))
            img.save(char_dir / f"mouth_{shape.value}.png")
        return char_dir

    # Character A (Anchor): 600x800 canvas, 80x45 raw sprites
    char_a_dir = create_character_sprites("anchor", 80, 45)
    char_a_canvas = Image.new("RGBA", (600, 800), (220, 200, 180, 255))
    char_a_path = tmp_path / "anchor_base.png"
    char_a_canvas.save(char_a_path)

    placement_a = MouthPlacement(center_x=300, center_y=350, width=120, height=68)
    region_a = MouthReplacementRegion(x=240, y=310, width=120, height=68)
    meta_a = AnimationBaseMetadata(mouth_placement=placement_a, mouth_replacement_region=region_a)

    asset_a = VisualAsset(
        asset_id="ANCHOR_001_LIPSYNC_BASE",
        version="v1",
        asset_type=VisualAssetType.ANIMATION_BASE,
        scope=AssetScope.REUSABLE,
        story_id=None,
        character_id="ANCHOR_001",
        parent_reference_id="ANCHOR_001_REF_MASTER",
        asset_path=char_a_path,
        status=ApprovalStatus.APPROVED,
        animation_metadata=meta_a,
    )
    ref_a = VisualAsset(
        asset_id="ANCHOR_001_REF_MASTER",
        version="v1",
        asset_type=VisualAssetType.CHARACTER_REFERENCE,
        scope=AssetScope.REUSABLE,
        story_id=None,
        character_id="ANCHOR_001",
        parent_reference_id=None,
        asset_path=char_a_path,
        status=ApprovalStatus.APPROVED,
    )

    # Character B (Correspondent — Adversarial): 800x1000 canvas, 100x60 raw sprites
    char_b_dir = create_character_sprites("correspondent", 100, 60)
    char_b_canvas = Image.new("RGBA", (800, 1000), (180, 200, 220, 255))
    char_b_path = tmp_path / "correspondent_base.png"
    char_b_canvas.save(char_b_path)

    placement_b = MouthPlacement(center_x=420, center_y=480, width=180, height=100)
    region_b = MouthReplacementRegion(x=330, y=430, width=180, height=100)
    meta_b = AnimationBaseMetadata(mouth_placement=placement_b, mouth_replacement_region=region_b)

    asset_b = VisualAsset(
        asset_id="CORRESPONDENT_001_LIPSYNC_BASE",
        version="v1",
        asset_type=VisualAssetType.ANIMATION_BASE,
        scope=AssetScope.REUSABLE,
        story_id=None,
        character_id="CORRESPONDENT_001",
        parent_reference_id="CORRESPONDENT_001_REF_MASTER",
        asset_path=char_b_path,
        status=ApprovalStatus.APPROVED,
        animation_metadata=meta_b,
    )
    ref_b = VisualAsset(
        asset_id="CORRESPONDENT_001_REF_MASTER",
        version="v1",
        asset_type=VisualAssetType.CHARACTER_REFERENCE,
        scope=AssetScope.REUSABLE,
        story_id=None,
        character_id="CORRESPONDENT_001",
        parent_reference_id=None,
        asset_path=char_b_path,
        status=ApprovalStatus.APPROVED,
    )

    # Synthetic audio file
    audio_path = tmp_path / "test_dialogue.wav"
    with wave.open(str(audio_path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(16000)
        wf.writeframes(b"\x00\x00" * 16000)  # 1.0s

    return {
        "sprites_root": sprites_root,
        "char_a": {"asset": asset_a, "ref": ref_a, "placement": placement_a, "region": region_a, "canvas_size": (600, 800)},
        "char_b": {"asset": asset_b, "ref": ref_b, "placement": placement_b, "region": region_b, "canvas_size": (800, 1000)},
        "audio_path": audio_path,
    }


def test_architectural_acceptance_zero_code_change(multi_char_environment):
    """Test 1: Character A and Character B execute through the exact same DeterministicMouthCompositor."""
    env = multi_char_environment
    sprites_root = env["sprites_root"]

    # Character A
    char_a = env["char_a"]
    reg_a = MouthSpriteRegistry(character_id="ANCHOR_001", sprites_base_dir=sprites_root)
    img_a = Image.open(char_a["asset"].asset_path)
    comp_a = DeterministicMouthCompositor(
        base_character_image=img_a,
        sprite_registry=reg_a,
        placement=char_a["placement"],
    )
    frame_a = comp_a.compose_frame(MouthShape.B)
    assert frame_a.size == (600, 800), "Frame A must match Canvas A dimensions"

    # Character B (Adversarial: 800x1000, 180x100 placement at 420, 480)
    char_b = env["char_b"]
    reg_b = MouthSpriteRegistry(character_id="CORRESPONDENT_001", sprites_base_dir=sprites_root)
    img_b = Image.open(char_b["asset"].asset_path)
    comp_b = DeterministicMouthCompositor(
        base_character_image=img_b,
        sprite_registry=reg_b,
        placement=char_b["placement"],
    )
    frame_b = comp_b.compose_frame(MouthShape.D)
    assert frame_b.size == (800, 1000), "Frame B must match Canvas B dimensions"

    # Verify placement top-left positioning without Jester constants
    top_left_a = char_a["placement"].top_left  # (300 - 60, 350 - 34) = (240, 316)
    top_left_b = char_b["placement"].top_left  # (420 - 90, 480 - 50) = (330, 430)
    assert top_left_a == (240, 316)
    assert top_left_b == (330, 430)


def test_production_mode_unconditional_placement_conflict_rejection(multi_char_environment, tmp_path: Path):
    """Test 2: Supplying explicit placement in Production Mode fails fast with conflict error."""
    env = multi_char_environment
    char_b = env["char_b"]
    audio = env["audio_path"]
    out_mp4 = tmp_path / "out_b.mp4"

    context = ProductionAssetContext(
        production_id="prod_test_001",
        story_id="story_001",
        authorized_assets={
            char_b["asset"].asset_id: char_b["asset"],
            char_b["ref"].asset_id: char_b["ref"],
        },
        canonical_characters={"CORRESPONDENT_001": char_b["ref"].asset_id},
        animation_bases={"CORRESPONDENT_001": char_b["asset"].asset_id},
    )

    service = LipSyncService(sprites_base_dir=env["sprites_root"])

    # Attempt to supply explicit placement even if identical to metadata -> Must FAIL FAST!
    with pytest.raises(LipSyncError) as exc:
        service.process(
            character_asset_path=char_b["asset"].asset_path,
            character_asset_id=char_b["asset"].asset_id,
            audio_source=audio,
            output_mp4_path=out_mp4,
            production_context=context,
            placement=char_b["placement"],  # FORBIDDEN in Production Mode
        )
    assert "Supplying explicit 'placement' is invalid in Production Mode" in str(exc.value)


def test_missing_metadata_in_production_mode_cannot_be_rescued(multi_char_environment, tmp_path: Path):
    """Test 3: Missing animation_metadata in Production Mode fails fast and cannot be rescued by explicit placement."""
    env = multi_char_environment
    char_b = env["char_b"]
    audio = env["audio_path"]
    out_mp4 = tmp_path / "out_rescue.mp4"

    # Strip animation_metadata
    broken_asset = char_b["asset"].model_copy(update={"animation_metadata": None})

    # When directly passing ANIMATION_BASE with animation_metadata=None
    service = LipSyncService(sprites_base_dir=env["sprites_root"])

    # 1. Without explicit placement -> Fails fast
    with pytest.raises(LipSyncError) as exc1:
        service.process(
            character_asset_path=broken_asset.asset_path,
            character_asset_id=broken_asset.asset_id,
            audio_source=audio,
            output_mp4_path=out_mp4,
            character_asset_metadata=broken_asset,
        )
    assert "Production rendering requires ANIMATION_BASE animation metadata" in str(exc1.value)

    # 2. With explicit placement -> Conflict check rejects it, CANNOT rescue
    with pytest.raises(LipSyncError) as exc2:
        service.process(
            character_asset_path=broken_asset.asset_path,
            character_asset_id=broken_asset.asset_id,
            audio_source=audio,
            output_mp4_path=out_mp4,
            character_asset_metadata=broken_asset,
            placement=char_b["placement"],
        )
    assert "invalid in Production Mode" in str(exc2.value)


def test_low_level_mode_requires_explicit_placement(multi_char_environment, tmp_path: Path):
    """Test 4: Low-level mode strictly requires explicit placement."""
    env = multi_char_environment
    char_a = env["char_a"]
    audio = env["audio_path"]
    out_mp4 = tmp_path / "out_lowlevel.mp4"

    service = LipSyncService(sprites_base_dir=env["sprites_root"])

    # Case 1: Low-level mode without placement -> Fails fast
    with pytest.raises(LipSyncError) as exc:
        service.process(
            character_asset_path=char_a["asset"].asset_path,
            character_asset_id=char_a["asset"].asset_id,
            audio_source=audio,
            output_mp4_path=out_mp4,
            character_asset_metadata=None,
            production_context=None,
            placement=None,
        )
    assert "MouthPlacement must be provided explicitly in low-level rendering mode" in str(exc.value)

    # Case 2: Low-level mode with explicit placement -> Succeeds!
    mp4, result = service.process(
        character_asset_path=char_a["asset"].asset_path,
        character_asset_id=char_a["asset"].asset_id,
        audio_source=audio,
        output_mp4_path=out_mp4,
        character_asset_metadata=None,
        production_context=None,
        placement=char_a["placement"],
    )
    assert mp4.is_file()
    assert result.audio_duration == 1.0


def test_character_preserving_lineage_validation(multi_char_environment):
    """Test 5: Animation base deriving from a reference of a different character is strictly rejected."""
    env = multi_char_environment
    asset_b = env["char_b"]["asset"]  # character_id = CORRESPONDENT_001
    ref_a = env["char_a"]["ref"]      # character_id = ANCHOR_001

    # Attempt cross-character derivation: Correspondent base deriving from Anchor reference
    errors = validate_animation_base(asset_b, reference_asset=ref_a)
    assert any("Parent reference character_id mismatch" in err for err in errors)
    assert any("CORRESPONDENT_001" in err and "ANCHOR_001" in err for err in errors)


def test_generic_canvas_containment_validation(multi_char_environment):
    """Test 6: Geometry exceeding canvas bounds fails validation."""
    env = multi_char_environment
    char_b = env["char_b"]
    cw, ch = char_b["canvas_size"]  # 800, 1000
    region_b = char_b["region"]
    placement_b = char_b["placement"]

    # 1. Placement exceeding canvas: center_x = 900, width = 200 -> bounds (800, py1, 1000, py2) > cw
    out_of_bounds_placement = MouthPlacement(center_x=900, center_y=480, width=200, height=100)
    meta_placement_error = AnimationBaseMetadata(
        mouth_placement=out_of_bounds_placement,
        mouth_replacement_region=region_b,
    )
    errors = meta_placement_error.validate_within_canvas(cw, ch)
    assert len(errors) > 0
    assert "MouthPlacement bounds" in errors[0]
    assert "exceed canvas dimensions" in errors[0]

    # 2. Replacement region exceeding canvas: y = 950, height = 100 -> bounds (330, 950, 510, 1050) > ch
    out_of_bounds_region = MouthReplacementRegion(x=330, y=950, width=180, height=100)
    meta_region_error = AnimationBaseMetadata(
        mouth_placement=placement_b,
        mouth_replacement_region=out_of_bounds_region,
    )
    errors_region = meta_region_error.validate_within_canvas(cw, ch)
    assert len(errors_region) > 0
    assert "MouthReplacementRegion bounds" in errors_region[0]
    assert "exceed canvas dimensions" in errors_region[0]


def test_generic_calibration_tooling_non_mutating(multi_char_environment, tmp_path: Path):
    """Test 7: Calibration tooling operates immutably on Character B without selecting a winner."""
    env = multi_char_environment
    char_b = env["char_b"]
    sprites_root = env["sprites_root"]
    calib_out = tmp_path / "calibration_output"

    # Generate candidate permutations cleanly decoupled from evaluation
    candidates = generate_candidate_placements(
        base_placement=char_b["placement"],
        scales=[0.9, 1.0],
        x_offsets=[-5, 5],
        y_offsets=[0],
    )
    assert len(candidates) == 4

    # Run evaluation
    result = generate_mouth_calibration(
        character_id="CORRESPONDENT_001",
        animation_base=char_b["asset"],
        candidate_placements=candidates,
        mouth_sprites_dir=sprites_root,
        mouth_shapes=[MouthShape.X, MouthShape.B],
        output_dir=calib_out,
    )

    assert isinstance(result, MouthCalibrationResult)
    assert result.character_id == "CORRESPONDENT_001"
    assert result.sheet_path is not None and result.sheet_path.is_file()
    assert result.report_path is not None and result.report_path.is_file()
    assert len(result.candidate_placements) == 4
    # Invariant: No automatic winner selection
    assert not hasattr(result, "best_placement")
    assert not hasattr(result, "winning_placement")
    assert "CORRESPONDENT_001" in result.report_markdown


def test_library_multi_character_animation_base_resolution(multi_char_environment, tmp_path: Path):
    """Test 8: VisualAssetLibrary supports multiple animation bases by character_id."""
    env = multi_char_environment
    lib = VisualAssetLibrary(storage_dir=tmp_path / "lib_assets")
    lib.seed_foundation_assets()

    # Register Character A and Character B animation bases
    lib.register_asset(env["char_a"]["asset"])
    lib.register_asset(env["char_b"]["asset"])

    # Resolve by character ID
    jester_base = lib.get_animation_base("JESTER_001")
    anchor_base = lib.get_animation_base("ANCHOR_001")
    corr_base = lib.get_animation_base("CORRESPONDENT_001")

    assert jester_base is not None and jester_base.asset_id == "JESTER_001_LIPSYNC_BASE"
    assert anchor_base is not None and anchor_base.asset_id == "ANCHOR_001_LIPSYNC_BASE"
    assert corr_base is not None and corr_base.asset_id == "CORRESPONDENT_001_LIPSYNC_BASE"

    all_bases = lib.list_animation_bases()
    base_ids = [b.asset_id for b in all_bases]
    assert "JESTER_001_LIPSYNC_BASE" in base_ids
    assert "ANCHOR_001_LIPSYNC_BASE" in base_ids
    assert "CORRESPONDENT_001_LIPSYNC_BASE" in base_ids
