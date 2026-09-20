"""Visual Asset Derivation Service.

Handles deterministic derivation and verification of secondary visual artifacts
(e.g., animation-ready character bases) from approved canonical reference assets.
Decoupled from Phase 6D generative text-to-image synthesis.
"""

from pathlib import Path
from typing import Optional, Tuple
import numpy as np
from PIL import Image

from video.visuals.library import VisualAssetLibrary
from video.visuals.models import (
    ApprovalStatus,
    AnimationBaseMetadata,
    AssetScope,
    CandidateProvenance,
    IdentityPreservationReport,
    MouthPlacement,
    MouthReplacementRegion,
    VisualAsset,
    VisualAssetType,
)


class VisualAssetDerivationService:
    """Service managing deterministic derived visual assets and identity verification."""

    def __init__(self, asset_library: Optional[VisualAssetLibrary] = None):
        self.asset_library = asset_library

    @classmethod
    def verify_identity_preservation(
        cls,
        source: Image.Image | Path | str | None = None,
        base: Image.Image | Path | str | None = None,
        region: Optional[MouthReplacementRegion] = None,
        *,
        reference_path: Optional[Path | str] = None,
        candidate_path: Optional[Path | str] = None,
        declared_region: Optional[MouthReplacementRegion] = None,
        source_img: Optional[Image.Image] = None,
        base_img: Optional[Image.Image] = None,
    ) -> IdentityPreservationReport:
        """Verifies that an animation base is bit-for-bit identical to source outside the declared region.
        
        Guarantees:
          - Dimensions match.
          - Modes match (RGBA).
          - Every pixel outside region.bounds has 0 mismatches across all channels (RGB + Alpha).
          - Inside region.bounds, modified pixel count > 0 (the mouth was neutralized).
          - All modified pixels across the entire canvas are strictly contained within region.bounds.
        """
        # Resolve source image
        raw_source = source or source_img or reference_path
        if raw_source is None:
            raise ValueError("Must provide reference source image or path.")
        if isinstance(raw_source, (str, Path)):
            src_image = Image.open(raw_source).convert("RGBA")
        else:
            src_image = raw_source.convert("RGBA")

        # Resolve candidate/base image
        raw_base = base or base_img or candidate_path
        if raw_base is None:
            raise ValueError("Must provide candidate/base image or path.")
        if isinstance(raw_base, (str, Path)):
            bs_image = Image.open(raw_base).convert("RGBA")
        else:
            bs_image = raw_base.convert("RGBA")

        target_region = region or declared_region
        if target_region is None:
            raise ValueError("Must provide declared replacement region.")

        source_img = src_image
        base_img = bs_image
        region = target_region
        error_details = []

        dimensions_match = (source_img.size == base_img.size)
        if not dimensions_match:
            error_details.append(f"Dimensions mismatch: source={source_img.size} vs base={base_img.size}")

        mode_match = (source_img.mode == base_img.mode)
        if not mode_match:
            error_details.append(f"Mode mismatch: source={source_img.mode} vs base={base_img.mode}")

        w, h = source_img.size
        # Validate region bounds against canvas
        reg_bounds = region.bounds
        if reg_bounds[0] < 0 or reg_bounds[1] < 0 or reg_bounds[2] > w or reg_bounds[3] > h:
            error_details.append(
                f"Declared replacement region {reg_bounds} exceeds canvas dimensions ({w}, {h})"
            )

        # Convert to numpy for byte-level comparison
        source_arr = np.array(source_img)
        base_arr = np.array(base_img)

        # Ensure shapes match before diffing
        if source_arr.shape != base_arr.shape:
            # Cannot compare pixel-by-pixel if shapes differ
            report = IdentityPreservationReport(
                dimensions_match=dimensions_match,
                mode_match=mode_match,
                source_dimensions=source_img.size,
                base_dimensions=base_img.size,
                source_mode=source_img.mode,
                base_mode=base_img.mode,
                declared_replacement_region=region,
                outside_region_pixel_count=0,
                outside_region_mismatches=w * h,
                inside_region_pixel_count=0,
                inside_region_modified_pixels=0,
                actual_modified_bounding_box=None,
                contained_within_declared_region=False,
                error_details=error_details,
                passed=False,
            )
            return report

        # Difference map: True wherever any RGBA channel differs
        diff = (source_arr != base_arr).any(axis=2)

        # Mask of declared replacement region [y1:y2, x1:x2]
        mask_inside = np.zeros(diff.shape, dtype=bool)
        rx1, ry1, rx2, ry2 = reg_bounds
        # Clamp to bounds for slicing safety
        sx1, sy1 = max(0, rx1), max(0, ry1)
        sx2, sy2 = min(w, rx2), min(h, ry2)
        mask_inside[sy1:sy2, sx1:sx2] = True

        mask_outside = ~mask_inside
        outside_region_pixel_count = int(np.sum(mask_outside))
        outside_region_mismatches = int(np.sum(diff & mask_outside))

        inside_region_pixel_count = int(np.sum(mask_inside))
        inside_region_modified_pixels = int(np.sum(diff & mask_inside))

        if outside_region_mismatches > 0:
            error_details.append(
                f"Found {outside_region_mismatches} pixel mismatch(es) outside declared replacement region {reg_bounds}"
            )

        if inside_region_modified_pixels == 0:
            error_details.append(
                "Zero pixels were modified inside declared replacement region; mouth was not neutralized."
            )

        # Find actual bounding box of all modified pixels across entire canvas
        if np.any(diff):
            ys, xs = np.where(diff)
            min_x, max_x = int(np.min(xs)), int(np.max(xs))
            min_y, max_y = int(np.min(ys)), int(np.max(ys))
            # Half-open: (x1, y1, x2, y2) with x2, y2 exclusive
            actual_modified_bounding_box = (min_x, min_y, max_x + 1, max_y + 1)

            # Contained check: actual box must be within declared bounds
            contained_within_declared_region = (
                actual_modified_bounding_box[0] >= rx1
                and actual_modified_bounding_box[1] >= ry1
                and actual_modified_bounding_box[2] <= rx2
                and actual_modified_bounding_box[3] <= ry2
            )
            if not contained_within_declared_region:
                error_details.append(
                    f"Modified pixels box {actual_modified_bounding_box} spills outside declared region {reg_bounds}"
                )
        else:
            actual_modified_bounding_box = None
            contained_within_declared_region = False

        passed = (
            dimensions_match
            and mode_match
            and outside_region_mismatches == 0
            and inside_region_modified_pixels > 0
            and contained_within_declared_region
        )

        return IdentityPreservationReport(
            dimensions_match=dimensions_match,
            mode_match=mode_match,
            source_dimensions=source_img.size,
            base_dimensions=base_img.size,
            source_mode=source_img.mode,
            base_mode=base_img.mode,
            declared_replacement_region=region,
            outside_region_pixel_count=outside_region_pixel_count,
            outside_region_mismatches=outside_region_mismatches,
            inside_region_pixel_count=inside_region_pixel_count,
            inside_region_modified_pixels=inside_region_modified_pixels,
            actual_modified_bounding_box=actual_modified_bounding_box,
            contained_within_declared_region=contained_within_declared_region,
            error_details=error_details,
            passed=passed,
        )

    def register_animation_base(
        self,
        source_asset: VisualAsset,
        base_asset_id: str,
        base_image_path: Path,
        mouth_placement: MouthPlacement,
        mouth_replacement_region: MouthReplacementRegion,
    ) -> VisualAsset:
        """Verifies identity preservation and registers an ANIMATION_BASE asset in the library."""
        base_path = Path(base_image_path)
        if not base_path.is_file():
            raise FileNotFoundError(f"Base image file not found: {base_path}")

        source_img = Image.open(source_asset.asset_path).convert("RGBA")
        base_img = Image.open(base_path).convert("RGBA")

        report = self.verify_identity_preservation(
            source_img=source_img,
            base_img=base_img,
            region=mouth_replacement_region,
        )
        if not report.passed:
            errs = "; ".join(report.error_details)
            raise ValueError(f"Identity preservation check failed for animation base '{base_asset_id}': {errs}")

        provenance = CandidateProvenance(
            generation_method="PREPARED_ANIMATION_BASE",
            generator_version="v1.0.0",
            source_reference_ids=[source_asset.asset_id],
            generation_attempt=1,
            parent_candidate_ids=[],
        )

        anim_metadata = AnimationBaseMetadata(
            mouth_placement=mouth_placement,
            mouth_replacement_region=mouth_replacement_region,
        )

        derived_asset = VisualAsset(
            asset_id=base_asset_id,
            version=source_asset.version,
            asset_type=VisualAssetType.ANIMATION_BASE,
            scope=AssetScope.REUSABLE,
            story_id=None,
            character_id=source_asset.character_id,
            parent_reference_id=source_asset.asset_id,
            expression=source_asset.expression,
            pose=source_asset.pose,
            dependencies=list(source_asset.dependencies),
            asset_path=base_path,
            provenance=provenance,
            status=ApprovalStatus.APPROVED,
            animation_metadata=anim_metadata,
        )

        if self.asset_library:
            self.asset_library.register_asset(derived_asset)

        return derived_asset

    @classmethod
    def validate_animation_base(
        cls,
        asset: VisualAsset,
        reference_asset: Optional[VisualAsset] = None,
    ) -> list[str]:
        """Generic validation for an ANIMATION_BASE asset according to production architectural invariants.
        
        Verifies:
          - asset_type == ANIMATION_BASE
          - Valid character_id
          - Valid AnimationBaseMetadata with non-null placement and replacement region
          - Geometry contained within actual canvas dimensions
          - Character-preserving parent lineage (parent_reference belongs to same character_id)
          - Identity-preservation report if reference_asset is provided
          
        Returns:
            List of error strings (empty if valid).
        """
        errors: list[str] = []

        # 1. Asset type
        if asset.asset_type != VisualAssetType.ANIMATION_BASE:
            errors.append(
                f"Asset '{asset.asset_id}' has asset_type='{asset.asset_type.value}'; expected 'animation_base'."
            )

        # 2. Character ID
        if not asset.character_id or not asset.character_id.strip():
            errors.append(f"Asset '{asset.asset_id}' must specify a non-empty character_id.")

        # 3. Animation metadata
        if asset.animation_metadata is None:
            errors.append(f"Asset '{asset.asset_id}' must carry animation_metadata.")
        else:
            if asset.animation_metadata.mouth_placement is None:
                errors.append(f"Asset '{asset.asset_id}' animation_metadata must specify mouth_placement.")
            if asset.animation_metadata.mouth_replacement_region is None:
                errors.append(f"Asset '{asset.asset_id}' animation_metadata must specify mouth_replacement_region.")

        # 4. Canvas containment
        if asset.asset_path and Path(asset.asset_path).is_file() and asset.animation_metadata:
            try:
                with Image.open(asset.asset_path) as img:
                    cw, ch = img.size
                canvas_errs = asset.animation_metadata.validate_within_canvas(cw, ch)
                errors.extend(canvas_errs)
            except Exception as e:
                errors.append(f"Failed to inspect canvas dimensions for '{asset.asset_id}': {e}")

        # 5. Parent reference lineage & character preservation
        if not asset.parent_reference_id:
            errors.append(f"Animation base '{asset.asset_id}' must specify parent_reference_id.")
        elif reference_asset is not None:
            if reference_asset.asset_type != VisualAssetType.CHARACTER_REFERENCE:
                errors.append(
                    f"Parent asset '{reference_asset.asset_id}' has asset_type='{reference_asset.asset_type.value}'; "
                    f"expected 'character_reference'."
                )
            if reference_asset.character_id != asset.character_id:
                errors.append(
                    f"Parent reference character_id mismatch: animation base '{asset.asset_id}' "
                    f"has character_id='{asset.character_id}', but parent reference '{reference_asset.asset_id}' "
                    f"has character_id='{reference_asset.character_id}'."
                )
            if asset.parent_reference_id != reference_asset.asset_id:
                errors.append(
                    f"Parent reference ID mismatch: asset.parent_reference_id='{asset.parent_reference_id}' "
                    f"does not match supplied reference_asset.asset_id='{reference_asset.asset_id}'."
                )
            # 6. Identity preservation check if both images exist
            if (
                asset.animation_metadata
                and asset.animation_metadata.mouth_replacement_region
                and Path(asset.asset_path).is_file()
                and Path(reference_asset.asset_path).is_file()
            ):
                report = cls.verify_identity_preservation(
                    reference_path=reference_asset.asset_path,
                    candidate_path=asset.asset_path,
                    declared_region=asset.animation_metadata.mouth_replacement_region,
                )
                if not report.passed:
                    errors.extend(report.error_details)

        return errors


def validate_animation_base(
    asset: VisualAsset,
    reference_asset: Optional[VisualAsset] = None,
) -> list[str]:
    """Module-level convenience proxy for VisualAssetDerivationService.validate_animation_base."""
    return VisualAssetDerivationService.validate_animation_base(asset, reference_asset=reference_asset)

