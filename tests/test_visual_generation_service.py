"""Tests for Phase 6D VisualAssetGenerationService."""
from pathlib import Path
import pytest
from PIL import Image

from video.visuals.generation.deduplicator import compute_file_sha256
from video.visuals.generation.models import (
    GeneratedCandidate,
    VisualGenerationRequest,
)
from video.visuals.generation.provider import MockVisualGenerationProvider, VisualGenerationProvider
from video.visuals.generation.service import AssetGenerationError, VisualAssetGenerationService
from video.visuals.library import VisualAssetLibrary
from video.visuals.models import (
    ApprovalStatus,
    AssetRequest,
    AssetScope,
    VisualAssetType,
)


def _create_sample_asset_request(
    request_id: str = "REQ_TEST_001",
    scope: AssetScope = AssetScope.REUSABLE,
    asset_type: VisualAssetType = VisualAssetType.CHARACTER_VARIATION,
    character_id: str = "jester",
    expression: str = "smug",
) -> AssetRequest:
    return AssetRequest(
        request_id=request_id,
        scope=scope,
        asset_type=asset_type,
        character_id=character_id,
        expression=expression,
    )


def test_service_successful_generation_and_6b_handoff(tmp_path: Path):
    """Verify standard candidate generation, curation, and 6B review package assembly."""
    library = VisualAssetLibrary(storage_dir=tmp_path / "lib")
    request = _create_sample_asset_request()
    library._requests[request.request_id] = request

    service = VisualAssetGenerationService(
        asset_library=library,
        output_dir=tmp_path / "candidates",
    )

    package, curation_result = service.generate_candidates_for_request(
        request_id=request.request_id,
        desired_valid_candidates=2,
        max_attempts=3,
    )

    assert package is not None
    assert package.request.request_id == request.request_id
    assert package.status == ApprovalStatus.HUMAN_REVIEW
    assert request.status == ApprovalStatus.GENERATED

    # Verify curated candidates count
    assert len(curation_result.curated_candidates) == 2
    assert len(package.candidates) == 2

    # Verify 6B provenance enrichment
    top_cand = package.candidates[0]
    prov = top_cand.provenance
    assert prov is not None
    assert prov.generation_method.startswith("PHASE_6D_")
    assert prov.profile_id == "NEWSROOM_BROADCAST_V1"
    assert prov.strategy_version == "v1.0.0"
    assert len(prov.prompt_hash) == 64
    assert top_cand.validation.passed is True
    assert "Contract adherence score:" in top_cand.validation.details[0]


class FlakyProvider(VisualGenerationProvider):
    """Provider that emits 1 valid and 1 invalid candidate on attempt 1,

    then verifies that attempt 2 requests exactly the deficit (1 candidate).
    """

    def __init__(self, output_dir: Path):
        self.output_dir = output_dir
        self.recorded_deficits: list[int] = []
        self.attempts = 0

    @property
    def provider_name(self) -> str:
        return "FlakyProvider"

    def generate(self, request: VisualGenerationRequest) -> list[GeneratedCandidate]:
        self.attempts += 1
        self.recorded_deficits.append(request.desired_valid_candidates)

        results = []
        w, h = (900, 1200) if request.aspect_ratio == "3:4" else (1024, 1024)

        if self.attempts == 1:
            # Candidate 1: Valid
            img1 = Image.new("RGBA", (w, h), (0, 0, 0, 0))
            for x in range(w // 4, 3 * w // 4):
                for y in range(h // 4, 3 * h // 4):
                    img1.putpixel((x, y), (200, 100, 50, 255))
            path1 = self.output_dir / f"cand_1_att_{self.attempts}.png"
            img1.save(path1)
            results.append(
                GeneratedCandidate(
                    candidate_id=f"CAND_1_{self.attempts}",
                    request_id=request.request_id,
                    image_path=path1,
                    image_sha256=compute_file_sha256(path1),
                    dimensions=(w, h),
                    has_transparency=True,
                    provider_name=self.provider_name,
                    model_name="flaky-v1",
                    generation_attempt=self.attempts,
                )
            )

            # Candidate 2: Invalid (100% transparent, fails alpha coverage)
            img2 = Image.new("RGBA", (w, h), (0, 0, 0, 0))
            path2 = self.output_dir / f"cand_2_att_{self.attempts}.png"
            img2.save(path2)
            results.append(
                GeneratedCandidate(
                    candidate_id=f"CAND_2_{self.attempts}",
                    request_id=request.request_id,
                    image_path=path2,
                    image_sha256=compute_file_sha256(path2),
                    dimensions=(w, h),
                    has_transparency=False,
                    provider_name=self.provider_name,
                    model_name="flaky-v1",
                    generation_attempt=self.attempts,
                )
            )
        else:
            # Attempt 2: Valid candidate
            img3 = Image.new("RGBA", (w, h), (0, 0, 0, 0))
            for x in range(w // 4, 3 * w // 4):
                for y in range(h // 4, 3 * h // 4):
                    img3.putpixel((x, y), (50, 150, 220, 255))
            path3 = self.output_dir / f"cand_3_att_{self.attempts}.png"
            img3.save(path3)
            results.append(
                GeneratedCandidate(
                    candidate_id=f"CAND_3_{self.attempts}",
                    request_id=request.request_id,
                    image_path=path3,
                    image_sha256=compute_file_sha256(path3),
                    dimensions=(w, h),
                    has_transparency=True,
                    provider_name=self.provider_name,
                    model_name="flaky-v1",
                    generation_attempt=self.attempts,
                )
            )

        return results


def test_deficit_only_retry_behavior(tmp_path: Path):
    """Verify that retries only request the missing deficit and accumulate valid candidates."""
    library = VisualAssetLibrary(storage_dir=tmp_path / "lib")
    request = _create_sample_asset_request()
    library._requests[request.request_id] = request

    flaky_provider = FlakyProvider(output_dir=tmp_path / "candidates")
    service = VisualAssetGenerationService(
        asset_library=library,
        provider=flaky_provider,
        output_dir=tmp_path / "candidates",
    )

    package, curation = service.generate_candidates_for_request(
        request_id=request.request_id,
        desired_valid_candidates=2,
        max_attempts=3,
    )

    # Attempt 1 requested 2 candidates. 1 valid, 1 invalid -> deficit = 1
    # Attempt 2 requested 1 candidate (the deficit). 1 valid -> total valid = 2.
    assert flaky_provider.recorded_deficits == [2, 1]
    assert len(package.candidates) == 2
    assert len(curation.curated_candidates) == 2
    assert len(curation.rejected_candidates) == 1


class DefectiveProvider(VisualGenerationProvider):
    """Always generates fully transparent (invalid) candidates."""

    def __init__(self, output_dir: Path):
        self.output_dir = output_dir

    @property
    def provider_name(self) -> str:
        return "DefectiveProvider"

    def generate(self, request: VisualGenerationRequest) -> list[GeneratedCandidate]:
        results = []
        w, h = 1024, 1024
        for i in range(request.desired_valid_candidates):
            img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
            path = self.output_dir / f"defective_{request.generation_attempt}_{i}.png"
            img.save(path)
            results.append(
                GeneratedCandidate(
                    candidate_id=f"DEF_{request.generation_attempt}_{i}",
                    request_id=request.request_id,
                    image_path=path,
                    image_sha256=compute_file_sha256(path),
                    dimensions=(w, h),
                    has_transparency=False,
                    provider_name=self.provider_name,
                    model_name="defective-v1",
                    generation_attempt=request.generation_attempt,
                )
            )
        return results


def test_zero_valid_candidates_raises_asset_generation_error(tmp_path: Path):
    """Verify that zero valid candidates after max_attempts transitions request to REJECTED

    and raises AssetGenerationError.
    """
    library = VisualAssetLibrary(storage_dir=tmp_path / "lib")
    request = _create_sample_asset_request()
    library._requests[request.request_id] = request

    defective_provider = DefectiveProvider(output_dir=tmp_path / "candidates")
    service = VisualAssetGenerationService(
        asset_library=library,
        provider=defective_provider,
        output_dir=tmp_path / "candidates",
    )

    with pytest.raises(AssetGenerationError) as exc_info:
        service.generate_candidates_for_request(
            request_id=request.request_id,
            desired_valid_candidates=2,
            max_attempts=2,
        )

    assert "zero valid candidates produced" in str(exc_info.value)
    assert request.status == ApprovalStatus.REJECTED


def test_service_raises_on_unknown_request_id(tmp_path: Path):
    """Verify KeyError when requested ID is not registered in 6B library."""
    library = VisualAssetLibrary(storage_dir=tmp_path / "lib")
    service = VisualAssetGenerationService(asset_library=library, output_dir=tmp_path)

    with pytest.raises(KeyError):
        service.generate_candidates_for_request("DOES_NOT_EXIST")
