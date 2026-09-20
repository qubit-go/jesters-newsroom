"""Tests for Phase 6D deduplication, multi-stage validation, and curation."""
from pathlib import Path
from PIL import Image, ImageDraw
import pytest

from video.visuals.generation.curator import CandidateCurator
from video.visuals.generation.deduplicator import (
    DeterministicCandidateDeduplicator,
    compute_file_sha256,
)
from video.visuals.generation.models import GeneratedCandidate, VisualGenerationRequest
from video.visuals.generation.validator import DeterministicCandidateValidator
from video.visuals.models import AssetScope, VisualAssetType


def test_candidate_deduplication(tmp_path: Path):
    dedup = DeterministicCandidateDeduplicator()

    file_a = tmp_path / "cand_a.png"
    file_a.write_bytes(b"SAME_CONTENT_BYTES")
    file_b = tmp_path / "cand_b.png"
    file_b.write_bytes(b"SAME_CONTENT_BYTES")
    file_c = tmp_path / "cand_c.png"
    file_c.write_bytes(b"DIFFERENT_CONTENT_BYTES")

    cand_a = GeneratedCandidate(
        candidate_id="cand_a",
        image_path=file_a,
        image_sha256=compute_file_sha256(file_a),
        dimensions=(100, 100),
        has_transparency=False,
    )
    cand_b = GeneratedCandidate(
        candidate_id="cand_b",
        image_path=file_b,
        image_sha256=compute_file_sha256(file_b),
        dimensions=(100, 100),
        has_transparency=False,
    )
    cand_c = GeneratedCandidate(
        candidate_id="cand_c",
        image_path=file_c,
        image_sha256=compute_file_sha256(file_c),
        dimensions=(100, 100),
        has_transparency=False,
    )

    unique, duplicates = dedup.deduplicate([cand_a, cand_b, cand_c])

    assert len(unique) == 2
    assert cand_a in unique
    assert cand_c in unique
    assert len(duplicates) == 1
    assert cand_b in duplicates


def test_validator_multi_stage_transparency(tmp_path: Path):
    validator = DeterministicCandidateValidator()

    req = VisualGenerationRequest(
        request_id="REQ_VAL_001",
        asset_type=VisualAssetType.CHARACTER_VARIATION,
        purpose="Test character transparency",
        scope=AssetScope.REUSABLE,
        character_id="JESTER_001",
        aspect_ratio="3:4",
        orientation="portrait",
        transparency_required=True,
        resolution_constraints=(600, 800, 1200, 1600),
    )

    # 1. Valid clean cutout (3:4 ratio, 900x1200, transparent corners, centered subject)
    valid_file = tmp_path / "valid_cutout.png"
    img = Image.new("RGBA", (900, 1200), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    draw.rectangle([200, 200, 700, 1000], fill=(120, 40, 180, 255))
    img.save(valid_file, "PNG")

    cand_valid = GeneratedCandidate(
        candidate_id="valid_cand",
        image_path=valid_file,
        image_sha256=compute_file_sha256(valid_file),
        format="PNG",
        dimensions=(900, 1200),
        has_transparency=True,
    )
    res_valid = validator.validate(cand_valid, req)
    assert res_valid.passed is True
    assert res_valid.checks["corners_transparent"] is True
    assert res_valid.checks["clean_cutout_edges"] is True

    # 2. Reject solid alpha (alpha=255 everywhere, even if RGBA)
    solid_alpha_file = tmp_path / "solid_alpha.png"
    img_solid = Image.new("RGBA", (900, 1200), (20, 30, 40, 255))
    draw = ImageDraw.Draw(img_solid)
    draw.rectangle([200, 200, 700, 1000], fill=(200, 40, 80, 255))
    img_solid.save(solid_alpha_file, "PNG")

    cand_solid = GeneratedCandidate(
        candidate_id="solid_cand",
        image_path=solid_alpha_file,
        image_sha256=compute_file_sha256(solid_alpha_file),
        format="PNG",
        dimensions=(900, 1200),
        has_transparency=False,
    )
    res_solid = validator.validate(cand_solid, req)
    assert res_solid.passed is False
    assert res_solid.checks["alpha_actually_used"] is False

    # 3. Reject opaque corners / background not cut out
    opaque_corners_file = tmp_path / "opaque_corners.png"
    img_corners = Image.new("RGBA", (900, 1200), (255, 255, 255, 255))
    draw = ImageDraw.Draw(img_corners)
    # Put a transparent hole in the middle, but corners are opaque
    draw.rectangle([300, 300, 600, 600], fill=(0, 0, 0, 0))
    img_corners.save(opaque_corners_file, "PNG")

    cand_corners = GeneratedCandidate(
        candidate_id="corners_cand",
        image_path=opaque_corners_file,
        image_sha256=compute_file_sha256(opaque_corners_file),
        format="PNG",
        dimensions=(900, 1200),
        has_transparency=True,
    )
    res_corners = validator.validate(cand_corners, req)
    assert res_corners.passed is False
    assert res_corners.checks["corners_transparent"] is False


def test_candidate_curator_contract_adherence(tmp_path: Path):
    curator = CandidateCurator()

    req = VisualGenerationRequest(
        request_id="REQ_CUR_001",
        asset_type=VisualAssetType.PROP,
        purpose="Studio Desk Microphone",
        scope=AssetScope.REUSABLE,
        aspect_ratio="1:1",
        orientation="square",
        transparency_required=True,
        resolution_constraints=(500, 500, 1000, 1000),
        prompt="Studio desk microphone",
        prompt_hash="abc123hash",
        strategy_version="v1.0.0",
    )

    # Candidate 1: Exact 1:1 ratio (800x800) with clean alpha cutout
    f1 = tmp_path / "cand1.png"
    img1 = Image.new("RGBA", (800, 800), (0, 0, 0, 0))
    draw1 = ImageDraw.Draw(img1)
    draw1.ellipse([250, 250, 550, 550], fill=(40, 40, 40, 255))
    img1.save(f1, "PNG")

    cand1 = GeneratedCandidate(
        candidate_id="cand_exact",
        image_path=f1,
        image_sha256=compute_file_sha256(f1),
        format="PNG",
        dimensions=(800, 800),
        has_transparency=True,
    )

    # Candidate 2: Slightly non-square ratio (800x750)
    f2 = tmp_path / "cand2.png"
    img2 = Image.new("RGBA", (800, 750), (0, 0, 0, 0))
    draw2 = ImageDraw.Draw(img2)
    draw2.ellipse([250, 250, 550, 500], fill=(40, 40, 40, 255))
    img2.save(f2, "PNG")

    cand2 = GeneratedCandidate(
        candidate_id="cand_approx",
        image_path=f2,
        image_sha256=compute_file_sha256(f2),
        format="PNG",
        dimensions=(800, 750),
        has_transparency=True,
    )

    curation_res = curator.curate(
        request=req,
        validated_candidates=[cand1, cand2],
        invalid_candidates=[],
    )

    assert len(curation_res.curated_candidates) == 2
    # cand1 should rank higher due to exact 1:1 aspect ratio
    assert curation_res.top_candidate.candidate.candidate_id == "cand_exact"
    assert curation_res.top_candidate.contract_adherence_score > curation_res.curated_candidates[1].contract_adherence_score
    assert "EXACT_ASPECT_RATIO" in curation_res.top_candidate.recommendation_tags
    assert curation_res.top_candidate.rank == 1
    assert curation_res.curated_candidates[1].rank == 2
