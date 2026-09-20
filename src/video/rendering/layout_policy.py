"""Declarative layout and composition policy for Phase 7 Video Rendering.

Enforces:
- BACKGROUND -> FitMode.COVER
- CHARACTER/PROP/CARD/MARKER/OVERLAY -> FitMode.NONE unless explicitly overridden
- Standardized, deterministic positions, scales, and anchors across canonical roles.
"""
from pydantic import BaseModel, ConfigDict, Field

from video.rendering.models import (
    AnchorPoint,
    FitMode,
    LayerRole,
    LayerTransform,
    Position2D,
    Scale2D,
)


class RoleLayoutDefaults(BaseModel):
    """Preset spatial attributes for a layer role."""
    model_config = ConfigDict(frozen=True)

    default_z_index: int
    default_fit_mode: FitMode
    default_transform: LayerTransform


class SceneLayoutPolicy(BaseModel):
    """Declarative policy dictating default layer layout in video scene compositions."""
    model_config = ConfigDict(frozen=True)

    background: RoleLayoutDefaults = Field(
        default_factory=lambda: RoleLayoutDefaults(
            default_z_index=0,
            default_fit_mode=FitMode.COVER,
            default_transform=LayerTransform(
                position=Position2D(x=0.5, y=0.5),
                scale=Scale2D(x=1.0, y=1.0),
                opacity=1.0,
                anchor=AnchorPoint.CENTER,
            ),
        )
    )

    character_solo: RoleLayoutDefaults = Field(
        default_factory=lambda: RoleLayoutDefaults(
            default_z_index=10,
            default_fit_mode=FitMode.NONE,
            default_transform=LayerTransform(
                position=Position2D(x=0.50, y=0.65),
                scale=Scale2D(x=1.0, y=1.0),
                opacity=1.0,
                anchor=AnchorPoint.BOTTOM_CENTER,
            ),
        )
    )

    character_desk_left: RoleLayoutDefaults = Field(
        default_factory=lambda: RoleLayoutDefaults(
            default_z_index=10,
            default_fit_mode=FitMode.NONE,
            default_transform=LayerTransform(
                position=Position2D(x=0.32, y=0.65),
                scale=Scale2D(x=0.85, y=0.85),
                opacity=1.0,
                anchor=AnchorPoint.BOTTOM_CENTER,
            ),
        )
    )

    character_desk_right: RoleLayoutDefaults = Field(
        default_factory=lambda: RoleLayoutDefaults(
            default_z_index=10,
            default_fit_mode=FitMode.NONE,
            default_transform=LayerTransform(
                position=Position2D(x=0.68, y=0.65),
                scale=Scale2D(x=0.85, y=0.85),
                opacity=1.0,
                anchor=AnchorPoint.BOTTOM_CENTER,
            ),
        )
    )

    prop: RoleLayoutDefaults = Field(
        default_factory=lambda: RoleLayoutDefaults(
            default_z_index=20,
            default_fit_mode=FitMode.NONE,
            default_transform=LayerTransform(
                position=Position2D(x=0.50, y=0.75),
                scale=Scale2D(x=0.60, y=0.60),
                opacity=1.0,
                anchor=AnchorPoint.CENTER,
            ),
        )
    )

    card: RoleLayoutDefaults = Field(
        default_factory=lambda: RoleLayoutDefaults(
            default_z_index=30,
            default_fit_mode=FitMode.NONE,
            default_transform=LayerTransform(
                position=Position2D(x=0.50, y=0.88),
                scale=Scale2D(x=0.92, y=0.92),
                opacity=1.0,
                anchor=AnchorPoint.BOTTOM_CENTER,
            ),
        )
    )

    marker: RoleLayoutDefaults = Field(
        default_factory=lambda: RoleLayoutDefaults(
            default_z_index=40,
            default_fit_mode=FitMode.NONE,
            default_transform=LayerTransform(
                position=Position2D(x=0.85, y=0.12),
                scale=Scale2D(x=0.25, y=0.25),
                opacity=1.0,
                anchor=AnchorPoint.TOP_RIGHT,
            ),
        )
    )

    overlay: RoleLayoutDefaults = Field(
        default_factory=lambda: RoleLayoutDefaults(
            default_z_index=50,
            default_fit_mode=FitMode.NONE,
            default_transform=LayerTransform(
                position=Position2D(x=0.50, y=0.50),
                scale=Scale2D(x=1.0, y=1.0),
                opacity=1.0,
                anchor=AnchorPoint.CENTER,
            ),
        )
    )

    def get_role_defaults(
        self,
        role: LayerRole,
        character_slot: str | None = None,
    ) -> RoleLayoutDefaults:
        """Resolve layout defaults for a given layer role and optional character slot."""
        if role == LayerRole.BACKGROUND:
            return self.background
        elif role == LayerRole.CHARACTER:
            if character_slot == "left":
                return self.character_desk_left
            elif character_slot == "right":
                return self.character_desk_right
            return self.character_solo
        elif role == LayerRole.PROP:
            return self.prop
        elif role == LayerRole.CARD:
            return self.card
        elif role == LayerRole.MARKER:
            return self.marker
        elif role == LayerRole.OVERLAY:
            return self.overlay
        return self.overlay


DEFAULT_SCENE_LAYOUT_POLICY = SceneLayoutPolicy()
