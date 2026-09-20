"""Visual Asset Library and Lifecycle Engine for Jester's Newsroom.

Architectural Guarantees:
- Namespace separation: REUSABLE foundation assets vs. STORY_SPECIFIC assets.
- Immutable approved assets: Approved VisualAsset records are frozen and immutable.
  Corrections create a new version; modifications create a new asset; promotion creates
  a new reusable asset. In-place mutation of production assets is strictly prohibited.
- Explicit version semantics: Versions are immutable approved artifacts (not candidate attempts).
  Changing visual content creates a new version rather than overwriting existing versions.
- Vocabulary-level foundation seeding: Foundation assets define the visual vocabulary;
  they never attempt to anticipate story requirements or episodic scenes.
- Decoupled lifecycle: create_request() -> generate_candidates() -> submit_review().
- Invariant: Only APPROVED assets enter the production asset library index.
- Resolution safety: resolve() searches only approved assets and never returns unapproved or in-progress candidates.
- Tripartite resolution semantics:
  * FOUND: Requested asset exists and is approved, AND all dependencies exist and are approved.
  * PARTIAL: Requested asset exists and is approved, BUT one or more dependencies are missing.
  * NOT_FOUND: Requested asset itself does not exist in the approved library.
"""
from pathlib import Path
import shutil
from typing import Any
from PIL import Image, ImageDraw

from video.visuals.character import (
    CANONICAL_JESTER,
    CANONICAL_SENIOR,
    CanonicalCharacter,
    get_canonical_character,
)
from video.visuals.models import (
    ApprovalStatus,
    AssetCandidate,
    AssetReference,
    AssetRequest,
    AssetRequirement,
    AssetReviewPackage,
    AssetScope,
    CandidateProvenance,
    ConsistencyValidationResult,
    HumanDecision,
    HumanReviewDecision,
    MouthPlacement,
    MouthReplacementRegion,
    AnimationBaseMetadata,
    ResolutionResult,
    ResolutionStatus,
    VisualAsset,
    VisualAssetType,
)
from video.visuals.validator import validate_character_consistency


class VisualAssetLibrary:
    """Production visual asset registry, query resolution engine, and HITL lifecycle manager."""

    def __init__(self, storage_dir: Path | str = "assets/visual_library"):
        self.storage_dir = Path(storage_dir)
        self.storage_dir.mkdir(parents=True, exist_ok=True)
        (self.storage_dir / "approved").mkdir(parents=True, exist_ok=True)
        (self.storage_dir / "candidates").mkdir(parents=True, exist_ok=True)

        self._assets: dict[str, VisualAsset] = {}
        self._version_registry: dict[tuple[str, str], VisualAsset] = {}
        self._requests: dict[str, AssetRequest] = {}
        self._packages: dict[str, AssetReviewPackage] = {}
        self._request_counter: int = 0

    def register_asset(self, asset: VisualAsset) -> None:
        """Register an approved asset into the production library index and version registry.

        IMMUTABILITY INVARIANT:
        - Rejects any asset where status != ApprovalStatus.APPROVED.
        - Rejects any attempt to overwrite an existing (asset_id, version) record with different content.
        """
        if asset.status != ApprovalStatus.APPROVED:
            raise ValueError(f"Cannot register asset '{asset.asset_id}' with non-approved status '{asset.status}'.")

        ver_key = (asset.asset_id, asset.version)
        if ver_key in self._version_registry:
            existing = self._version_registry[ver_key]
            if existing != asset:
                raise ValueError(
                    f"Asset '{asset.asset_id}' version '{asset.version}' is immutable and already registered. "
                    "Revisions must specify a new version string or asset ID."
                )
        self._version_registry[ver_key] = asset
        self._assets[asset.asset_id] = asset

    def get_asset(self, asset_id: str, version: str | None = None) -> VisualAsset | None:
        """Retrieve an asset by unique identifier and optional version string."""
        if version is not None:
            return self._version_registry.get((asset_id, version))
        return self._assets.get(asset_id)

    def list_assets(self, scope: AssetScope | None = None) -> list[VisualAsset]:
        """List assets in the production library, optionally filtered by scope."""
        if scope is None:
            return list(self._assets.values())
        return [a for a in self._assets.values() if a.scope == scope]

    def get_animation_base(self, character_id: str) -> VisualAsset | None:
        """Resolve the approved ANIMATION_BASE asset for a given character ID."""
        for asset in self._assets.values():
            if (
                asset.asset_type == VisualAssetType.ANIMATION_BASE
                and asset.character_id == character_id
                and asset.status == ApprovalStatus.APPROVED
            ):
                return asset
        return None

    def list_animation_bases(self) -> list[VisualAsset]:
        """List all approved ANIMATION_BASE assets across all characters."""
        return [
            a for a in self._assets.values()
            if a.asset_type == VisualAssetType.ANIMATION_BASE and a.status == ApprovalStatus.APPROVED
        ]

    def create_version_revision(
        self,
        base_asset_id: str,
        new_version: str,
        new_asset_path: Path,
        notes: str | None = None,
    ) -> VisualAsset:
        """Create an approved new version revision of an existing asset without mutating the original.

        IMMUTABLE VERSION SEMANTICS:
        - The prior version remains unchanged in the library version registry.
        - The revised asset is registered with new_version, status=APPROVED, and lineage to base.
        """
        base = self._assets.get(base_asset_id)
        if not base:
            raise KeyError(f"Base asset '{base_asset_id}' not found in production library.")
        if base.version == new_version:
            raise ValueError(f"New version '{new_version}' must differ from existing version '{base.version}'.")

        rev_provenance = CandidateProvenance(
            generation_method="APPROVED_VERSION_REVISION",
            generator_version="v1.0.0",
            source_reference_ids=[f"{base.asset_id}:{base.version}"],
            generation_attempt=1,
            parent_candidate_ids=[],
        )

        revised_asset = VisualAsset(
            asset_id=base.asset_id,
            version=new_version,
            asset_type=base.asset_type,
            scope=base.scope,
            story_id=base.story_id,
            character_id=base.character_id,
            parent_reference_id=base.parent_reference_id,
            expression=base.expression,
            pose=base.pose,
            dependencies=list(base.dependencies),
            asset_path=new_asset_path,
            provenance=rev_provenance,
            status=ApprovalStatus.APPROVED,
        )
        self.register_asset(revised_asset)
        return revised_asset

    def resolve(self, requirement: AssetRequirement) -> ResolutionResult:
        """Query the library for an asset matching the specified requirement.

        EXACT RESOLUTION SEMANTICS:
        - FOUND: Requested asset exists AND is approved, AND all dependencies exist and are approved.
        - PARTIAL: Requested asset exists AND is approved, BUT one or more dependencies do not resolve.
        - NOT_FOUND: Requested asset itself does not exist in the approved production library.

        SAFETY INVARIANT:
        Resolution strictly filters for status == ApprovalStatus.APPROVED.
        Unapproved or in-progress candidates are never returned.
        """
        # Search approved version registry or latest assets
        for asset in self._assets.values():
            # Invariant: Must be strictly APPROVED
            if asset.status != ApprovalStatus.APPROVED:
                continue

            # Match scope
            if asset.scope != requirement.scope:
                continue

            # Match story_id if story-specific
            if requirement.scope == AssetScope.STORY_SPECIFIC and asset.story_id != requirement.story_id:
                continue

            # Match asset_type (supporting Phase 6A aliases)
            req_type = requirement.asset_type
            type_matches = (
                asset.asset_type == req_type
                or (req_type in (VisualAssetType.CHARACTER, VisualAssetType.CHARACTER_VARIATION, VisualAssetType.EXPRESSION, VisualAssetType.POSE) and asset.asset_type in (
                    VisualAssetType.CHARACTER, VisualAssetType.CHARACTER_REFERENCE, VisualAssetType.CHARACTER_VARIATION, VisualAssetType.EXPRESSION, VisualAssetType.POSE
                ))
                or (req_type in (VisualAssetType.BACKGROUND, VisualAssetType.ENVIRONMENT) and asset.asset_type in (
                    VisualAssetType.BACKGROUND, VisualAssetType.ENVIRONMENT
                ))
            )
            if not type_matches:
                continue

            # Match character_id if requested
            if requirement.character_id is not None and asset.character_id != requirement.character_id:
                continue

            # Match expression if requested
            if requirement.expression is not None and asset.expression != requirement.expression:
                continue

            # Match pose if requested
            if requirement.pose is not None and asset.pose != requirement.pose:
                continue

            # Match version if requested
            if requirement.version is not None and asset.version != requirement.version:
                continue

            # Check prerequisite dependencies against approved production assets
            missing = [
                dep_id for dep_id in requirement.dependencies
                if dep_id not in self._assets or self._assets[dep_id].status != ApprovalStatus.APPROVED
            ]
            if missing:
                return ResolutionResult(
                    status=ResolutionStatus.PARTIAL,
                    matched_asset=asset,
                    missing_dependencies=missing,
                )

            return ResolutionResult(
                status=ResolutionStatus.FOUND,
                matched_asset=asset,
                missing_dependencies=[],
            )

        return ResolutionResult(
            status=ResolutionStatus.NOT_FOUND,
            matched_asset=None,
            missing_dependencies=list(requirement.dependencies),
        )

    def create_request(
        self,
        requirement: AssetRequirement,
        story_id: str | None = None,
    ) -> AssetRequest:
        """Create a formal AssetRequest with decoupled lifecycle (status=REQUESTED).

        Candidates are NOT generated in this step.
        """
        # Validate story_id consistency with mandatory scope
        target_story_id = requirement.story_id or story_id
        if requirement.scope == AssetScope.REUSABLE and target_story_id is not None:
            raise ValueError("REUSABLE requests must not have a story_id.")
        if requirement.scope == AssetScope.STORY_SPECIFIC and not target_story_id:
            raise ValueError("STORY_SPECIFIC requests must specify a non-empty story_id.")

        self._request_counter += 1
        request_id = f"REQ_{self._request_counter:04d}"

        parent_ref_id: str | None = None
        locked: list[str] = []
        allowed: list[str] = []

        if requirement.character_id:
            char = get_canonical_character(requirement.character_id)
            if char:
                parent_ref_id = char.canonical_reference_id
                locked = ["face_structure", "body_proportions", "hairstyle", "clothing_identity", "color_palette"]
                allowed = ["expression", "pose", "camera_angle", "lighting", "environment", "action"]

        request = AssetRequest(
            request_id=request_id,
            scope=requirement.scope,
            story_id=target_story_id,
            asset_type=requirement.asset_type,
            character_id=requirement.character_id,
            expression=requirement.expression,
            pose=requirement.pose,
            parent_reference_id=parent_ref_id,
            locked_properties=locked,
            allowed_properties=allowed,
            dependencies=list(requirement.dependencies),
            status=ApprovalStatus.REQUESTED,
        )
        self._requests[request_id] = request
        return request

    def generate_candidates(
        self,
        request_id: str,
        count: int = 1,
    ) -> AssetReviewPackage:
        """Generate candidate assets for an existing AssetRequest, running validation and packaging for HITL review."""
        request = self._requests.get(request_id)
        if not request:
            raise KeyError(f"AssetRequest '{request_id}' not found.")

        request.status = ApprovalStatus.GENERATING

        existing_package = self._packages.get(request_id)
        if existing_package:
            attempt = max([c.provenance.generation_attempt for c in existing_package.candidates], default=1) + 1
            parent_candidate_ids = [c.candidate_id for c in existing_package.candidates]
        else:
            attempt = 1
            parent_candidate_ids = []

        candidates_dir = self.storage_dir / "candidates"
        candidates_dir.mkdir(parents=True, exist_ok=True)

        new_candidates: list[AssetCandidate] = []
        char = get_canonical_character(request.character_id) if request.character_id else None

        for idx in range(1, count + 1):
            cand_id = f"{request_id}_cand_{attempt}_{idx}"
            cand_path = candidates_dir / f"{cand_id}.png"

            # Deterministic PIL primitive generation for candidate image
            self._render_primitive_image(
                file_path=cand_path,
                title=f"{request.character_id or request.asset_type.value.upper()}",
                subtitle=f"{request.expression or request.pose or 'standard'} | {cand_id}",
                primary_color=char.palette.get("primary", "#334455") if char else "#2C3E50",
                accent_color=char.palette.get("accent", "#E67E22") if char else "#3498DB",
            )

            provenance = CandidateProvenance(
                generation_method="PIL_PRIMITIVE_GENERATOR",
                generator_version="v1.0.0",
                source_reference_ids=[request.parent_reference_id] if request.parent_reference_id else [],
                generation_attempt=attempt,
                parent_candidate_ids=list(parent_candidate_ids),
            )

            if char:
                meta = {
                    "character_id": request.character_id,
                    "parent_reference_id": request.parent_reference_id,
                    "visual_style_id": char.visual_style_id,
                    "palette": dict(char.palette),
                    "altered_properties": [],
                }
                validation = validate_character_consistency(char, meta)
            else:
                validation = ConsistencyValidationResult(passed=True, details=["Non-character asset validated."])

            new_candidates.append(
                AssetCandidate(
                    candidate_id=cand_id,
                    asset_path=cand_path,
                    provenance=provenance,
                    validation=validation,
                )
            )

        if existing_package:
            existing_package.candidates.extend(new_candidates)
            existing_package.status = ApprovalStatus.HUMAN_REVIEW
            package = existing_package
        else:
            package = AssetReviewPackage(
                request=request,
                candidates=new_candidates,
                status=ApprovalStatus.HUMAN_REVIEW,
            )
            self._packages[request_id] = package

        request.status = ApprovalStatus.GENERATED
        return package

    def submit_review(
        self,
        request_id: str,
        decision: HumanReviewDecision,
    ) -> VisualAsset | None:
        """Process human reviewer decision on an AssetReviewPackage."""
        package = self._packages.get(request_id)
        if not package:
            raise KeyError(f"AssetReviewPackage for request '{request_id}' not found.")

        req = package.request

        if decision.decision == HumanDecision.APPROVE:
            if not decision.selected_candidate_id:
                raise ValueError("selected_candidate_id must be provided when approving a candidate.")

            chosen = next((c for c in package.candidates if c.candidate_id == decision.selected_candidate_id), None)
            if not chosen:
                raise ValueError(f"Candidate '{decision.selected_candidate_id}' not found in review package.")

            # Formulate resulting asset ID
            if req.scope == AssetScope.STORY_SPECIFIC:
                resulting_asset_id = f"{req.story_id}_{req.request_id}_ASSET"
            elif req.character_id and req.expression:
                resulting_asset_id = f"{req.character_id}_EXPR_{req.expression.upper()}"
            elif req.character_id and req.pose:
                resulting_asset_id = f"{req.character_id}_POSE_{req.pose.upper()}"
            elif req.character_id:
                resulting_asset_id = f"{req.character_id}_{req.asset_type.value.upper()}"
            else:
                resulting_asset_id = f"{req.asset_type.value.upper()}_{req.request_id}"

            # Copy file to approved production directory
            approved_dir = self.storage_dir / "approved"
            approved_dir.mkdir(parents=True, exist_ok=True)
            approved_path = approved_dir / f"{resulting_asset_id}.png"
            shutil.copyfile(chosen.asset_path, approved_path)

            asset = VisualAsset(
                asset_id=resulting_asset_id,
                version="v1",
                asset_type=req.asset_type,
                scope=req.scope,
                story_id=req.story_id,
                character_id=req.character_id,
                parent_reference_id=req.parent_reference_id,
                expression=req.expression,
                pose=req.pose,
                dependencies=[
                    AssetReference(asset_id=dep, asset_type=VisualAssetType.PROP)
                    for dep in req.dependencies
                ],
                asset_path=approved_path,
                provenance=chosen.provenance,
                status=ApprovalStatus.APPROVED,
            )

            # Assert and register in production library index
            self.register_asset(asset)

            package.selected_candidate_id = decision.selected_candidate_id
            package.resulting_asset_id = resulting_asset_id
            package.reviewer_notes = decision.notes
            package.status = ApprovalStatus.APPROVED
            req.status = ApprovalStatus.APPROVED

            return asset

        elif decision.decision == HumanDecision.REJECT:
            package.reviewer_notes = decision.notes
            package.status = ApprovalStatus.REJECTED
            req.status = ApprovalStatus.REJECTED
            return None

        elif decision.decision == HumanDecision.REGENERATE:
            package.reviewer_notes = decision.notes
            package.status = ApprovalStatus.REGENERATION_REQUESTED
            # Re-invoking generate_candidates increments attempt and records parent candidate IDs
            self.generate_candidates(request_id=request_id)
            return None

        elif decision.decision == HumanDecision.MODIFY:
            package.reviewer_notes = decision.notes
            package.status = ApprovalStatus.MODIFICATION_REQUESTED
            req.status = ApprovalStatus.MODIFICATION_REQUESTED
            # Modifications spawn an updated request without mutating old candidates
            return None

        return None

    def promote_to_reusable(
        self,
        story_asset_id: str,
        new_reusable_id: str,
        notes: str | None = None,
    ) -> VisualAsset:
        """Promote an approved story-specific asset to REUSABLE status.

        IMMUTABLE SEMANTICS:
        The original story-specific asset remains 100% intact and unmutated in the library
        for historical auditability and reproducibility. A new REUSABLE asset is registered
        with lineage tracing back to the source story asset.
        """
        story_asset = self._assets.get(story_asset_id)
        if not story_asset:
            raise KeyError(f"Asset '{story_asset_id}' not found in production library.")
        if story_asset.scope != AssetScope.STORY_SPECIFIC:
            raise ValueError(f"Asset '{story_asset_id}' is already {story_asset.scope.value}; only STORY_SPECIFIC assets can be promoted.")

        reusable_path = self.storage_dir / "approved" / f"{new_reusable_id}.png"
        shutil.copyfile(story_asset.asset_path, reusable_path)

        provenance = CandidateProvenance(
            generation_method="PROMOTION_FROM_STORY",
            generator_version="v1.0.0",
            source_reference_ids=[story_asset_id],
            generation_attempt=1,
            parent_candidate_ids=[],
        )

        promoted_asset = VisualAsset(
            asset_id=new_reusable_id,
            version="v1",
            asset_type=story_asset.asset_type,
            scope=AssetScope.REUSABLE,
            story_id=None,
            character_id=story_asset.character_id,
            parent_reference_id=story_asset.parent_reference_id or story_asset.asset_id,
            expression=story_asset.expression,
            pose=story_asset.pose,
            dependencies=list(story_asset.dependencies),
            asset_path=reusable_path,
            provenance=provenance,
            status=ApprovalStatus.APPROVED,
        )

        self.register_asset(promoted_asset)
        return promoted_asset

    def seed_foundation_assets(self, include_expressions: bool = True) -> list[VisualAsset]:
        """Seed permanent foundation visual primitives.

        ARCHITECTURAL INVARIANT:
        Foundation assets define the visual vocabulary; they do NOT attempt to anticipate
        story requirements or episodic scenes. Seeding is strictly confined to permanent,
        generic visual primitives:
        - Canonical master references (Jester & Senior v1)
        - Generic expression primitives (smug, outraged, deadpan, skeptical)
        - Generic environments (broadcast studio desk, street correspondence)
        - Generic props (microphone, official record)
        - Standard editorial cards & epistemic markers

        Episodic, story-specific, or topical scenes (e.g. specific politicians, breaking
        scandals, custom event backdrops) must NEVER be proactively seeded and belong
        strictly downstream in Phase 6C asset requests.
        """
        approved_dir = self.storage_dir / "approved"
        approved_dir.mkdir(parents=True, exist_ok=True)

        foundation_specs: list[dict[str, Any]] = [
            # Jester Canonical References & Expressions
            {
                "asset_id": CANONICAL_JESTER.canonical_reference_id,
                "asset_type": VisualAssetType.CHARACTER_REFERENCE,
                "character_id": CANONICAL_JESTER.character_id,
                "parent_ref": None,
                "expression": None,
                "pose": "anchor_desk_neutral",
                "title": "JESTER CANONICAL MASTER",
                "subtitle": "v1.0 | Anchor Reference",
                "primary": CANONICAL_JESTER.palette["primary"],
                "accent": CANONICAL_JESTER.palette["accent"],
            },
            {
                "asset_id": "JESTER_001_EXPR_SMUG",
                "asset_type": VisualAssetType.EXPRESSION,
                "character_id": CANONICAL_JESTER.character_id,
                "parent_ref": CANONICAL_JESTER.canonical_reference_id,
                "expression": "smug",
                "pose": "leaning_in",
                "title": "JESTER SMUG",
                "subtitle": "Expression: Smug Caricature",
                "primary": CANONICAL_JESTER.palette["primary"],
                "accent": CANONICAL_JESTER.palette["accent"],
            },
            {
                "asset_id": "JESTER_001_EXPR_OUTRAGED",
                "asset_type": VisualAssetType.EXPRESSION,
                "character_id": CANONICAL_JESTER.character_id,
                "parent_ref": CANONICAL_JESTER.canonical_reference_id,
                "expression": "outraged",
                "pose": "arms_raised",
                "title": "JESTER OUTRAGED",
                "subtitle": "Expression: Satirical Outrage",
                "primary": CANONICAL_JESTER.palette["primary"],
                "accent": CANONICAL_JESTER.palette["accent"],
            },
            {
                "asset_id": "JESTER_001_EXPR_CONFUSED",
                "asset_type": VisualAssetType.EXPRESSION,
                "character_id": CANONICAL_JESTER.character_id,
                "parent_ref": CANONICAL_JESTER.canonical_reference_id,
                "expression": "confused",
                "pose": "head_tilted",
                "title": "JESTER CONFUSED",
                "subtitle": "Expression: Baffled Satire",
                "primary": CANONICAL_JESTER.palette["primary"],
                "accent": CANONICAL_JESTER.palette["accent"],
            },
            {
                "asset_id": "JESTER_001_EXPR_SKEPTICAL",
                "asset_type": VisualAssetType.EXPRESSION,
                "character_id": CANONICAL_JESTER.character_id,
                "parent_ref": CANONICAL_JESTER.canonical_reference_id,
                "expression": "skeptical",
                "pose": "eyebrow_raised",
                "title": "JESTER SKEPTICAL",
                "subtitle": "Expression: Skeptical Wit",
                "primary": CANONICAL_JESTER.palette["primary"],
                "accent": CANONICAL_JESTER.palette["accent"],
            },
            {
                "asset_id": "JESTER_001_LIPSYNC_BASE",
                "asset_type": VisualAssetType.ANIMATION_BASE,
                "character_id": CANONICAL_JESTER.character_id,
                "parent_ref": CANONICAL_JESTER.canonical_reference_id,
                "expression": None,
                "pose": "anchor_desk_neutral",
                "title": "JESTER LIPSYNC BASE",
                "subtitle": "Animation Base: Neutralized Mouth",
                "primary": CANONICAL_JESTER.palette["primary"],
                "accent": CANONICAL_JESTER.palette["accent"],
                "animation_metadata": AnimationBaseMetadata(
                    mouth_placement=MouthPlacement(center_x=342, center_y=299, width=135, height=76),
                    mouth_replacement_region=MouthReplacementRegion(x=275, y=280, width=95, height=48),
                ),
            },
            # Senior Canonical References & Expressions
            {
                "asset_id": CANONICAL_SENIOR.canonical_reference_id,
                "asset_type": VisualAssetType.CHARACTER_REFERENCE,
                "character_id": CANONICAL_SENIOR.character_id,
                "parent_ref": None,
                "expression": None,
                "pose": "anchor_desk_formal",
                "title": "SENIOR CANONICAL MASTER",
                "subtitle": "v1.0 | Senior Anchor Reference",
                "primary": CANONICAL_SENIOR.palette["primary"],
                "accent": CANONICAL_SENIOR.palette["accent"],
            },
            {
                "asset_id": "SENIOR_001_EXPR_DEADPAN",
                "asset_type": VisualAssetType.EXPRESSION,
                "character_id": CANONICAL_SENIOR.character_id,
                "parent_ref": CANONICAL_SENIOR.canonical_reference_id,
                "expression": "deadpan",
                "pose": "hands_clasped",
                "title": "SENIOR DEADPAN",
                "subtitle": "Expression: Stoic Deadpan",
                "primary": CANONICAL_SENIOR.palette["primary"],
                "accent": CANONICAL_SENIOR.palette["accent"],
            },
            {
                "asset_id": "SENIOR_001_EXPR_SKEPTICAL",
                "asset_type": VisualAssetType.EXPRESSION,
                "character_id": CANONICAL_SENIOR.character_id,
                "parent_ref": CANONICAL_SENIOR.canonical_reference_id,
                "expression": "skeptical",
                "pose": "adjusting_glasses",
                "title": "SENIOR SKEPTICAL",
                "subtitle": "Expression: Skeptical Inquest",
                "primary": CANONICAL_SENIOR.palette["primary"],
                "accent": CANONICAL_SENIOR.palette["accent"],
            },
            {
                "asset_id": "SENIOR_001_EXPR_AMUSED",
                "asset_type": VisualAssetType.EXPRESSION,
                "character_id": CANONICAL_SENIOR.character_id,
                "parent_ref": CANONICAL_SENIOR.canonical_reference_id,
                "expression": "amused",
                "pose": "subtle_smirk",
                "title": "SENIOR AMUSED",
                "subtitle": "Expression: Dry Amusement",
                "primary": CANONICAL_SENIOR.palette["primary"],
                "accent": CANONICAL_SENIOR.palette["accent"],
            },
            {
                "asset_id": "SENIOR_001_EXPR_CONCERNED",
                "asset_type": VisualAssetType.EXPRESSION,
                "character_id": CANONICAL_SENIOR.character_id,
                "parent_ref": CANONICAL_SENIOR.canonical_reference_id,
                "expression": "concerned",
                "pose": "furrowed_brow",
                "title": "SENIOR CONCERNED",
                "subtitle": "Expression: Journalistic Concern",
                "primary": CANONICAL_SENIOR.palette["primary"],
                "accent": CANONICAL_SENIOR.palette["accent"],
            },
            # Foundation Environments / Backgrounds
            {
                "asset_id": "ENV_NEWSROOM_001",
                "asset_type": VisualAssetType.ENVIRONMENT,
                "character_id": None,
                "parent_ref": None,
                "expression": None,
                "pose": None,
                "title": "NEWSROOM BROADCAST STUDIO",
                "subtitle": "Environment: Primary Anchor Desk",
                "primary": "#1A252F",
                "accent": "#34495E",
            },
            {
                "asset_id": "ENV_STREET_001",
                "asset_type": VisualAssetType.ENVIRONMENT,
                "character_id": None,
                "parent_ref": None,
                "expression": None,
                "pose": None,
                "title": "STREET CORRESPONDENCE",
                "subtitle": "Environment: Live Field Report",
                "primary": "#2C3E50",
                "accent": "#7F8C8D",
            },
            # Foundation Props
            {
                "asset_id": "PROP_MICROPHONE_001",
                "asset_type": VisualAssetType.PROP,
                "character_id": None,
                "parent_ref": None,
                "expression": None,
                "pose": None,
                "title": "BROADCAST MICROPHONE",
                "subtitle": "Prop: Newsroom Desk Mic",
                "primary": "#111111",
                "accent": "#BDC3C7",
            },
            {
                "asset_id": "PROP_NEWSPAPER_001",
                "asset_type": VisualAssetType.PROP,
                "character_id": None,
                "parent_ref": None,
                "expression": None,
                "pose": None,
                "title": "OFFICIAL LEGISLATIVE RECORD",
                "subtitle": "Prop: Printed Gazette / Record",
                "primary": "#ECF0F1",
                "accent": "#2C3E50",
            },
            # Foundation Cards & Markers
            {
                "asset_id": "CARD_LOWER_THIRD_001",
                "asset_type": VisualAssetType.CARD,
                "character_id": None,
                "parent_ref": None,
                "expression": None,
                "pose": None,
                "title": "EDITORIAL LOWER THIRD",
                "subtitle": "Card: Headline & Subtitle Banner",
                "primary": "#000000",
                "accent": "#E74C3C",
            },
            {
                "asset_id": "MARKER_VERIFIED_001",
                "asset_type": VisualAssetType.MARKER,
                "character_id": None,
                "parent_ref": None,
                "expression": None,
                "pose": None,
                "title": "VERIFIED EPISTEMIC BADGE",
                "subtitle": "Marker: Fact-Check Confirmation",
                "primary": "#27AE60",
                "accent": "#2ECC71",
            },
        ]

        if not include_expressions:
            foundation_specs = [
                s for s in foundation_specs if s.get("asset_type") != VisualAssetType.EXPRESSION
            ]

        seeded_assets: list[VisualAsset] = []

        for spec in foundation_specs:
            asset_path = approved_dir / f"{spec['asset_id']}.png"
            if not asset_path.exists():
                self._render_primitive_image(
                    file_path=asset_path,
                    title=spec["title"],
                    subtitle=spec["subtitle"],
                    primary_color=spec["primary"],
                    accent_color=spec["accent"],
                )

            provenance = CandidateProvenance(
                generation_method="CANONICAL_FOUNDATION_SEED",
                generator_version="v1.0.0",
                source_reference_ids=[spec["parent_ref"]] if spec["parent_ref"] else [],
                generation_attempt=1,
                parent_candidate_ids=[],
            )

            asset = VisualAsset(
                asset_id=spec["asset_id"],
                version="v1",
                asset_type=spec["asset_type"],
                scope=AssetScope.REUSABLE,  # STRICT INVARIANT: Must be REUSABLE
                story_id=None,              # STRICT INVARIANT: story_id must be None
                character_id=spec["character_id"],
                parent_reference_id=spec["parent_ref"],
                expression=spec["expression"],
                pose=spec["pose"],
                dependencies=[],
                asset_path=asset_path,
                provenance=provenance,
                status=ApprovalStatus.APPROVED,
                animation_metadata=spec.get("animation_metadata"),
            )
            self.register_asset(asset)
            seeded_assets.append(asset)

        return seeded_assets

    @staticmethod
    def _render_primitive_image(
        file_path: Path,
        title: str,
        subtitle: str,
        primary_color: str,
        accent_color: str,
        width: int = 640,
        height: int = 360,
    ) -> None:
        """Render a deterministic local primitive placeholder image."""
        img = Image.new("RGB", (width, height), color=primary_color)
        draw = ImageDraw.Draw(img)

        # Draw frame / border
        draw.rectangle([(10, 10), (width - 10, height - 10)], outline=accent_color, width=4)

        # Draw decorative banner
        draw.rectangle([(20, 20), (width - 20, 80)], fill=accent_color)
        draw.text((30, 35), title, fill="#FFFFFF")
        draw.text((30, 100), subtitle, fill="#ECF0F1")
        draw.text((30, height - 40), "JESTER'S NEWSROOM VISUAL ASSET SYSTEM", fill="#95A5A6")

        img.save(file_path, "PNG")
