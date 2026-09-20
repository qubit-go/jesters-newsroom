"""Generation Strategy for Phase 6D.

Autonomously derives generation parameters (aspect ratio, orientation, framing,
resolution, transparency, canonical references, animation readiness, and prompt)
from the semantic role of the requested asset and Phase 6A visual consistency profile.
"""
import hashlib
from typing import Any

from video.visuals.character import get_canonical_character
from video.visuals.consistency import DEFAULT_NEWSROOM_PROFILE, VisualConsistencyProfile
from video.visuals.generation.models import (
    CharacterAssetMetadata,
    VisualGenerationRequest,
)
from video.visuals.library import VisualAssetLibrary
from video.visuals.models import AssetRequest, AssetScope, VisualAssetType


class GenerationStrategy:
    """Autonomous strategy synthesizer for VisualGenerationRequest."""

    def __init__(
        self,
        consistency_profile: VisualConsistencyProfile = DEFAULT_NEWSROOM_PROFILE,
        version: str = "v1.0.0",
    ):
        self.consistency_profile = consistency_profile
        self.version = version

    def derive_request(
        self,
        asset_request: AssetRequest,
        asset_library: VisualAssetLibrary | None = None,
        story_context: Any = None,
        desired_valid_candidates: int = 2,
        max_attempts: int = 3,
        generation_attempt: int = 1,
    ) -> VisualGenerationRequest:
        """Derives a complete VisualGenerationRequest from an AssetRequest and consistency profile."""
        asset_type = asset_request.asset_type
        char_id = asset_request.character_id
        canonical_char = get_canonical_character(char_id) if char_id else None

        canonical_refs: list[str] = []
        anim_metadata: CharacterAssetMetadata | None = None

        forbidden = list(self.consistency_profile.default_forbidden_elements)

        # 1. Determine role-based canvas geometry, framing, and references
        if asset_type in (VisualAssetType.CHARACTER, VisualAssetType.CHARACTER_REFERENCE):
            aspect_ratio = "3:4"
            orientation = "portrait"
            framing = "full_body"
            transparency_required = True
            resolution_constraints = (768, 1024, 1792, 2400)
            anim_metadata = CharacterAssetMetadata(
                canonical_character_id=char_id,
                pose=asset_request.pose or "neutral",
                facing="front",
                face_visible=True,
                mouth_unobstructed=True,
                transparent_background=True,
                animation_compatible=True,
            )
            forbidden.extend(["background", "furniture", "speech bubbles", "dialogue text"])

        elif asset_type in (VisualAssetType.CHARACTER_VARIATION, VisualAssetType.EXPRESSION, VisualAssetType.POSE):
            aspect_ratio = "3:4"
            orientation = "portrait"
            framing = "waist_up"
            transparency_required = True
            resolution_constraints = (680, 850, 1792, 2400)

            # Locate canonical reference master asset ID
            if asset_request.parent_reference_id:
                canonical_refs.append(asset_request.parent_reference_id)
            elif char_id and canonical_char:
                canonical_refs.append(canonical_char.canonical_reference_id)

            anim_metadata = CharacterAssetMetadata(
                canonical_character_id=char_id,
                pose=asset_request.pose or "news_anchor_delivery",
                facing="front",
                face_visible=True,
                mouth_unobstructed=True,
                transparent_background=True,
                animation_compatible=True,
            )
            forbidden.extend(["scenic backdrop", "checkerboard pattern", "altered face features", "altered costume colors"])

        elif asset_type in (VisualAssetType.ENVIRONMENT, VisualAssetType.BACKGROUND):
            aspect_ratio = "16:9"
            orientation = "landscape"
            framing = "wide_shot"
            transparency_required = False
            resolution_constraints = (1080, 720, 3840, 2160)
            forbidden.extend(["people", "human faces", "news anchors", "characters in frame", "text overlays"])

        elif asset_type == VisualAssetType.PROP:
            aspect_ratio = "1:1"
            orientation = "square"
            framing = "object"
            transparency_required = True
            resolution_constraints = (512, 512, 1024, 1024)
            forbidden.extend(["background", "scenery", "human hands unless specified"])

        else:  # CARD, GRAPHIC, MARKER
            aspect_ratio = "16:9"
            orientation = "landscape"
            framing = "graphic_banner"
            transparency_required = False
            resolution_constraints = (800, 450, 1920, 1080)

        # 2. Formulate execution prompt
        prompt = self._construct_prompt(
            asset_request=asset_request,
            canonical_char=canonical_char,
            framing=framing,
            transparency_required=transparency_required,
            story_context=story_context,
        )
        prompt_hash = hashlib.sha256(prompt.encode("utf-8")).hexdigest()

        return VisualGenerationRequest(
            request_id=asset_request.request_id,
            asset_type=asset_type,
            purpose=f"{char_id or asset_type.value} - {asset_request.expression or asset_request.pose or 'standard'}",
            scope=asset_request.scope,
            story_id=asset_request.story_id,
            character_id=char_id,
            canonical_reference_asset_ids=canonical_refs,
            dependency_reference_ids=list(asset_request.dependencies),
            consistency_profile=self.consistency_profile,
            prompt=prompt,
            prompt_hash=prompt_hash,
            aspect_ratio=aspect_ratio,
            orientation=orientation,
            transparency_required=transparency_required,
            resolution_constraints=resolution_constraints,
            framing=framing,
            scene_context=str(story_context) if story_context else None,
            allowed_variations=list(asset_request.allowed_properties),
            forbidden_elements=forbidden,
            desired_valid_candidates=desired_valid_candidates,
            max_attempts=max_attempts,
            generation_attempt=generation_attempt,
            strategy_version=self.version,
            character_animation_metadata=anim_metadata,
        )

    def _construct_prompt(
        self,
        asset_request: AssetRequest,
        canonical_char: Any | None,
        framing: str,
        transparency_required: bool,
        story_context: Any | None,
    ) -> str:
        """Assembles prompt honoring 6A art direction, canonical identity, and asset role."""
        profile = self.consistency_profile

        parts: list[str] = [
            f"Art Style: {profile.art_style}.",
            f"Linework: {profile.line_work}.",
            f"Lighting: {profile.lighting_style}.",
            f"Color Grading: {profile.color_grading}.",
        ]

        if canonical_char:
            parts.append(f"Character: {canonical_char.name} ({canonical_char.character_id}).")
            if canonical_char.palette:
                pal_str = ", ".join(f"{k}: {v}" for k, v in canonical_char.palette.items())
                parts.append(f"Color Palette: {pal_str}.")
            if canonical_char.prohibited_changes:
                parts.append(f"Constraints: {'; '.join(canonical_char.prohibited_changes)}.")

            if asset_request.expression:
                parts.append(f"Expression: {asset_request.expression.upper()} emotion, clearly visible facial expression.")
            if asset_request.pose:
                parts.append(f"Pose: {asset_request.pose}.")

            parts.append(f"Framing: {framing.replace('_', ' ').title()} news anchor composition. Face and mouth region clearly visible and unobstructed.")

        elif asset_request.asset_type in (VisualAssetType.ENVIRONMENT, VisualAssetType.BACKGROUND):
            parts.append("Subject: Modern broadcast television newsroom set for satirical news show.")
            parts.append("Details: Sleek anchor desk, illuminated broadcast graphics studio backdrop, professional studio lighting.")
            parts.append("Framing: Empty studio wide shot without any anchors, humans, or people in frame.")

        elif asset_request.asset_type == VisualAssetType.PROP:
            parts.append(f"Subject: Newsroom television prop item ({asset_request.request_id}).")
            parts.append(f"Framing: Centered object composition.")

        else:
            parts.append(f"Subject: Broadcast editorial graphic ({asset_request.request_id}).")
            parts.append("Details: Clean television lower-third or topic card graphic.")

        if transparency_required:
            parts.append("Background: 100% transparent alpha background with clean crisp cutout edges. No scenic backdrop, no faux checkerboard pattern.")

        return " ".join(parts)
