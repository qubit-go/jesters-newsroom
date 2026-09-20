"""Deterministic Candidate Deduplication for Phase 6D.

Prevents redundant or identical candidates from progressing to validation,
curation, or human review by verifying image content SHA-256 digests.
"""
import hashlib
from pathlib import Path

from video.visuals.generation.models import GeneratedCandidate


def compute_file_sha256(file_path: Path) -> str:
    """Compute the SHA-256 digest of a file's binary content."""
    hasher = hashlib.sha256()
    with open(file_path, "rb") as f:
        while chunk := f.read(65536):
            hasher.update(chunk)
    return hasher.hexdigest()


class DeterministicCandidateDeduplicator:
    """Stateful or stateless candidate deduplicator across generation attempts."""

    def __init__(self) -> None:
        self._seen_hashes: set[str] = set()

    def register_hash(self, sha256_hash: str) -> None:
        """Register a known hash into the deduplicator history."""
        self._seen_hashes.add(sha256_hash)

    def is_duplicate(self, candidate: GeneratedCandidate) -> bool:
        """Check if candidate content matches any previously seen candidate."""
        return candidate.image_sha256 in self._seen_hashes

    def deduplicate(
        self,
        candidates: list[GeneratedCandidate],
    ) -> tuple[list[GeneratedCandidate], list[GeneratedCandidate]]:
        """Filter a batch of candidates into (unique, duplicates).

        Unique candidates have their hashes registered immediately.
        """
        unique: list[GeneratedCandidate] = []
        duplicates: list[GeneratedCandidate] = []

        for cand in candidates:
            if cand.image_sha256 in self._seen_hashes:
                duplicates.append(cand)
            else:
                self._seen_hashes.add(cand.image_sha256)
                unique.append(cand)

        return unique, duplicates
