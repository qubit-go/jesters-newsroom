"""Canonical Character Definitions and Identity Locks for Jester's Newsroom.

Characters are treated as durable identities rather than prompt text.
Canonical characters define invariant identity constraints (face structure,
body proportions, hairstyle, clothing identity, palette) and permitted variations
(expressions, poses, lighting, camera angles).
"""
from enum import Enum
from pydantic import BaseModel, Field


class IdentityLockState(str, Enum):
    """Lock state for character identity attributes."""
    LOCKED = "locked"
    VARIABLE = "variable"


class CharacterIdentityConstraints(BaseModel):
    """Immutable identity dimensions for a canonical character."""
    face_structure: IdentityLockState = IdentityLockState.LOCKED
    body_proportions: IdentityLockState = IdentityLockState.LOCKED
    hairstyle: IdentityLockState = IdentityLockState.LOCKED
    clothing_identity: IdentityLockState = IdentityLockState.LOCKED
    color_palette: IdentityLockState = IdentityLockState.LOCKED


class AllowedVariations(BaseModel):
    """Permitted scene-level variations for a canonical character."""
    expression: bool = True
    pose: bool = True
    camera_angle: bool = True
    lighting: bool = True
    environment: bool = True
    action: bool = True


class CanonicalCharacter(BaseModel):
    """Contract definition for a canonical character in Jester's Newsroom."""
    character_id: str = Field(..., description="Unique canonical character identifier (e.g. JESTER_001)")
    name: str = Field(..., description="Display name of the character")
    version: str = Field(default="v1", description="Semantic version of the character identity")
    canonical_reference_id: str = Field(..., description="Asset identifier of the master reference image")
    visual_style_id: str = Field(default="JESTER_NEWSROOM_STYLE_001", description="Visual aesthetic style ID")
    identity_constraints: CharacterIdentityConstraints = Field(default_factory=CharacterIdentityConstraints)
    allowed_variations: AllowedVariations = Field(default_factory=AllowedVariations)
    prohibited_changes: list[str] = Field(default_factory=list)
    palette: dict[str, str] = Field(default_factory=dict)


CANONICAL_JESTER = CanonicalCharacter(
    character_id="JESTER_001",
    name="Jester",
    version="v1",
    canonical_reference_id="JESTER_001_REF_MASTER",
    visual_style_id="JESTER_NEWSROOM_STYLE_001",
    identity_constraints=CharacterIdentityConstraints(
        face_structure=IdentityLockState.LOCKED,
        body_proportions=IdentityLockState.LOCKED,
        hairstyle=IdentityLockState.LOCKED,
        clothing_identity=IdentityLockState.LOCKED,
        color_palette=IdentityLockState.LOCKED,
    ),
    allowed_variations=AllowedVariations(
        expression=True,
        pose=True,
        camera_angle=True,
        lighting=True,
        environment=True,
        action=True,
    ),
    prohibited_changes=[
        "No realistic human proportions (maintain stylized satirical caricature)",
        "No removal of iconic two-pointed jester cap",
        "No suit-and-tie attire (reserved exclusively for Senior)",
        "No alteration of purple/yellow/black core palette",
    ],
    palette={
        "primary": "#6B2D5C",    # Jester Purple
        "accent": "#F4D03F",     # Motley Yellow
        "contrast": "#1A1A1A",   # Deep Charcoal Black
        "highlight": "#E74C3C",  # Satirical Crimson
    },
)

CANONICAL_SENIOR = CanonicalCharacter(
    character_id="SENIOR_001",
    name="Senior Correspondent",
    version="v1",
    canonical_reference_id="SENIOR_001_REF_MASTER",
    visual_style_id="JESTER_NEWSROOM_STYLE_001",
    identity_constraints=CharacterIdentityConstraints(
        face_structure=IdentityLockState.LOCKED,
        body_proportions=IdentityLockState.LOCKED,
        hairstyle=IdentityLockState.LOCKED,
        clothing_identity=IdentityLockState.LOCKED,
        color_palette=IdentityLockState.LOCKED,
    ),
    allowed_variations=AllowedVariations(
        expression=True,
        pose=True,
        camera_angle=True,
        lighting=True,
        environment=True,
        action=True,
    ),
    prohibited_changes=[
        "No cartoonish wild hair (maintain neat silver/gray executive trim)",
        "No casual wear or clown garments (strictly formal broadcast attire)",
        "No removal of black rectangular frame glasses",
        "No alteration of navy/silver/white executive palette",
    ],
    palette={
        "primary": "#1B263B",    # Broadcast Navy
        "accent": "#A0AAB2",     # Executive Silver
        "contrast": "#111111",   # Frame Black
        "highlight": "#FFFFFF",  # Crisp White
    },
)

CANONICAL_CHARACTERS: dict[str, CanonicalCharacter] = {
    CANONICAL_JESTER.character_id: CANONICAL_JESTER,
    CANONICAL_SENIOR.character_id: CANONICAL_SENIOR,
}


def get_canonical_character(character_id: str) -> CanonicalCharacter | None:
    """Lookup a canonical character by identifier."""
    return CANONICAL_CHARACTERS.get(character_id)
