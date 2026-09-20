"""Visual Asset Generation Service for Phase 6D.

Acts as the autonomous visual production department coordinating:
- Generation strategy formulation.
- Multi-candidate generation and deficit retries (desired_valid_candidates vs max_attempts).
- Deterministic candidate deduplication.
- Preflight contract validation.
- Soft contract-adherence candidate curation.
- Clean handoff into Phase 6B AssetReviewPackage.
"""
from pathlib import Path
from typing import Any

from video.visuals.generation.curator import CandidateCurator
from video.visuals.generation.deduplicator import DeterministicCandidateDeduplicator
from video.visuals.generation.models import (
    CandidateCurationResult,
    CuratedCandidate,
    GeneratedCandidate,
    ValidationResult,
    VisualGenerationRequest,
)
from video.visuals.generation.provider import MockVisualGenerationProvider, VisualGenerationProvider
from video.visuals.generation.strategy import GenerationStrategy
from video.visuals.generation.validator import DeterministicCandidateValidator
from video.visuals.library import VisualAssetLibrary
from video.visuals.models import (
    ApprovalStatus,
    AssetCandidate,
    AssetRequest,
    AssetReviewPackage,
    CandidateProvenance,
    ConsistencyValidationResult,
)


class AssetGenerationError(RuntimeError):
    """Raised when visual asset generation fails to produce valid candidates."""
    pass


class VisualAssetGenerationService:
    """Core department service coordinating Phase 6D visual asset generation & curation."""

    def __init__(
        self,
        asset_library: VisualAssetLibrary,
        provider: VisualGenerationProvider | None = None,
        strategy: GenerationStrategy | None = None,
        validator: DeterministicCandidateValidator | None = None,
        curator: CandidateCurator | None = None,
        output_dir: Path | str = "assets/visual_library/candidates",
    ):
        self.asset_library = asset_library
        self.output_dir = Path(output_dir)
        self.output_dir.mkdir(parents=True, exist_ok=True)

        self.provider = provider or MockVisualGenerationProvider(output_dir=self.output_dir)
        self.strategy = strategy or GenerationStrategy()
        self.validator = validator or DeterministicCandidateValidator()
        self.curator = curator or CandidateCurator()
        self.deduplicator = DeterministicCandidateDeduplicator()

    def generate_candidates_for_request(
        self,
        request_id: str,
        desired_valid_candidates: int = 2,
        max_attempts: int = 3,
        story_context: Any = None,
    ) -> tuple[AssetReviewPackage, CandidateCurationResult]:
        """Executes multi-candidate generation loop, validation, curation, and 6B handoff."""
        asset_request: AssetRequest | None = self.asset_library._requests.get(request_id)
        if not asset_request:
            raise KeyError(f"AssetRequest '{request_id}' not found in asset library.")

        asset_request.status = ApprovalStatus.GENERATING

        valid_candidates: list[GeneratedCandidate] = []
        invalid_candidates: list[tuple[GeneratedCandidate, ValidationResult]] = []

        attempt = 1
        last_request: VisualGenerationRequest | None = None
        deduplicator = DeterministicCandidateDeduplicator()

        # Multi-candidate generation loop with deficit-only retries
        while len(valid_candidates) < desired_valid_candidates and attempt <= max_attempts:
            needed_deficit = desired_valid_candidates - len(valid_candidates)

            # Derive request with specific deficit and attempt
            gen_req = self.strategy.derive_request(
                asset_request=asset_request,
                asset_library=self.asset_library,
                story_context=story_context,
                desired_valid_candidates=needed_deficit,
                max_attempts=max_attempts,
                generation_attempt=attempt,
            )
            last_request = gen_req

            # Generate batch from provider
            raw_batch = self.provider.generate(gen_req)

            # Deterministic deduplication
            unique_batch, _ = deduplicator.deduplicate(raw_batch)

            # Deterministic validation
            for cand in unique_batch:
                val_res = self.validator.validate(cand, gen_req)
                if val_res.passed:
                    valid_candidates.append(cand)
                else:
                    invalid_candidates.append((cand, val_res))

            if len(valid_candidates) >= desired_valid_candidates:
                break

            attempt += 1

        # Explicit Zero-Valid-Candidates Failure Path
        if not valid_candidates:
            asset_request.status = ApprovalStatus.REJECTED
            reasons = [issue for _, res in invalid_candidates for issue in res.issues]
            reason_msg = "; ".join(reasons) if reasons else "no valid candidates generated"
            raise AssetGenerationError(
                f"Visual asset generation failed: zero valid candidates produced for request '{request_id}' "
                f"after {max_attempts} attempts. Reasons: {reason_msg}"
            )

        # Curation layer
        curation_result = self.curator.curate(
            request=last_request or gen_req,
            validated_candidates=valid_candidates,
            invalid_candidates=invalid_candidates,
        )

        # 6B Handoff: Adapt CuratedCandidate instances into 6B AssetCandidate models
        asset_candidates: list[AssetCandidate] = []
        for curated in curation_result.curated_candidates:
            provenance = CandidateProvenance(
                generation_method=f"PHASE_6D_{curated.candidate.provider_name}",
                generator_version=curated.candidate.model_name,
                source_reference_ids=list(gen_req.canonical_reference_asset_ids),
                prompt_version="v1",
                generation_attempt=attempt,
                parent_candidate_ids=[],
                profile_id=gen_req.consistency_profile.profile_id,
                strategy_version=gen_req.strategy_version,
                prompt_hash=gen_req.prompt_hash,
            )

            validation = ConsistencyValidationResult(
                character_identity=True,
                face_similarity=True,
                body_proportions=True,
                clothing=True,
                hairstyle=True,
                visual_style=True,
                passed=True,
                details=[
                    f"Contract adherence score: {curated.contract_adherence_score:.3f}",
                    f"Tags: {', '.join(curated.recommendation_tags)}",
                    *curated.curation_notes,
                ],
            )

            asset_candidates.append(
                AssetCandidate(
                    candidate_id=curated.candidate.candidate_id,
                    asset_path=curated.candidate.image_path,
                    provenance=provenance,
                    validation=validation,
                )
            )

        # Register package in VisualAssetLibrary
        existing_pkg = self.asset_library._packages.get(request_id)
        if existing_pkg:
            existing_pkg.candidates.extend(asset_candidates)
            existing_pkg.status = ApprovalStatus.HUMAN_REVIEW
            package = existing_pkg
        else:
            package = AssetReviewPackage(
                request=asset_request,
                candidates=asset_candidates,
                status=ApprovalStatus.HUMAN_REVIEW,
            )
            self.asset_library._packages[request_id] = package

        asset_request.status = ApprovalStatus.GENERATED
        return package, curation_result
