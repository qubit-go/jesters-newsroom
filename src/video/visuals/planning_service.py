"""Integration Planning Service bridging VisualRequirementPlanner with VisualAssetLibrary.

Architectural Guarantees:
- Plan -> Resolve -> Report: plan_and_resolve() strictly queries the library and reports.
  It NEVER creates AssetRequests or generates assets by default.
- Explicit Safety Barrier: Request creation requires an explicit invocation of
  create_missing_requests(resolution).
- Clean Layering: Decouples narrative planning from production library lifecycle management.
"""
from typing import Any

from video.visuals.library import VisualAssetLibrary
from video.visuals.models import (
    ApprovalStatus,
    AssetReference,
    AssetScope,
    ProductionAssetContext,
    ResolutionStatus,
    VisualAsset,
    VisualAssetType,
)
from video.visuals.planner import VisualRequirementPlanner, to_asset_requirement
from video.visuals.planner_models import (
    StoryVisualPlan,
    VisualPlanResolution,
    VisualRequirement,
)


class VisualPlanningService:
    """Service coordinating narrative visual planning with asset library resolution."""

    def __init__(
        self,
        planner: VisualRequirementPlanner,
        asset_library: VisualAssetLibrary,
    ):
        self.planner = planner
        self.asset_library = asset_library

    def plan_and_resolve(
        self,
        story: Any,
        script: Any = None,
        template_name: str | None = None,
    ) -> VisualPlanResolution:
        """Plan visual requirements and query the library for existing approved assets.

        STRICT SAFETY GUARANTEE:
        This method executes PLAN -> RESOLVE -> REPORT.
        It does NOT create AssetRequests and does NOT generate assets.
        """
        plan: StoryVisualPlan = self.planner.plan_story(
            story=story,
            script=script,
            template_name=template_name,
        )

        resolved_assets: list[AssetReference] = []
        partial_requirements: list[VisualRequirement] = []
        unresolved_requirements: list[VisualRequirement] = []
        authorized_assets: dict[str, VisualAsset] = {}
        canonical_characters: dict[str, str] = {}
        animation_bases: dict[str, str] = {}

        for req in plan.requirements:
            asset_req = to_asset_requirement(req)
            res = self.asset_library.resolve(asset_req)

            if res.status == ResolutionStatus.FOUND and res.matched_asset is not None:
                asset = res.matched_asset
                resolved_assets.append(
                    AssetReference(
                        asset_id=asset.asset_id,
                        version=asset.version,
                        asset_type=asset.asset_type,
                    )
                )
                authorized_assets[asset.asset_id] = asset
                if asset.asset_type == VisualAssetType.CHARACTER_REFERENCE and asset.character_id:
                    canonical_characters[asset.character_id] = asset.asset_id
                elif asset.asset_type == VisualAssetType.ANIMATION_BASE and asset.character_id:
                    animation_bases[asset.character_id] = asset.asset_id
            elif res.status == ResolutionStatus.PARTIAL:
                partial_requirements.append(req)
            else:
                unresolved_requirements.append(req)

        prod_context = ProductionAssetContext(
            production_id=f"prod_{plan.story_id}",
            story_id=plan.story_id,
            authorized_assets=authorized_assets,
            canonical_characters=canonical_characters,
            animation_bases=animation_bases,
        )

        return VisualPlanResolution(
            story_id=plan.story_id,
            plan=plan,
            resolved_assets=resolved_assets,
            partial_requirements=partial_requirements,
            unresolved_requirements=unresolved_requirements,
            generated_request_ids=[],
            production_context=prod_context,
        )

    def build_production_context(
        self,
        production_id: str,
        story_id: str,
        asset_ids: list[str],
    ) -> ProductionAssetContext:
        """Explicitly build a ProductionAssetContext from approved library assets.

        Guarantees zero filesystem discovery: only assets already registered
        and approved in the library are authorized.
        """
        authorized_assets: dict[str, VisualAsset] = {}
        canonical_characters: dict[str, str] = {}
        animation_bases: dict[str, str] = {}

        for aid in asset_ids:
            asset = self.asset_library.get_asset(aid)
            if asset is None or asset.status != ApprovalStatus.APPROVED:
                raise KeyError(f"Asset '{aid}' is not approved in production library.")
            authorized_assets[aid] = asset
            if asset.asset_type == VisualAssetType.CHARACTER_REFERENCE and asset.character_id:
                canonical_characters[asset.character_id] = aid
            elif asset.asset_type == VisualAssetType.ANIMATION_BASE and asset.character_id:
                animation_bases[asset.character_id] = aid

        return ProductionAssetContext(
            production_id=production_id,
            story_id=story_id,
            authorized_assets=authorized_assets,
            canonical_characters=canonical_characters,
            animation_bases=animation_bases,
        )

    def create_missing_requests(
        self,
        resolution: VisualPlanResolution,
    ) -> list[str]:
        """Explicitly generate AssetRequest records for unresolved or partial requirements.

        EXPLICIT ORCHESTRATION DECISION:
        This operation must be called deliberately by an orchestrator when it decides
        to populate the Phase 6B request queue for downstream candidate generation.
        """
        created_request_ids: list[str] = []

        targets = list(resolution.unresolved_requirements)
        for req in targets:
            asset_req = to_asset_requirement(req)
            target_story = req.planning_story_id if req.scope == AssetScope.STORY_SPECIFIC else None
            asset_request = self.asset_library.create_request(asset_req, story_id=target_story)
            created_request_ids.append(asset_request.request_id)

        return created_request_ids
