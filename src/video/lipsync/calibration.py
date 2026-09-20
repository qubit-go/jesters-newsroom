"""Generic Character Mouth Geometry Calibration Tooling.

INVARIANTS:
1. Purely exploratory and diagnostic: never mutates VisualAsset, ProductionAssetContext,
   the visual library, or runtime lip-sync configurations.
2. Character-agnostic: receives character_id as domain identity, animation base, mouth sprites,
   and candidate placements; contains zero character-specific positioning logic or branches.
3. Candidate placements are treated as immutable input; never selects or persists a 'winner' automatically.
4. Candidate generation is cleanly decoupled from candidate evaluation.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple, Union, TYPE_CHECKING
import numpy as np
from PIL import Image, ImageDraw
from pydantic import BaseModel, ConfigDict, Field

from video.lipsync.animation import DeterministicMouthCompositor, MouthSpriteRegistry
from video.lipsync.models import MouthPlacement, MouthShape

if TYPE_CHECKING:
    from video.visuals.models import VisualAsset


class MouthCalibrationResult(BaseModel):
    """Structured diagnostic result produced by mouth geometry calibration evaluation."""
    model_config = ConfigDict(frozen=True)

    character_id: str = Field(..., description="Authoritative character identifier.")
    sheet_path: Optional[Path] = Field(default=None, description="Path to rendered contact sheet PNG if saved.")
    report_path: Optional[Path] = Field(default=None, description="Path to generated diagnostic Markdown report.")
    sprite_measurements: Dict[str, Dict[str, Any]] = Field(
        default_factory=dict,
        description="Alpha bounding box and centroid measurements per mouth shape.",
    )
    candidate_placements: List[MouthPlacement] = Field(
        default_factory=list,
        description="Evaluated candidate placements (immutable input).",
    )
    report_markdown: str = Field(default="", description="Diagnostic report content.")


def generate_candidate_placements(
    base_placement: MouthPlacement,
    scales: List[float],
    x_offsets: List[int],
    y_offsets: List[int],
) -> List[MouthPlacement]:
    """Generates immutable candidate placement permutations from scale and offset ranges.
    
    Args:
        base_placement: Reference base anchor and envelope.
        scales: Multipliers for width and height (e.g. [0.9, 1.0, 1.1]).
        x_offsets: Pixel shifts for center_x (e.g. [-8, 0, 8]).
        y_offsets: Pixel shifts for center_y (e.g. [-4, 0, 4]).
        
    Returns:
        List of generated MouthPlacement candidates.
    """
    candidates: List[MouthPlacement] = []
    for scale in scales:
        new_w = max(1, int(round(base_placement.width * scale)))
        new_h = max(1, int(round(base_placement.height * scale)))
        for dx in x_offsets:
            for dy in y_offsets:
                candidates.append(
                    MouthPlacement(
                        center_x=base_placement.center_x + dx,
                        center_y=base_placement.center_y + dy,
                        width=new_w,
                        height=new_h,
                    )
                )
    return candidates


def measure_mouth_sprites(
    registry: MouthSpriteRegistry,
    shapes: Optional[List[MouthShape]] = None,
) -> Dict[str, Dict[str, Any]]:
    """Analyzes non-transparent artwork bounds and visual centroids for mouth sprites."""
    target_shapes = shapes or list(MouthShape)
    measurements: Dict[str, Dict[str, Any]] = {}

    for shape in target_shapes:
        sprite = registry.get_sprite(shape)
        arr = np.array(sprite)
        alpha = arr[:, :, 3]
        y_indices, x_indices = np.where(alpha > 10)

        if len(x_indices) == 0:
            measurements[shape.value] = {
                "visible_pixels": 0,
                "canvas_size": sprite.size,
                "bbox": None,
                "centroid": None,
            }
            continue

        min_x, max_x = int(np.min(x_indices)), int(np.max(x_indices))
        min_y, max_y = int(np.min(y_indices)), int(np.max(y_indices))
        centroid_x = float(np.mean(x_indices))
        centroid_y = float(np.mean(y_indices))

        measurements[shape.value] = {
            "visible_pixels": int(len(x_indices)),
            "canvas_size": sprite.size,
            "bbox": (min_x, min_y, max_x + 1, max_y + 1),
            "artwork_width": max_x - min_x + 1,
            "artwork_height": max_y - min_y + 1,
            "artwork_center_x": (min_x + max_x) / 2.0,
            "artwork_center_y": (min_y + max_y) / 2.0,
            "centroid_x": centroid_x,
            "centroid_y": centroid_y,
            "canvas_center_x": sprite.size[0] / 2.0,
            "canvas_center_y": sprite.size[1] / 2.0,
            "dx_from_canvas_center": centroid_x - (sprite.size[0] / 2.0),
            "dy_from_canvas_center": centroid_y - (sprite.size[1] / 2.0),
        }

    return measurements


def generate_mouth_calibration(
    character_id: str,
    animation_base: Union[VisualAsset, Path, str, Image.Image],
    candidate_placements: List[MouthPlacement],
    mouth_sprites_dir: Optional[Union[Path, str]] = None,
    mouth_shapes: Optional[List[MouthShape]] = None,
    output_dir: Optional[Union[Path, str]] = None,
    face_crop_box: Optional[Tuple[int, int, int, int]] = None,
) -> MouthCalibrationResult:
    """Evaluates candidate placements against character mouth sprites and animation base.
    
    Produces a contact sheet and diagnostic report. Does NOT select a winner automatically
    and does NOT mutate any visual asset records.
    """
    if not candidate_placements:
        raise ValueError("candidate_placements must contain at least one MouthPlacement candidate.")

    # Resolve base character image
    if hasattr(animation_base, "asset_path"):
        base_img = Image.open(animation_base.asset_path).convert("RGBA")
    elif isinstance(animation_base, (str, Path)):
        base_img = Image.open(animation_base).convert("RGBA")
    elif isinstance(animation_base, Image.Image):
        base_img = animation_base.convert("RGBA")
    else:
        raise TypeError(f"Unsupported animation_base type: {type(animation_base)}")

    # Load mouth sprite registry for character
    registry = MouthSpriteRegistry(
        character_id=character_id,
        sprites_base_dir=Path(mouth_sprites_dir) if mouth_sprites_dir else None,
    )

    shapes_to_test = mouth_shapes or [MouthShape.X, MouthShape.B, MouthShape.D]
    sprite_measurements = measure_mouth_sprites(registry, shapes_to_test)

    # Determine face crop box if not explicitly provided
    cw, ch = base_img.size
    if face_crop_box is not None:
        crop_box = face_crop_box
    else:
        p0 = candidate_placements[0]
        crop_w = min(cw, max(240, p0.width * 2))
        crop_h = min(ch, max(200, p0.height * 2))
        x1 = max(0, min(cw - crop_w, p0.center_x - crop_w // 2))
        y1 = max(0, min(ch - crop_h, p0.center_y - crop_h // 2))
        crop_box = (x1, y1, x1 + crop_w, y1 + crop_h)

    crop_w = crop_box[2] - crop_box[0]
    crop_h = crop_box[3] - crop_box[1]

    # Render contact sheet
    col_w = crop_w + 20
    row_h = crop_h + 50
    pad = 20
    sheet_w = pad * 2 + len(shapes_to_test) * col_w
    sheet_h = pad * 2 + len(candidate_placements) * row_h

    sheet_img = Image.new("RGBA", (sheet_w, sheet_h), (25, 25, 30, 255))
    draw = ImageDraw.Draw(sheet_img)

    for r_idx, placement in enumerate(candidate_placements):
        compositor = DeterministicMouthCompositor(
            base_character_image=base_img,
            sprite_registry=registry,
            placement=placement,
        )
        label = f"Candidate #{r_idx + 1}: {placement.width}x{placement.height} at ({placement.center_x}, {placement.center_y})"
        draw.text((pad + 10, pad + r_idx * row_h + 5), label, fill=(255, 215, 0, 255))

        for c_idx, shape in enumerate(shapes_to_test):
            frame = compositor.compose_frame(shape)
            face = frame.crop(crop_box)
            x_pos = pad + c_idx * col_w + 10
            y_pos = pad + r_idx * row_h + 30
            sheet_img.paste(face, (x_pos, y_pos))
            draw.text((x_pos + 5, y_pos - 18), f"Shape {shape.value}", fill=(200, 200, 200, 255))

    # Generate diagnostic report markdown
    report_lines = [
        f"# Mouth Geometry Calibration Report — {character_id}",
        "",
        "## Evaluated Candidates",
        "",
        "| Candidate | Width | Height | Center X | Center Y | Bounds (x1, y1, x2, y2) |",
        "| :--- | :--- | :--- | :--- | :--- | :--- |",
    ]
    for idx, p in enumerate(candidate_placements):
        report_lines.append(
            f"| #{idx + 1} | {p.width} | {p.height} | {p.center_x} | {p.center_y} | {p.bounds} |"
        )

    report_lines.extend([
        "",
        "## Sprite Artwork Measurements",
        "",
        "| Shape | Canvas Size | Bounding Box | Centroid | Center Offset (dX, dY) |",
        "| :--- | :--- | :--- | :--- | :--- |",
    ])
    for s_name, m in sprite_measurements.items():
        if m.get("bbox"):
            bbox_str = f"{m['bbox']}"
            centroid_str = f"({m['centroid_x']:.1f}, {m['centroid_y']:.1f})"
            offset_str = f"({m['dx_from_canvas_center']:+.1f}, {m['dy_from_canvas_center']:+.1f})"
            report_lines.append(
                f"| {s_name} | {m['canvas_size']} | {bbox_str} | {centroid_str} | {offset_str} |"
            )
        else:
            report_lines.append(f"| {s_name} | {m['canvas_size']} | None | None | None |")

    report_lines.extend([
        "",
        "> [!NOTE]",
        "> Candidate evaluation is diagnostic only. The calibration tool does NOT auto-select a winner.",
        "> Inspect the contact sheet and freeze your selected MouthPlacement into the character's AnimationBaseMetadata.",
        "",
    ])
    report_md = "\n".join(report_lines)

    sheet_path: Optional[Path] = None
    report_path: Optional[Path] = None

    if output_dir:
        out_dir = Path(output_dir)
        out_dir.mkdir(parents=True, exist_ok=True)
        key = registry.character_key
        sheet_path = out_dir / f"{key}_mouth_calibration_sheet.png"
        report_path = out_dir / f"{key}_mouth_calibration_report.md"
        sheet_img.save(sheet_path)
        report_path.write_text(report_md, encoding="utf-8")

    return MouthCalibrationResult(
        character_id=character_id,
        sheet_path=sheet_path,
        report_path=report_path,
        sprite_measurements=sprite_measurements,
        candidate_placements=list(candidate_placements),
        report_markdown=report_md,
    )
