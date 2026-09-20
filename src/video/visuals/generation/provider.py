"""Provider Abstraction and Deterministic Mock Provider for Phase 6D.

Guarantees complete decoupling between 6D services and concrete generation backends.
"""
from pathlib import Path
import time
from typing import Protocol, runtime_checkable
from PIL import Image, ImageDraw

from video.visuals.generation.deduplicator import compute_file_sha256
from video.visuals.generation.models import GeneratedCandidate, VisualGenerationRequest


@runtime_checkable
class VisualGenerationProvider(Protocol):
    """Provider-agnostic interface for image generation capabilities."""

    def generate(
        self,
        request: VisualGenerationRequest,
    ) -> list[GeneratedCandidate]:
        """Generate one or more image candidates for the specified request."""
        ...


class MockVisualGenerationProvider:
    """Deterministic, offline PIL-based generation provider for CI and fast testing."""

    def __init__(self, output_dir: Path | str = "assets/visual_library/candidates"):
        self.output_dir = Path(output_dir)
        self.output_dir.mkdir(parents=True, exist_ok=True)

    def generate(
        self,
        request: VisualGenerationRequest,
    ) -> list[GeneratedCandidate]:
        """Generates deterministic mock candidates matching requested aspect ratio and transparency."""
        start_time = time.perf_counter()
        candidates: list[GeneratedCandidate] = []

        # Parse target dimensions based on aspect ratio and resolution bounds
        min_w, min_h, max_w, max_h = request.resolution_constraints

        # Determine dimensions from aspect ratio
        ratio_str = request.aspect_ratio
        if ratio_str == "9:16":
            w, h = 1080, 1920
        elif ratio_str == "16:9":
            w, h = 1920, 1080
        elif ratio_str == "3:4":
            w, h = 900, 1200
        elif ratio_str == "4:3":
            w, h = 1200, 900
        else:  # 1:1 or default
            w, h = 1024, 1024

        # Clamp to constraints
        w = max(min_w, min(w, max_w))
        h = max(min_h, min(h, max_h))

        count = request.desired_valid_candidates

        import hashlib

        req_seed = int(hashlib.md5(f"{request.request_id}_{request.generation_attempt}".encode()).hexdigest()[:8], 16)

        for idx in range(1, count + 1):
            cand_id = f"{request.request_id}_cand_{request.generation_attempt}_{idx}"
            file_path = self.output_dir / f"{cand_id}.png"
            color_hue = (req_seed + idx * 45) % 255

            if request.transparency_required:
                # Create true RGBA image with transparent background (alpha=0)
                img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
                draw = ImageDraw.Draw(img)

                # Draw a centered subject silhouette leaving outer borders fully transparent
                margin_x = int(w * 0.20)
                margin_y = int(h * 0.15)
                subject_box = [margin_x, margin_y, w - margin_x, h - margin_y]

                primary_color = (60 + (color_hue % 180), 80, (180 + color_hue) % 255, 255)
                accent_color = (220, (140 + color_hue) % 255, (40 + color_hue) % 255, 255)

                # Rounded rectangle or oval for subject
                draw.rounded_rectangle(subject_box, radius=40, fill=primary_color)

                # Internal feature representing anchor/character or prop
                inner_box = [margin_x + 30, margin_y + 30, w - margin_x - 30, margin_y + int(h * 0.35)]
                draw.ellipse(inner_box, fill=accent_color)
            else:
                # Opaque RGB background (studio environment or graphic card)
                base_r = 20 + (color_hue % 30)
                base_g = 30 + ((color_hue * 2) % 30)
                base_b = 45 + ((color_hue * 3) % 30)
                img = Image.new("RGB", (w, h), (base_r, base_g, base_b))
                draw = ImageDraw.Draw(img)

                # Draw studio grid / broadcast backdrop
                draw.rectangle([0, int(h * 0.6), w, h], fill=(base_r + 15, base_g + 15, base_b + 15))
                draw.rectangle(
                    [int(w * 0.1), int(h * 0.1), int(w * 0.9), int(h * 0.5)],
                    outline=((base_r + 60) % 255, (base_g + 100) % 255, (base_b + 140) % 255),
                    width=6,
                )

            # Save PNG
            img.save(file_path, "PNG")

            duration_ms = (time.perf_counter() - start_time) * 1000
            sha256 = compute_file_sha256(file_path)

            candidates.append(
                GeneratedCandidate(
                    candidate_id=cand_id,
                    image_path=file_path,
                    image_sha256=sha256,
                    format="PNG",
                    dimensions=(w, h),
                    has_transparency=request.transparency_required,
                    generation_duration_ms=duration_ms,
                    provider_name="MockVisualGenerationProvider",
                    model_name="PIL-Mock-Generator-v1",
                    raw_metadata={"attempt": request.generation_attempt, "index": idx},
                )
            )

        return candidates
