"""Tests for Phase 8 publication models and providers."""
from pathlib import Path
import json
import pytest

from newsroom.production.publication import (
    ClaimProvenance,
    LocalArchivePublicationProvider,
    PublicationPackage,
    PublicationPackageStatus,
    PublicationResult,
    PublicationStatus,
)


def test_publication_package_creation():
    provenance = [
        ClaimProvenance(
            claim_id="claim-001",
            claim_text="AI breakthrough announced",
            verification_status="verified",
            senior_report_id="sr-001",
            source_publishers=["TechCrunch", "Reuters"],
            scene_ids=["scene-1", "scene-2"],
        )
    ]
    pkg = PublicationPackage(
        episode_id="ep-20260918-01",
        story_id="story-001",
        title="AI News Roundup",
        description="A satirical take on AI news.",
        video_path="/tmp/test_video.mp4",
        duration_ms=45000,
        claims_provenance=provenance,
        render_plan_id="rp-12345",
    )
    assert pkg.status == PublicationPackageStatus.READY
    assert len(pkg.claims_provenance) == 1
    assert pkg.claims_provenance[0].claim_id == "claim-001"


def test_local_archive_publication_success(tmp_path: Path):
    # Setup test video
    src_dir = tmp_path / "renders"
    src_dir.mkdir()
    video_file = src_dir / "final_cut.mp4"
    video_file.write_bytes(b"FAKE_MP4_CONTENT")

    archive_dir = tmp_path / "archive"
    provider = LocalArchivePublicationProvider(base_dir=archive_dir)

    pkg = PublicationPackage(
        episode_id="ep-001",
        story_id="story-001",
        title="Test Episode",
        description="Testing local archive publish.",
        video_path=str(video_file),
        duration_ms=10000,
        claims_provenance=[],
        render_plan_id="plan-001",
    )

    result = provider.publish(pkg)
    assert result.status == PublicationStatus.SUCCESS
    assert result.episode_id == "ep-001"
    assert pkg.status == PublicationPackageStatus.PUBLISHED

    dest_file = archive_dir / "ep-001" / "final_cut.mp4"
    meta_file = archive_dir / "ep-001" / "metadata.json"
    assert dest_file.exists()
    assert dest_file.read_bytes() == b"FAKE_MP4_CONTENT"
    assert meta_file.exists()

    meta_data = json.loads(meta_file.read_text(encoding="utf-8"))
    assert meta_data["episode_id"] == "ep-001"
    assert meta_data["status"] == "published"


def test_local_archive_publication_idempotent(tmp_path: Path):
    src_dir = tmp_path / "renders"
    src_dir.mkdir()
    video_file = src_dir / "final_cut.mp4"
    video_file.write_bytes(b"FAKE_MP4_CONTENT")

    archive_dir = tmp_path / "archive"
    provider = LocalArchivePublicationProvider(base_dir=archive_dir)

    pkg = PublicationPackage(
        episode_id="ep-001",
        story_id="story-001",
        title="Test Episode",
        description="Testing idempotency.",
        video_path=str(video_file),
        duration_ms=10000,
        claims_provenance=[],
        render_plan_id="plan-001",
    )

    res1 = provider.publish(pkg)
    assert res1.status == PublicationStatus.SUCCESS

    # Second publication should be ALREADY_PUBLISHED
    res2 = provider.publish(pkg)
    assert res2.status == PublicationStatus.ALREADY_PUBLISHED
    assert res2.published_path == res1.published_path


def test_local_archive_publication_missing_video(tmp_path: Path):
    archive_dir = tmp_path / "archive"
    provider = LocalArchivePublicationProvider(base_dir=archive_dir)

    pkg = PublicationPackage(
        episode_id="ep-missing",
        story_id="story-001",
        title="Missing Video Episode",
        description="Testing missing video.",
        video_path=str(tmp_path / "nonexistent.mp4"),
        duration_ms=10000,
        claims_provenance=[],
        render_plan_id="plan-001",
    )

    result = provider.publish(pkg)
    assert result.status == PublicationStatus.FAILED
    assert "does not exist" in result.error_message
    assert pkg.status == PublicationPackageStatus.READY
