"""Deterministic Contract Validator for Visual Assets and Character Consistency.

Note: This validator performs deterministic contract, metadata, and identity graph
assertions. It verifies that candidate assets strictly adhere to canonical constraints,
locked dimensions, parent reference linkages, and style IDs without simulating
or pretending to execute visual AI image classification.
"""
from typing import Any
from video.visuals.character import CanonicalCharacter, IdentityLockState
from video.visuals.models import ConsistencyValidationResult


def validate_character_consistency(
    character: CanonicalCharacter,
    candidate_meta: dict[str, Any],
) -> ConsistencyValidationResult:
    """Validate that candidate asset metadata satisfies the canonical character's contracts.

    Args:
        character: CanonicalCharacter definition with locked identity constraints.
        candidate_meta: Metadata dictionary describing candidate generation parameters,
                        lineage, style tags, and attempted modifications.

    Returns:
        ConsistencyValidationResult with detailed pass/fail checks for each dimension.
    """
    details: list[str] = []
    character_identity_ok = True
    face_similarity_ok = True
    body_proportions_ok = True
    clothing_ok = True
    hairstyle_ok = True
    visual_style_ok = True

    # 1. Verify Character ID
    cand_char_id = candidate_meta.get("character_id")
    if cand_char_id != character.character_id:
        character_identity_ok = False
        details.append(
            f"Character ID mismatch: expected '{character.character_id}', got '{cand_char_id}'."
        )

    # 2. Verify Canonical Parent Reference Linkage
    cand_parent_ref = candidate_meta.get("parent_reference_id")
    if cand_parent_ref != character.canonical_reference_id:
        character_identity_ok = False
        details.append(
            f"Parent reference mismatch: expected canonical reference '{character.canonical_reference_id}', got '{cand_parent_ref}'."
        )

    # 3. Verify Visual Style
    cand_style = candidate_meta.get("visual_style_id", candidate_meta.get("style_id"))
    if cand_style and cand_style != character.visual_style_id:
        visual_style_ok = False
        details.append(
            f"Visual style mismatch: expected '{character.visual_style_id}', got '{cand_style}'."
        )

    # 4. Check Alterations against Locked Identity Constraints
    altered = set(candidate_meta.get("altered_properties", []))

    if "face_structure" in altered and character.identity_constraints.face_structure == IdentityLockState.LOCKED:
        face_similarity_ok = False
        details.append("Violation: Attempted alteration of locked attribute 'face_structure'.")

    if "body_proportions" in altered and character.identity_constraints.body_proportions == IdentityLockState.LOCKED:
        body_proportions_ok = False
        details.append("Violation: Attempted alteration of locked attribute 'body_proportions'.")

    if "hairstyle" in altered and character.identity_constraints.hairstyle == IdentityLockState.LOCKED:
        hairstyle_ok = False
        details.append("Violation: Attempted alteration of locked attribute 'hairstyle'.")

    if "clothing_identity" in altered and character.identity_constraints.clothing_identity == IdentityLockState.LOCKED:
        clothing_ok = False
        details.append("Violation: Attempted alteration of locked attribute 'clothing_identity'.")

    # 5. Check Palette Compliance
    if "color_palette" in altered and character.identity_constraints.color_palette == IdentityLockState.LOCKED:
        clothing_ok = False
        visual_style_ok = False
        details.append("Violation: Attempted alteration of locked attribute 'color_palette'.")

    cand_palette = candidate_meta.get("palette")
    if isinstance(cand_palette, dict) and character.palette:
        for k, expected_color in character.palette.items():
            if k in cand_palette and cand_palette[k].upper() != expected_color.upper():
                visual_style_ok = False
                details.append(
                    f"Palette mismatch on '{k}': expected '{expected_color}', got '{cand_palette[k]}'."
                )

    passed = (
        character_identity_ok
        and face_similarity_ok
        and body_proportions_ok
        and clothing_ok
        and hairstyle_ok
        and visual_style_ok
    )

    if passed and not details:
        details.append(f"Candidate verified against canonical character '{character.character_id}'.")

    return ConsistencyValidationResult(
        character_identity=character_identity_ok,
        face_similarity=face_similarity_ok,
        body_proportions=body_proportions_ok,
        clothing=clothing_ok,
        hairstyle=hairstyle_ok,
        visual_style=visual_style_ok,
        passed=passed,
        details=details,
    )
