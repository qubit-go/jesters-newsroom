"""Phase 6D — Visual Asset Generation & Curation Subsystem.

The autonomous Visual Production Department of Jester's Newsroom.
"""
from video.visuals.generation.curator import CandidateCurator
from video.visuals.generation.deduplicator import DeterministicCandidateDeduplicator, compute_file_sha256
from video.visuals.generation.mcp_provider import NanoBananaMCPProvider, ProviderGenerationError
from video.visuals.generation.models import (
    CandidateCurationResult,
    CandidateQualityMetadata,
    CharacterAssetMetadata,
    CuratedCandidate,
    GeneratedCandidate,
    RejectedCandidate,
    ValidationResult,
    VisualGenerationRequest,
)
from video.visuals.generation.policy import VisualReviewPolicy
from video.visuals.generation.provider import MockVisualGenerationProvider, VisualGenerationProvider
from video.visuals.generation.service import AssetGenerationError, VisualAssetGenerationService
from video.visuals.generation.strategy import GenerationStrategy
from video.visuals.generation.validator import DeterministicCandidateValidator

__all__ = [
    "AssetGenerationError",
    "CandidateCurationResult",
    "CandidateCurator",
    "CandidateQualityMetadata",
    "CharacterAssetMetadata",
    "CuratedCandidate",
    "DeterministicCandidateDeduplicator",
    "DeterministicCandidateValidator",
    "GeneratedCandidate",
    "GenerationStrategy",
    "MockVisualGenerationProvider",
    "NanoBananaMCPProvider",
    "ProviderGenerationError",
    "RejectedCandidate",
    "ValidationResult",
    "VisualAssetGenerationService",
    "VisualGenerationProvider",
    "VisualGenerationRequest",
    "VisualReviewPolicy",
    "compute_file_sha256",
]
