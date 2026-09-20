"""Mouth sprite registry, character validation, and deterministic animation composition."""

import math
from pathlib import Path
import re
from typing import Dict, List, Optional, Tuple
from PIL import Image

from video.lipsync.models import (
    MouthShape,
    MouthCue,
    MouthPlacement,
    REQUIRED_MOUTH_SHAPES,
    JESTER_POC_MOUTH_PLACEMENT,
    LipSyncMouthAssetIncompleteError,
    LipSyncCharacterIncompatibleError,
    LipSyncOutputInvalidError,
)

# Optional import from Phase 6B/6D for character metadata
try:
    from visual_library.models import CharacterAssetMetadata
except ImportError:
    CharacterAssetMetadata = None


def get_character_resource_key(character_id: str) -> str:
    """Derives the resource folder key for mouth sprites from a character ID.
    
    INVARIANT:
    character_id is the authoritative domain identity.
    resource_key is strictly an implementation detail for filesystem resource lookup.
    A resource lookup failure must never cause the system to infer, normalize, or
    substitute a different character identity.
    """
    clean = character_id.strip().lower()
    for suffix in ["_lipsync_base", "_ref_master", "_base", "_master"]:
        if clean.endswith(suffix):
            clean = clean[:-len(suffix)]
    clean = re.sub(r'_\d+$', '', clean)
    return clean


# Backwards-compatibility alias
normalize_character_id = get_character_resource_key


class MouthSpriteRegistry:
    """Loads and verifies character-specific transparent mouth sprites.
    
    Enforces the sprite completeness invariant at initialization.
    """

    def __init__(
        self,
        character_id: str,
        sprites_base_dir: Optional[Path] = None,
        resource_key: Optional[str] = None,
    ):
        self.character_id = character_id
        self.character_key = resource_key or get_character_resource_key(character_id)
        
        base = Path(sprites_base_dir) if sprites_base_dir else Path("assets/lipsync")
        self.character_dir = base / self.character_key

        if not self.character_dir.is_dir():
            raise LipSyncMouthAssetIncompleteError(
                f"Mouth sprite directory not found: '{self.character_dir}'. "
                f"Character: {character_id}"
            )

        self._sprites: Dict[MouthShape, Image.Image] = {}
        self._load_and_validate()

    def _load_and_validate(self) -> None:
        """Loads all required sprites or raises LipSyncMouthAssetIncompleteError with missing shapes."""
        missing: List[str] = []
        for shape in sorted(REQUIRED_MOUTH_SHAPES, key=lambda s: s.value):
            filename = f"mouth_{shape.value}.png"
            sprite_path = self.character_dir / filename
            if not sprite_path.is_file():
                missing.append(shape.value)
            else:
                try:
                    img = Image.open(sprite_path).convert("RGBA")
                    self._sprites[shape] = img
                except Exception as e:
                    missing.append(f"{shape.value} (corrupted: {e})")

        if missing:
            missing_str = ", ".join(missing)
            raise LipSyncMouthAssetIncompleteError(
                f"Missing mouth sprites for shapes: {missing_str}. Character: {self.character_id}"
            )

    def get_sprite(self, shape: MouthShape) -> Image.Image:
        """Retrieves loaded sprite for a mouth shape."""
        if shape not in self._sprites:
            raise LipSyncOutputInvalidError(
                f"Sprite for shape '{shape.value}' not loaded for character '{self.character_id}'"
            )
        return self._sprites[shape]


def validate_character_compatibility(
    character_asset_metadata: Optional[object],
    character_id: str,
    target_character_key: str,
) -> None:
    """Validates that character asset metadata allows animation and matches canonical identity.
    
    Raises:
        LipSyncCharacterIncompatibleError: If metadata rejects animation or identity mismatches.
    """
    asset_key = normalize_character_id(character_id)
    if asset_key != target_character_key:
        if character_asset_metadata is not None and hasattr(character_asset_metadata, "asset_type"):
            actual_char = getattr(character_asset_metadata, "character_id", character_id)
            actual_type = getattr(character_asset_metadata, "asset_type", "unknown")
            actual_type_str = actual_type.value if hasattr(actual_type, "value") else str(actual_type)
            expected_char = f"{target_character_key.upper()}_001"
            raise LipSyncCharacterIncompatibleError(
                f"Asset '{character_id}' has character_id='{actual_char}' and asset_type='{actual_type_str}'; expected character_id='{expected_char}'."
            )
        raise LipSyncCharacterIncompatibleError(
            f"Character identity mismatch: character asset '{character_id}' (key: {asset_key}) "
            f"does not match mouth sprite registry character key '{target_character_key}'"
        )

    if character_asset_metadata is not None:
        # Check explicit asset_type requirement (Phase 7A follow-up: must be ANIMATION_BASE)
        if hasattr(character_asset_metadata, "asset_type"):
            actual_type = getattr(character_asset_metadata, "asset_type")
            actual_type_str = actual_type.value if hasattr(actual_type, "value") else str(actual_type)
            if actual_type_str != "animation_base":
                raise LipSyncCharacterIncompatibleError(
                    f"Asset '{character_id}' has asset_type='{actual_type_str}'; lip-sync animation requires asset_type='animation_base'."
                )
        if hasattr(character_asset_metadata, "animation_metadata"):
            if getattr(character_asset_metadata, "animation_metadata") is None:
                raise LipSyncCharacterIncompatibleError(
                    f"Asset '{character_id}' must carry animation_metadata."
                )

        # Check standard 6B/6D attributes if present
        face_visible = getattr(character_asset_metadata, "face_visible", True)
        mouth_unobstructed = getattr(character_asset_metadata, "mouth_unobstructed", True)
        animation_compatible = getattr(character_asset_metadata, "animation_compatible", True)

        incompatibilities = []
        if not face_visible:
            incompatibilities.append("face_visible is False")
        if not mouth_unobstructed:
            incompatibilities.append("mouth_unobstructed is False")
        if not animation_compatible:
            incompatibilities.append("animation_compatible is False")

        if incompatibilities:
            raise LipSyncCharacterIncompatibleError(
                f"Character asset '{character_id}' is incompatible with lip-sync: "
                + ", ".join(incompatibilities)
            )


def resolve_frame_shape(
    frame_idx: int,
    fps: int,
    cues: List[MouthCue],
    audio_duration: float,
    terminal_silence_tolerance: float = 0.5,
) -> MouthShape:
    """Resolves a single frame to exactly one MouthShape on half-open intervals [start, end).
    
    Guarantees:
      - A frame timestamp t = frame_idx / fps resolving to a cue returns that cue's shape.
      - A frame falling into permitted terminal silence returns MouthShape.X.
      - Any mid-timeline gap or overlapping ambiguity raises LipSyncOutputInvalidError.
    """
    t = frame_idx / float(fps)

    # Find matching cues on [start, end)
    matched: List[MouthCue] = [cue for cue in cues if cue.start <= t < cue.end]

    if len(matched) == 1:
        return matched[0].mouth_shape

    if len(matched) > 1:
        shapes = [c.mouth_shape.value for c in matched]
        raise LipSyncOutputInvalidError(
            f"Ambiguous overlapping cues at frame {frame_idx} (t={t:.4f}s): {shapes}"
        )

    # If t is at or beyond the last cue's end, check if it is within permitted terminal silence
    if cues and t >= cues[-1].end:
        silence_gap = audio_duration - cues[-1].end
        if silence_gap <= terminal_silence_tolerance:
            return MouthShape.X

    # If t is at the boundary of audio duration
    if cues and math.isclose(t, audio_duration, abs_tol=1.0 / fps):
        return MouthShape.X

    raise LipSyncOutputInvalidError(
        f"No mouth cue assigned for frame {frame_idx} at t={t:.4f}s (gaps not permitted)"
    )


class DeterministicMouthCompositor:
    """Renders composited frames by overlaying mouth shapes onto a static character asset."""

    def __init__(
        self,
        base_character_image: Image.Image,
        sprite_registry: MouthSpriteRegistry,
        placement: MouthPlacement,
    ):
        if placement is None:
            raise ValueError("DeterministicMouthCompositor requires an explicit MouthPlacement instance.")
        self.base_image = base_character_image.convert("RGBA")
        self.registry = sprite_registry
        self.placement = placement
        self._precomposed: Dict[MouthShape, Image.Image] = {}
        self._precompose_all()

    def compose_frame(self, shape: MouthShape) -> Image.Image:
        """Compose a single frame independently from base_image.copy().
        
        INVARIANT:
        base + exactly 1 mouth sprite = frame.
        No accumulation: frame_2 == compose(base, D) != compose(frame_1, D).
        """
        top_left = self.placement.top_left
        sprite = self.registry.get_sprite(shape)
        if sprite.size != (self.placement.width, self.placement.height):
            sprite = sprite.resize(
                (self.placement.width, self.placement.height),
                Image.Resampling.LANCZOS,
            )
        comp = self.base_image.copy()
        comp.paste(sprite, top_left, sprite)
        return comp

    def _precompose_all(self) -> None:
        """Pre-composites all mouth shapes onto the base character canvas for fast rendering."""
        for shape in REQUIRED_MOUTH_SHAPES:
            self._precomposed[shape] = self.compose_frame(shape)

    def get_composite_for_shape(self, shape: MouthShape) -> Image.Image:
        """Returns precomposed canvas for the given mouth shape."""
        return self._precomposed[shape]

    def render_frames(
        self,
        cues: List[MouthCue],
        audio_duration: float,
        output_dir: Path,
        fps: int = 24,
        terminal_silence_tolerance: float = 0.5,
    ) -> Tuple[List[Path], int]:
        """Generates frame sequence image files in output_dir.
        
        Frame count is strictly ceil(audio_duration * fps).
        Every frame resolves to exactly one mouth state.
        
        Returns:
            Tuple of (list of frame paths, total_frame_count).
        """
        out_path = Path(output_dir)
        out_path.mkdir(parents=True, exist_ok=True)

        total_frames = math.ceil(audio_duration * fps)
        frame_paths: List[Path] = []

        for frame_idx in range(total_frames):
            shape = resolve_frame_shape(
                frame_idx=frame_idx,
                fps=fps,
                cues=cues,
                audio_duration=audio_duration,
                terminal_silence_tolerance=terminal_silence_tolerance,
            )
            frame_img = self.get_composite_for_shape(shape)
            frame_filename = out_path / f"frame_{frame_idx:05d}.png"
            frame_img.save(frame_filename, format="PNG")
            frame_paths.append(frame_filename)

        return frame_paths, total_frames
