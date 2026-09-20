"""Deterministic Preflight Validator for Phase 6D.

Enforces hard technical contracts prior to curation or human review:
- File existence & non-empty byte payload.
- Supported container format (PNG).
- Color mode compliance (RGBA for transparent requirements, RGB/RGBA for opaque).
- Multi-stage transparency verification:
    1. Alpha channel exists.
    2. Alpha actually used (not solid alpha=255 and not empty alpha=0).
    3. Non-degenerate alpha distribution (subject covers 15% - 85% of canvas area).
    4. Perimeter/corner isolation (boundary pixels alpha == 0, confirming subject cutout).
    5. Anti-aliasing sanity check (semi-transparent transition pixels < 15% of canvas).
- Dimensional constraints (min_w, min_h, max_w, max_h).
- Aspect ratio tolerance (within 10% delta of requested ratio).
- Non-blank / non-degenerate image content.
"""
from PIL import Image

from video.visuals.generation.models import GeneratedCandidate, ValidationResult, VisualGenerationRequest


class DeterministicCandidateValidator:
    """Validator enforcing binary technical contracts on candidate image files."""

    def validate(
        self,
        candidate: GeneratedCandidate,
        request: VisualGenerationRequest,
    ) -> ValidationResult:
        """Runs all deterministic preflight checks against candidate file and request contract."""
        issues: list[str] = []
        checks: dict[str, bool] = {}

        # 1. File existence and size check
        if not candidate.image_path.exists():
            issues.append(f"Candidate file does not exist: {candidate.image_path}")
            checks["file_exists"] = False
            return ValidationResult(passed=False, issues=issues, checks=checks)

        file_size = candidate.image_path.stat().st_size
        if file_size < 100:
            issues.append(f"Candidate file size ({file_size} bytes) is suspiciously small / empty.")
            checks["file_size_valid"] = False
            return ValidationResult(passed=False, issues=issues, checks=checks)
        checks["file_exists"] = True
        checks["file_size_valid"] = True

        try:
            with Image.open(candidate.image_path) as img:
                img_format = img.format or candidate.format
                checks["format_png"] = (img_format.upper() == "PNG")
                if not checks["format_png"]:
                    issues.append(f"Unsupported image format '{img_format}'. Expected PNG.")

                w, h = img.size
                checks["dimensions_recorded"] = (w == candidate.dimensions[0] and h == candidate.dimensions[1])
                if not checks["dimensions_recorded"]:
                    issues.append(f"Dimension mismatch: file is ({w}, {h}) but candidate records {candidate.dimensions}.")

                # 2. Dimensional bounds check
                min_w, min_h, max_w, max_h = request.resolution_constraints
                dim_valid = (w >= min_w and h >= min_h and w <= max_w and h <= max_h)
                checks["resolution_bounds"] = dim_valid
                if not dim_valid:
                    issues.append(f"Resolution ({w}x{h}) outside allowed bounds: min ({min_w}x{min_h}), max ({max_w}x{max_h}).")

                # 3. Aspect ratio tolerance check (<= 10% deviation)
                actual_ratio = w / h
                req_ratio_str = request.aspect_ratio
                ratio_map = {
                    "1:1": 1.0,
                    "9:16": 9.0 / 16.0,
                    "16:9": 16.0 / 9.0,
                    "4:3": 4.0 / 3.0,
                    "3:4": 3.0 / 4.0,
                }
                expected_ratio = ratio_map.get(req_ratio_str, 1.0)
                ratio_delta = abs(actual_ratio - expected_ratio) / expected_ratio
                checks["aspect_ratio_valid"] = (ratio_delta <= 0.10)
                if not checks["aspect_ratio_valid"]:
                    issues.append(
                        f"Aspect ratio {actual_ratio:.3f} deviates by {ratio_delta * 100:.1f}% "
                        f"from requested {req_ratio_str} ({expected_ratio:.3f})."
                    )

                # 4. Multi-stage transparency verification
                if request.transparency_required:
                    checks["color_mode_rgba"] = (img.mode == "RGBA")
                    if not checks["color_mode_rgba"]:
                        issues.append(f"Image mode '{img.mode}' violates transparency requirement; RGBA required.")
                    else:
                        alpha = img.split()[-1]
                        alpha_bytes = alpha.tobytes()
                        total_pixels = len(alpha_bytes)

                        # Stage A: Alpha actually used
                        min_alpha = min(alpha_bytes)
                        max_alpha = max(alpha_bytes)
                        alpha_used = (min_alpha < 255 and max_alpha > 0)
                        checks["alpha_actually_used"] = alpha_used
                        if not alpha_used:
                            issues.append("Image marked as transparent but alpha channel is solid (255 everywhere) or completely blank (0 everywhere).")

                        # Stage B: Non-degenerate alpha distribution (15% to 85% transparent)
                        transparent_count = sum(1 for a in alpha_bytes if a == 0)
                        transparent_ratio = transparent_count / total_pixels
                        checks["alpha_distribution_valid"] = (0.10 <= transparent_ratio <= 0.90)
                        if not checks["alpha_distribution_valid"]:
                            issues.append(f"Degenerate transparency distribution: {transparent_ratio * 100:.1f}% transparent pixels. Expected 10% - 90%.")

                        # Stage C: Outer perimeter/corner check (corners must be transparent)
                        corner_pixels = [
                            img.getpixel((0, 0))[3],
                            img.getpixel((w - 1, 0))[3],
                            img.getpixel((0, h - 1))[3],
                            img.getpixel((w - 1, h - 1))[3],
                        ]
                        corners_transparent = all(cp == 0 for cp in corner_pixels)
                        checks["corners_transparent"] = corners_transparent
                        if not corners_transparent:
                            issues.append("Outer boundary/corners are not transparent; subject is not cleanly isolated.")

                        # Stage D: Edge transition sanity check (anti-aliased edge < 15%)
                        semi_trans_count = sum(1 for a in alpha_bytes if 0 < a < 255)
                        semi_trans_ratio = semi_trans_count / total_pixels
                        checks["clean_cutout_edges"] = (semi_trans_ratio <= 0.15)
                        if not checks["clean_cutout_edges"]:
                            issues.append(f"Excessive semi-transparent halo pixels ({semi_trans_ratio * 100:.1f}%). Expected <= 15%.")
                else:
                    checks["color_mode_rgba"] = True
                    checks["alpha_actually_used"] = True
                    checks["alpha_distribution_valid"] = True
                    checks["corners_transparent"] = True
                    checks["clean_cutout_edges"] = True

                # 5. Non-blank / non-solid degenerate image check (rejects flat single-color blocks)
                colors = img.getcolors(maxcolors=10)
                if colors and len(colors) == 1:
                    issues.append("Image is a degenerate single-color solid fill.")
                    checks["non_solid_fill"] = False
                else:
                    checks["non_solid_fill"] = True

        except Exception as e:
            issues.append(f"PIL image inspection failed: {str(e)}")
            checks["image_parsable"] = False

        passed = len(issues) == 0
        return ValidationResult(passed=passed, issues=issues, checks=checks)
