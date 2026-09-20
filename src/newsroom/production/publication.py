"""Phase 8 — Publication Architecture and Providers."""
from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from pathlib import Path
import shutil
from typing import Protocol

from pydantic import BaseModel, ConfigDict, Field


class PublicationPackageStatus(str, Enum):
    """Lifecycle status of a publication package."""

    READY = "ready"
    PUBLISHED = "published"


class PublicationStatus(str, Enum):
    """Outcome status of a publication attempt."""

    SUCCESS = "success"
    FAILED = "failed"
    ALREADY_PUBLISHED = "already_published"


class ClaimProvenance(BaseModel):
    """Strongly-typed narrative claim provenance record."""

    model_config = ConfigDict(frozen=True)

    claim_id: str
    claim_text: str
    verification_status: str
    senior_report_id: str
    source_publishers: list[str] = Field(default_factory=list)
    scene_ids: list[str] = Field(default_factory=list)


class PublicationPackage(BaseModel):
    """Self-contained publication package bundling video, metadata, and editorial provenance."""

    episode_id: str
    story_id: str
    title: str
    description: str
    video_path: str
    duration_ms: int
    claims_provenance: list[ClaimProvenance] = Field(default_factory=list)
    render_plan_id: str
    status: PublicationPackageStatus = PublicationPackageStatus.READY
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class PublicationResult(BaseModel):
    """Result of a publication attempt by a PublicationProvider."""

    status: PublicationStatus
    episode_id: str
    target: str
    published_path: str | None = None
    timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    error_message: str | None = None


class PublicationProvider(Protocol):
    """Protocol for publication providers (e.g., local archive, YouTube, TikTok, CMS)."""

    def publish(self, package: PublicationPackage) -> PublicationResult:
        """Publish a publication package to the target platform/destination."""
        ...


class LocalArchivePublicationProvider:
    """Publishes packages to a local disk archive with metadata and assets."""

    def __init__(self, base_dir: Path | str = "artifacts/episodes") -> None:
        self.base_dir = Path(base_dir)

    def publish(self, package: PublicationPackage) -> PublicationResult:
        """Publishes the package to the local archive directory.

        Idempotency: If the episode archive directory already contains a valid
        metadata.json and the published video, returns ALREADY_PUBLISHED.
        """
        episode_dir = self.base_dir / package.episode_id
        target_str = str(episode_dir)
        meta_file = episode_dir / "metadata.json"

        # Check for existing publication
        if episode_dir.exists() and meta_file.exists():
            dest_video = episode_dir / Path(package.video_path).name
            if dest_video.exists():
                return PublicationResult(
                    status=PublicationStatus.ALREADY_PUBLISHED,
                    episode_id=package.episode_id,
                    target=target_str,
                    published_path=str(dest_video),
                    timestamp=datetime.now(timezone.utc),
                    error_message=None,
                )

        # Check source video existence
        src_video = Path(package.video_path)
        if not src_video.exists():
            return PublicationResult(
                status=PublicationStatus.FAILED,
                episode_id=package.episode_id,
                target=target_str,
                published_path=None,
                timestamp=datetime.now(timezone.utc),
                error_message=f"Source video file does not exist: {src_video}",
            )

        try:
            episode_dir.mkdir(parents=True, exist_ok=True)
            dest_video = episode_dir / src_video.name
            if src_video.resolve() != dest_video.resolve():
                shutil.copy2(src_video, dest_video)

            # Update package status
            package.status = PublicationPackageStatus.PUBLISHED

            # Write publication metadata
            meta_file.write_text(package.model_dump_json(indent=2), encoding="utf-8")

            return PublicationResult(
                status=PublicationStatus.SUCCESS,
                episode_id=package.episode_id,
                target=target_str,
                published_path=str(dest_video),
                timestamp=datetime.now(timezone.utc),
                error_message=None,
            )
        except Exception as e:
            return PublicationResult(
                status=PublicationStatus.FAILED,
                episode_id=package.episode_id,
                target=target_str,
                published_path=None,
                timestamp=datetime.now(timezone.utc),
                error_message=str(e),
            )
