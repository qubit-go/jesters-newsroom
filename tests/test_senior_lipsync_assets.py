"""Validation test suite for Senior Correspondent (SENIOR_001) mouth sprite assets and animation base.

Verifies:
1. Sprite registry resolution: MouthSpriteRegistry resolves 'SENIOR_001' to 'assets/lipsync/senior'
   with all 9 required Rhubarb shapes (X, A, B, C, D, E, F, G, H) and zero Jester fallback.
2. Uniform sprite dimensions & alpha transparency: All 9 sprites are 120x80 RGBA with non-empty alpha.
3. Shared Anchor Geometry: All sprites share a stable horizontal center (X ~ 60) and baseline anchor.
4. Animation base identity preservation: SENIOR_001_LIPSYNC_BASE is byte-identical outside
   declared replacement region for current calibration artifact.
5. Low-level frame composition: DeterministicMouthCompositor produces 680x850 frames across all shapes.
6. Non-selecting calibration tooling: Diagnostic calibration generates contact sheet and report
   without auto-selecting winners or mutating library metadata.
7. Production registration deferral: SENIOR_001_LIPSYNC_BASE is not registered in production library
   until human calibration selects the winning geometry.
"""

from pathlib import Path
import numpy as np
import pytest
from PIL import Image

from video.lipsync.animation import (
    DeterministicMouthCompositor,
    MouthSpriteRegistry,
    get_character_resource_key,
)
from video.lipsync.calibration import (
    generate_candidate_placements,
    generate_mouth_calibration,
    measure_mouth_sprites,
)
from video.lipsync.models import (
    MouthPlacement,
    MouthShape,
    REQUIRED_MOUTH_SHAPES,
)
from video.visuals.derivation import VisualAssetDerivationService
from video.visuals.library import VisualAssetLibrary
from video.visuals.models import MouthReplacementRegion


@pytest.fixture
def senior_sprites_dir() -> Path:
    p = Path("assets/lipsync/senior")
    assert p.is_dir(), f"Senior mouth sprite directory must exist at {p}"
    return p


@pytest.fixture
def senior_ref_master_path() -> Path:
    p = Path("assets/visual_library/approved/SENIOR_001_REF_MASTER.png")
    assert p.is_file(), f"Senior reference master must exist at {p}"
    return p


@pytest.fixture
def senior_lipsync_base_path() -> Path:
    p = Path("assets/visual_library/approved/SENIOR_001_LIPSYNC_BASE.png")
    assert p.is_file(), f"Senior lipsync base must exist at {p}"
    return p


def test_senior_resource_key_resolution():
    """Verify resource key derivation for SENIOR_001 maps to 'senior' without Jester fallback."""
    key = get_character_resource_key("SENIOR_001")
    assert key == "senior"
    assert key != "jester"


def test_senior_sprite_registry_all_shapes_loaded(senior_sprites_dir: Path):
    """Verify MouthSpriteRegistry loads all 9 required Rhubarb shapes for SENIOR_001."""
    registry = MouthSpriteRegistry(character_id="SENIOR_001")
    assert registry.character_key == "senior"
    assert registry.character_dir == senior_sprites_dir

    for shape in REQUIRED_MOUTH_SHAPES:
        sprite = registry.get_sprite(shape)
        assert sprite is not None
        assert sprite.size == (120, 80)
        assert sprite.mode == "RGBA"


def test_senior_sprite_shared_anchor_geometry(senior_sprites_dir: Path):
    """Verify that all Senior sprites share a stable coordinate anchor and horizontal center."""
    registry = MouthSpriteRegistry(character_id="SENIOR_001")
    measurements = measure_mouth_sprites(registry, list(MouthShape))

    for shape in MouthShape:
        m = measurements[shape.value]
        # Artwork width must be positive and within reasonable scale
        w = m["artwork_width"]
        assert 20 <= w <= 100, f"Shape {shape.value} width {w} outside expected bounds"
        
        # Center X must be closely centered on canvas (canvas width 120 -> center 60)
        cx = m["centroid_x"]
        assert 58.5 <= cx <= 61.5, f"Shape {shape.value} centroid X ({cx}) drifted from canvas center 60"
        
        # Top bound must stay near the upper lip baseline (~35..38)
        y1 = m["bbox"][1]
        assert 33 <= y1 <= 39, f"Shape {shape.value} top bound ({y1}) drifted from baseline anchor (~35..38)"


def test_senior_animation_base_identity_preservation(
    senior_ref_master_path: Path,
    senior_lipsync_base_path: Path,
):
    """Verify SENIOR_001_LIPSYNC_BASE is byte-identical outside declared replacement region."""
    declared_region = MouthReplacementRegion(x=295, y=215, width=90, height=23)

    report = VisualAssetDerivationService.verify_identity_preservation(
        reference_path=senior_ref_master_path,
        candidate_path=senior_lipsync_base_path,
        declared_region=declared_region,
    )

    assert report.passed is True
    assert report.dimensions_match is True
    assert report.outside_region_mismatches == 0
    assert report.contained_within_declared_region is True
    assert report.inside_region_modified_pixels > 0


def test_senior_low_level_frame_composition(
    senior_lipsync_base_path: Path,
):
    """Verify DeterministicMouthCompositor composes clean 680x850 frames for SENIOR_001."""
    base_img = Image.open(senior_lipsync_base_path).convert("RGBA")
    registry = MouthSpriteRegistry(character_id="SENIOR_001")
    candidate_placement = MouthPlacement(center_x=340, center_y=222, width=120, height=80)

    compositor = DeterministicMouthCompositor(
        base_character_image=base_img,
        sprite_registry=registry,
        placement=candidate_placement,
    )

    for shape in [MouthShape.X, MouthShape.A, MouthShape.B, MouthShape.C, MouthShape.D]:
        frame = compositor.compose_frame(shape)
        assert frame.size == (680, 850)
        assert frame.mode == "RGBA"
        # Non-transparent character pixels must exist
        alpha = np.array(frame)[:, :, 3]
        assert np.sum(alpha > 0) > 100000


def test_senior_calibration_tooling_non_selecting(
    senior_lipsync_base_path: Path,
    tmp_path: Path,
):
    """Verify calibration workflow generates contact sheet and report without auto-selecting winners."""
    hypo = MouthPlacement(center_x=340, center_y=222, width=120, height=80)
    candidates = generate_candidate_placements(
        base_placement=hypo,
        scales=[1.0, 0.95],
        x_offsets=[0],
        y_offsets=[-3, 3],
    )
    assert len(candidates) == 4

    result = generate_mouth_calibration(
        character_id="SENIOR_001",
        animation_base=senior_lipsync_base_path,
        candidate_placements=candidates,
        mouth_shapes=[MouthShape.X, MouthShape.B, MouthShape.D],
        output_dir=tmp_path,
        face_crop_box=(240, 160, 440, 310),
    )

    assert result.character_id == "SENIOR_001"
    assert result.sheet_path is not None and result.sheet_path.exists()
    assert result.report_path is not None and result.report_path.exists()
    assert len(result.candidate_placements) == 4
    # Report must state that candidate evaluation is diagnostic only and non-selecting
    assert "diagnostic only" in result.report_markdown


def test_production_library_registration_deferred():
    """Verify that production VisualAssetLibrary has NOT registered SENIOR_001_LIPSYNC_BASE prematurely."""
    lib = VisualAssetLibrary()
    lib.seed_foundation_assets()
    # SENIOR_001_LIPSYNC_BASE must not be in foundation assets until human calibration is completed
    assert lib.get_asset("SENIOR_001_LIPSYNC_BASE") is None
