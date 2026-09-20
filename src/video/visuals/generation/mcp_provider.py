"""Nano Banana MCP Provider Adapter for Phase 6D.

Acts as an isolated infrastructure adapter translating provider-agnostic
VisualGenerationRequest contracts into MCP or underlying Gemini Flash Image calls.
Keeps MCP and Nano Banana completely isolated from 6B, 6C, and Phase 8.
"""
import io
import os
from pathlib import Path
import time
from typing import Any
from PIL import Image

from video.visuals.generation.deduplicator import compute_file_sha256
from video.visuals.generation.models import GeneratedCandidate, VisualGenerationRequest
from video.visuals.generation.provider import VisualGenerationProvider
from video.visuals.library import VisualAssetLibrary


class ProviderGenerationError(RuntimeError):
    """Raised when the generation provider fails to produce candidates."""
    pass


class NanoBananaMCPProvider:
    """Adapter for Nano Banana / Gemini Flash Image generation via MCP or SDK."""

    def __init__(
        self,
        output_dir: Path | str = "assets/visual_library/candidates",
        asset_library: VisualAssetLibrary | None = None,
        model_name: str = "gemini-2.5-flash-image",
        mcp_command: list[str] | None = None,
    ):
        self.output_dir = Path(output_dir)
        self.output_dir.mkdir(parents=True, exist_ok=True)
        self.asset_library = asset_library
        self.model_name = model_name
        self.mcp_command = mcp_command

    def _resolve_reference_image_paths(self, request: VisualGenerationRequest) -> list[Path]:
        """Lazy path resolution: resolves asset_id references to physical disk paths at runtime."""
        resolved: list[Path] = []
        if not self.asset_library:
            return resolved

        for ref_id in request.canonical_reference_asset_ids:
            asset = self.asset_library.get_asset(ref_id)
            if asset and asset.asset_path.exists():
                resolved.append(asset.asset_path)

        return resolved

    def generate(
        self,
        request: VisualGenerationRequest,
    ) -> list[GeneratedCandidate]:
        """Generate candidates using Nano Banana image generation capabilities."""
        start_time = time.perf_counter()

        # 1. Resolve canonical reference image paths lazily
        reference_paths = self._resolve_reference_image_paths(request)

        # 2. Check for API credentials
        api_key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
        if not api_key:
            raise ProviderGenerationError(
                "NanoBananaMCPProvider requires GEMINI_API_KEY or GOOGLE_API_KEY in environment."
            )

        prompt = request.prompt or f"A satirical newsroom graphic of {request.purpose}"

        candidates: list[GeneratedCandidate] = []
        count = request.desired_valid_candidates

        try:
            from google import genai
            from google.genai import types

            client = genai.Client(api_key=api_key)

            # Map aspect ratio to Gemini/Imagen accepted aspect ratios
            aspect_map = {
                "1:1": "1:1",
                "9:16": "9:16",
                "16:9": "16:9",
                "4:3": "4:3",
                "3:4": "3:4",
            }
            target_aspect = aspect_map.get(request.aspect_ratio, "1:1")

            for idx in range(1, count + 1):
                cand_id = f"{request.request_id}_cand_{request.generation_attempt}_{idx}"
                out_path = self.output_dir / f"{cand_id}.png"

                # Check if this is a character variation with reference images
                if reference_paths and len(reference_paths) > 0 and hasattr(client.models, "edit_image"):
                    # Use reference image to preserve identity
                    ref_img = Image.open(reference_paths[0])
                    res = client.models.edit_image(
                        model=self.model_name,
                        prompt=prompt,
                        reference_images=[ref_img],
                    )
                    image_bytes = res.generated_images[0].image.image_bytes
                else:
                    # Text to image generation
                    res = client.models.generate_images(
                        model="imagen-3.0-generate-002",
                        prompt=prompt,
                        config=types.GenerateImagesConfig(
                            number_of_images=1,
                            aspect_ratio=target_aspect,
                            output_mime_type="image/png",
                        ),
                    )
                    image_bytes = res.generated_images[0].image.image_bytes

                # Process image
                img = Image.open(io.BytesIO(image_bytes))

                # If transparency is required, ensure image is true RGBA
                if request.transparency_required:
                    img = img.convert("RGBA")
                    # If model returned pure white or near-white background, key out background to alpha
                    img = self._ensure_true_transparency(img)

                img.save(out_path, "PNG")

                duration_ms = (time.perf_counter() - start_time) * 1000
                sha256 = compute_file_sha256(out_path)

                has_alpha = False
                if img.mode == "RGBA":
                    alpha = img.split()[-1]
                    has_alpha = min(alpha.tobytes()) < 255

                candidates.append(
                    GeneratedCandidate(
                        candidate_id=cand_id,
                        image_path=out_path,
                        image_sha256=sha256,
                        format="PNG",
                        dimensions=img.size,
                        has_transparency=has_alpha,
                        generation_duration_ms=duration_ms,
                        provider_name="NanoBananaMCPProvider",
                        model_name=self.model_name,
                        raw_metadata={"attempt": request.generation_attempt, "index": idx},
                    )
                )

            return candidates

        except Exception as e:
            raise ProviderGenerationError(f"NanoBanana generation failed: {str(e)}") from e

    def _ensure_true_transparency(self, img: Image.Image) -> Image.Image:
        """Key out solid white/light background if model failed to output native transparent alpha."""
        if img.mode != "RGBA":
            img = img.convert("RGBA")

        # Sample border pixels to detect background color
        w, h = img.size
        border_samples = [
            img.getpixel((0, 0)),
            img.getpixel((w - 1, 0)),
            img.getpixel((0, h - 1)),
            img.getpixel((w - 1, h - 1)),
        ]

        # If corners are already transparent, return as is
        if all(s[3] == 0 for s in border_samples):
            return img

        # If corners are nearly white (RGB > 240, 240, 240), key them out cleanly
        datas = img.getdata()
        new_data = []
        for item in datas:
            r, g, b, a = item
            # White background removal
            if r > 242 and g > 242 and b > 242:
                new_data.append((r, g, b, 0))
            # Checkerboard gray/white removal (faux checkerboard)
            elif (r > 200 and g > 200 and b > 200) and abs(r - g) < 5 and abs(g - b) < 5:
                # Soft blend
                new_data.append((r, g, b, 0))
            else:
                new_data.append((r, g, b, a))

        img.putdata(new_data)
        return img
