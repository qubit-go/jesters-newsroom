"""Phase 6A Visual Consistency Contract for Jester's Newsroom.

Defines the studio art direction contract that all visual assets (environments,
characters, props, and editorial cards) must adhere to across the broadcast pipeline.
"""
from pydantic import BaseModel, ConfigDict, Field


class VisualConsistencyProfile(BaseModel):
    """Authoritative studio art direction contract originating from Phase 6A.

    This profile is consumed by Phase 6D to formulate generation requests and
    prompts so that individual assets inherit a unified, broadcast-grade visual language.
    """
    model_config = ConfigDict(frozen=True)

    profile_id: str = Field(
        default="NEWSROOM_BROADCAST_V1",
        description="Unique identifier of this studio art direction profile.",
    )
    art_style: str = Field(
        default="modern digital newsroom satire, crisp vector broadcast animation aesthetic",
        description="Core artistic genre and visual treatment.",
    )
    line_work: str = Field(
        default="sharp clean vector outlines, distinct silhouettes, professional television illustration",
        description="Outlines and edge definition standard.",
    )
    lighting_style: str = Field(
        default="bright professional studio television lighting, clean highlights, soft broadcast shadows",
        description="Lighting and illumination standard.",
    )
    color_grading: str = Field(
        default="rich saturated broadcast television palette, high contrast, clean separation",
        description="Color temperature, contrast, and grading policy.",
    )
    texture_policy: str = Field(
        default="clean vector gradients and flat fills, no photorealistic grain or photographic noise",
        description="Material surface and texture rules.",
    )
    proportions: str = Field(
        default="stylized graphic satire, slightly exaggerated expressions, formal news anchor proportions",
        description="Subject anatomical and structural proportions.",
    )
    default_forbidden_elements: list[str] = Field(
        default_factory=lambda: [
            "photorealistic humans",
            "rough sketches",
            "watermarks",
            "signatures",
            "text overlays unless explicitly requested",
            "faux-transparency checkerboards",
            "blurry cutout edges",
            "lens flare artifacts",
        ],
        description="Visual defects and unwanted artifacts explicitly excluded from all generation.",
    )


DEFAULT_NEWSROOM_PROFILE = VisualConsistencyProfile()
