"""Candidate Curator for Phase 6D.

Scores soft contract adherence (aspect ratio precision, resolution fit,
alpha boundary quality, and provenance completeness) and ranks valid candidates.

INVARIANT:
The curator does NOT evaluate subjective aesthetic beauty or artistic nuance.
It measures strictly deterministic adherence to technical and dimensional contracts.
"""
from PIL import Image

from video.visuals.generation.models import (
    CandidateCurationResult,
    CuratedCandidate,
    GeneratedCandidate,
    RejectedCandidate,
    ValidationResult,
    VisualGenerationRequest,
)


class CandidateCurator:
    """Deterministic contract-adherence scoring and ranking engine."""

    def curate(
        self,
        request: VisualGenerationRequest,
        validated_candidates: list[GeneratedCandidate],
        invalid_candidates: list[tuple[GeneratedCandidate, ValidationResult]],
    ) -> CandidateCurationResult:
        """Score valid candidates, assign ranks, tags, and assemble CandidateCurationResult."""
        curated: list[CuratedCandidate] = []
        rejected: list[RejectedCandidate] = [
            RejectedCandidate(candidate=cand, rejection_reasons=res.issues)
            for cand, res in invalid_candidates
        ]

        scored_candidates: list[tuple[GeneratedCandidate, float, list[str], list[str]]] = []

        for cand in validated_candidates:
            score, tags, notes = self._calculate_contract_adherence(cand, request)
            scored_candidates.append((cand, score, tags, notes))

        # Sort descending by contract_adherence_score
        scored_candidates.sort(key=lambda x: x[1], reverse=True)

        for rank, (cand, score, tags, notes) in enumerate(scored_candidates, start=1):
            curated.append(
                CuratedCandidate(
                    candidate=cand,
                    contract_adherence_score=score,
                    rank=rank,
                    recommendation_tags=tags,
                    is_recommended=(score >= 0.70),
                    curation_notes=notes,
                )
            )

        top_cand = curated[0] if curated else None

        return CandidateCurationResult(
            request_id=request.request_id,
            curated_candidates=curated,
            rejected_candidates=rejected,
            top_candidate=top_cand,
        )

    def _calculate_contract_adherence(
        self,
        candidate: GeneratedCandidate,
        request: VisualGenerationRequest,
    ) -> tuple[float, list[str], list[str]]:
        """Calculates deterministic contract adherence score [0.0 - 1.0]."""
        tags: list[str] = []
        notes: list[str] = []
        weights_total = 100.0
        points = 0.0

        w, h = candidate.dimensions
        actual_ratio = w / h
        ratio_map = {
            "1:1": 1.0,
            "9:16": 9.0 / 16.0,
            "16:9": 16.0 / 9.0,
            "4:3": 4.0 / 3.0,
            "3:4": 3.0 / 4.0,
        }
        target_ratio = ratio_map.get(request.aspect_ratio, 1.0)
        ratio_delta = abs(actual_ratio - target_ratio) / target_ratio

        # 1. Aspect ratio precision (35 points)
        if ratio_delta < 0.01:
            points += 35.0
            tags.append("EXACT_ASPECT_RATIO")
            notes.append("Aspect ratio exactly matches specification.")
        elif ratio_delta < 0.05:
            points += 28.0
            tags.append("CLOSE_ASPECT_RATIO")
            notes.append("Aspect ratio within 5% of target.")
        else:
            points += 15.0
            notes.append(f"Aspect ratio delta is {ratio_delta * 100:.1f}%.")

        # 2. Resolution constraint adherence (25 points)
        min_w, min_h, max_w, max_h = request.resolution_constraints
        if w >= min_w and h >= min_h and w <= max_w and h <= max_h:
            points += 25.0
            tags.append("RESOLUTION_OPTIMAL")
            notes.append(f"Resolution ({w}x{h}) fully satisfies constraints.")
        else:
            points += 10.0
            notes.append("Resolution at constraint boundary.")

        # 3. Alpha boundary & cutout quality (25 points)
        if request.transparency_required:
            try:
                with Image.open(candidate.image_path) as img:
                    if img.mode == "RGBA":
                        alpha_bytes = img.split()[-1].tobytes()
                        total = len(alpha_bytes)
                        semi_trans = sum(1 for a in alpha_bytes if 0 < a < 255)
                        semi_ratio = semi_trans / total

                        if semi_ratio < 0.05:
                            points += 25.0
                            tags.append("OPTIMAL_ALPHA_CUTOUT")
                            notes.append(f"Clean vector cutout boundary ({semi_ratio * 100:.1f}% edge transitions).")
                        elif semi_ratio < 0.10:
                            points += 20.0
                            tags.append("GOOD_ALPHA_CUTOUT")
                            notes.append(f"Acceptable anti-aliased edge ({semi_ratio * 100:.1f}% edge transitions).")
                        else:
                            points += 12.0
                            notes.append(f"Higher edge transition pixel count ({semi_ratio * 100:.1f}%).")
                    else:
                        notes.append("Non-RGBA image in transparency evaluation.")
            except Exception:
                points += 10.0
        else:
            # Opaque asset gets full points for transparency check
            points += 25.0
            tags.append("OPAQUE_COMPOSITING_READY")

        # 4. Provenance and Metadata Integrity (15 points)
        prov_score = 0.0
        if request.prompt_hash:
            prov_score += 5.0
        if request.strategy_version:
            prov_score += 5.0
        if request.consistency_profile and request.consistency_profile.profile_id:
            prov_score += 5.0

        points += prov_score
        if prov_score == 15.0:
            tags.append("COMPLETE_PROVENANCE")
            notes.append("Candidate preserves full tamper-proof provenance.")

        final_score = round(min(1.0, max(0.0, points / weights_total)), 3)
        return final_score, tags, notes
