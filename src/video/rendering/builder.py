"""Input normalization and RenderPlan assembly for Phase 7.

RenderPlanBuilder bridges:
- Phase 4: JesterVideoScript (scene ordering, editorial beats)
- Phase 5: AudioManifest (measured scene speech WAVs and exact durations)
- Phase 6C: StoryVisualPlan (scene visual requirements)
- Phase 6B: VisualAssetLibrary (approved visual assets and filesystem paths)

INVARIANTS:
- Pure assembly and normalization: RenderPlanBuilder NEVER invents visual requirements,
  fabricates missing assets, synthesizes audio, alters durations, or invents ad-hoc layouts.
- Scene duration strictly equals measured speech audio duration in integer milliseconds.
- Missing audio or unresolved asset requirements raise immediate ValueError.
"""
from pathlib import Path
from typing import Any

from newsroom.models import JesterVideoScript
from video.audio.models import AudioAsset, AudioManifest
from video.visuals.library import VisualAssetLibrary
from video.visuals.models import ResolutionStatus, VisualAssetType, VisualMotion
from video.visuals.planner import to_asset_requirement
from video.visuals.planner_models import SceneVisualPlan, StoryVisualPlan, VisualRequirement
from video.rendering.layout_policy import DEFAULT_SCENE_LAYOUT_POLICY, SceneLayoutPolicy
from video.rendering.models import (
    FitMode,
    LayerRole,
    LayerTiming,
    LayerTransform,
    RenderAssetReference,
    RenderAudioClip,
    RenderAudioTrack,
    RenderLayer,
    RenderOutputSpec,
    RenderPlan,
    RenderScene,
    RenderTimeline,
    RenderTransition,
    TransitionType,
)


def map_asset_type_to_role(asset_type: VisualAssetType) -> LayerRole:
    """Deterministically map VisualAssetType to a semantic LayerRole."""
    if asset_type in (VisualAssetType.ENVIRONMENT, VisualAssetType.BACKGROUND):
        return LayerRole.BACKGROUND
    elif asset_type in (
        VisualAssetType.CHARACTER,
        VisualAssetType.CHARACTER_REFERENCE,
        VisualAssetType.CHARACTER_VARIATION,
        VisualAssetType.EXPRESSION,
        VisualAssetType.POSE,
    ):
        return LayerRole.CHARACTER
    elif asset_type == VisualAssetType.PROP:
        return LayerRole.PROP
    elif asset_type == VisualAssetType.CARD:
        return LayerRole.CARD
    elif asset_type == VisualAssetType.MARKER:
        return LayerRole.MARKER
    elif asset_type == VisualAssetType.GRAPHIC:
        return LayerRole.OVERLAY
    return LayerRole.OVERLAY


class RenderPlanBuilder:
    """Normalizes upstream planning artifacts into an immutable, executable RenderPlan."""

    def __init__(
        self,
        layout_policy: SceneLayoutPolicy | None = None,
        output_spec: RenderOutputSpec | None = None,
    ):
        self.layout_policy = layout_policy or DEFAULT_SCENE_LAYOUT_POLICY
        self.output_spec = output_spec or RenderOutputSpec()

    def build(
        self,
        script: JesterVideoScript,
        audio_manifest: AudioManifest,
        story_visual_plan: StoryVisualPlan,
        visual_library: VisualAssetLibrary,
        global_audio: list[RenderAudioTrack] | None = None,
    ) -> RenderPlan:
        """Assemble a complete RenderPlan from upstream artifacts.

        Raises:
            ValueError: If speech audio is missing for any scene or if any visual requirement
                        cannot be resolved to an approved asset in the library.
        """
        # 1. Index audio assets by scene_id
        audio_by_scene: dict[str, AudioAsset] = {
            asset.scene_id: asset for asset in audio_manifest.assets
        }

        # 2. Index visual requirements by scene_id
        visual_by_scene: dict[str, SceneVisualPlan] = {
            scene_plan.scene_id: scene_plan for scene_plan in story_visual_plan.scenes
        }

        render_scenes: list[RenderScene] = []

        for idx, video_scene in enumerate(script.scenes):
            scene_id = video_scene.scene_id

            # Audio verification & duration extraction
            audio_asset = audio_by_scene.get(scene_id)
            if not audio_asset:
                raise ValueError(
                    f"Missing speech audio for scene '{scene_id}'. "
                    f"Every scene in the script must have a measured audio asset in AudioManifest."
                )

            # Strict integer milliseconds conversion: exact speech duration
            duration_ms = int(round(audio_asset.duration * 1000))
            if duration_ms <= 0:
                raise ValueError(f"Invalid duration ({duration_ms}ms) for scene '{scene_id}'. Must be > 0.")

            speech_clip = RenderAudioClip(
                clip_id=f"{scene_id}_speech",
                audio_path=audio_asset.audio_path,
                start_offset_ms=0,
                duration_ms=duration_ms,
                volume=1.0,
            )

            # Resolve visual layers for scene
            scene_visual_plan = visual_by_scene.get(scene_id)
            requirements = scene_visual_plan.requirements if scene_visual_plan else []

            layers: list[RenderLayer] = []
            for req_idx, req in enumerate(requirements):
                # Resolve requirement against VisualAssetLibrary
                asset_req = to_asset_requirement(req)
                res = visual_library.resolve(asset_req)

                if res.status != ResolutionStatus.FOUND or res.matched_asset is None:
                    raise ValueError(
                        f"Unresolved visual asset for requirement '{req.requirement_id}' "
                        f"in scene '{scene_id}'. Library resolution status: {res.status.value}."
                    )

                matched_asset = res.matched_asset
                role = map_asset_type_to_role(req.asset_type)

                # Determine character slot if two characters exist in scene
                char_slot: str | None = None
                if role == LayerRole.CHARACTER:
                    char_reqs = [r for r in requirements if map_asset_type_to_role(r.asset_type) == LayerRole.CHARACTER]
                    if len(char_reqs) > 1:
                        # Determine left vs right by character ID or index
                        char_idx = char_reqs.index(req)
                        char_slot = "left" if char_idx == 0 else "right"

                defaults = self.layout_policy.get_role_defaults(role, character_slot=char_slot)

                asset_ref = RenderAssetReference(
                    asset_id=matched_asset.asset_id,
                    version=matched_asset.version,
                    asset_type=matched_asset.asset_type,
                    file_path=matched_asset.asset_path,
                    character_id=matched_asset.character_id,
                )

                layer_id = f"{scene_id}_LAYER_{defaults.default_z_index:02d}_{req.requirement_id}"
                layer = RenderLayer(
                    layer_id=layer_id,
                    z_index=defaults.default_z_index,
                    role=role,
                    fit_mode=defaults.default_fit_mode,
                    asset=asset_ref,
                    transform=defaults.default_transform,
                    timing=LayerTiming(start_offset_ms=0, end_offset_ms=None),
                    motion=VisualMotion.STATIC,
                    upstream_requirement_id=req.requirement_id,
                )
                layers.append(layer)

            # Inter-scene transition (CUT for POC)
            transition = RenderTransition(transition_type=TransitionType.CUT, duration_ms=0)

            render_scene = RenderScene(
                scene_id=scene_id,
                sequence_index=idx,
                duration_ms=duration_ms,
                layers=layers,
                speech_audio=speech_clip,
                sound_effects=[],
                transition_out=transition,
            )
            render_scenes.append(render_scene)

        # Assemble timeline
        timeline = RenderTimeline.from_scenes(render_scenes)

        # Compute deterministic plan ID
        tracks = global_audio or []
        plan_id = RenderPlan.compute_plan_id(
            story_id=story_visual_plan.story_id,
            output=self.output_spec,
            timeline=timeline,
            global_audio=tracks,
        )

        return RenderPlan(
            plan_id=plan_id,
            story_id=story_visual_plan.story_id,
            output=self.output_spec,
            timeline=timeline,
            global_audio=tracks,
        )
