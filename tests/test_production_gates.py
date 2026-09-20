"""Unit tests for Phase 8 Editorial and Media Review gates."""
from datetime import date
from pathlib import Path
import pytest

from newsroom.models import (
    ClaimVerificationStatus,
    Evidence,
    EvidenceRelationship,
    JesterVideoScript,
    NewsClaim,
    SeniorReport,
    Source,
    VerifiedClaim,
    VideoBeat,
    VideoFormat,
    VideoScene,
    VideoSpeaker,
)
from newsroom.production.gates import EditorialGate, MediaReviewGate
from newsroom.production.models import GateDecisionStatus, GateType
from video.rendering.models import RenderDiagnostics, RenderResult, RenderStatus


def create_mock_senior_report() -> SeniorReport:
    src = Source(
        title="Official Drone Registry",
        url="https://faa.gov/drones",
        publisher="FAA",
        publication_date=date(2026, 1, 1),
        source_type="primary_document",
    )
    ev = Evidence(source=src, excerpt="Drones must register.", relationship=EvidenceRelationship.SUPPORTS)
    orig_claim = NewsClaim(
        claim_id="CLM-001",
        claim="All commercial drones must register by March.",
        researcher_confidence=0.95,
        evidence=[ev],
    )
    claim1 = VerifiedClaim(
        claim_id="CLM-001",
        original_claim=orig_claim,
        status=ClaimVerificationStatus.VERIFIED,
        explanation="Verified against FAA records.",
        relevant_evidence=[ev],
    )
    return SeniorReport(
        headline="FAA Mandates Commercial Drone Registration",
        summary="New rules take effect in March.",
        final_article="Detailed coverage of the new drone rules...",
        verified_claims=[claim1],
    )


def create_mock_script(dialogue: str = "The government is registering every drone.", claim_ids: list[str] | None = None) -> JesterVideoScript:
    return JesterVideoScript(
        title="Drone Madness",
        hook="Opening hook",
        target_duration=10.0,
        format=VideoFormat.STANDARD_7_BEAT,
        scenes=[
            VideoScene(
                scene_id="SCENE-001",
                target_duration=10.0,
                speaker=VideoSpeaker.JESTER,
                beat=VideoBeat.HOOK,
                dialogue=dialogue,
                visual="Jester pointing at drone",
                claim_ids=claim_ids if claim_ids is not None else ["CLM-001"],
            )
        ],
    )


def test_editorial_gate_approved_and_pending():
    senior = create_mock_senior_report()
    script = create_mock_script()
    gate = EditorialGate()

    # auto_approve = False -> PENDING
    dec_pending = gate.evaluate(senior, script, auto_approve=False)
    assert dec_pending.status == GateDecisionStatus.PENDING
    assert dec_pending.gate_type == GateType.EDITORIAL
    assert "Awaiting human editorial authorization" in dec_pending.decision_notes

    # auto_approve = True -> APPROVED
    dec_approved = gate.evaluate(senior, script, auto_approve=True)
    assert dec_approved.status == GateDecisionStatus.APPROVED
    assert dec_approved.gate_type == GateType.EDITORIAL


def test_editorial_gate_phantom_claim_rejected():
    senior = create_mock_senior_report()
    # Script references non-existent CLM-PHANTOM-999
    bad_script = create_mock_script(claim_ids=["CLM-PHANTOM-999"])
    gate = EditorialGate()

    dec = gate.evaluate(senior, bad_script, auto_approve=True)
    assert dec.status == GateDecisionStatus.REJECTED
    assert "phantom claims" in dec.decision_notes


def test_editorial_gate_dialogue_leak_rejected():
    senior = create_mock_senior_report()
    # Dialogue leaks claim ID
    leaky_script = create_mock_script(dialogue="As stated in CLM-001 the drones are coming.")
    gate = EditorialGate()

    dec = gate.evaluate(senior, leaky_script, auto_approve=True)
    assert dec.status == GateDecisionStatus.REJECTED
    assert "leaked into spoken dialogue" in dec.decision_notes


def test_editorial_gate_empty_senior_report_rejected():
    empty_senior = SeniorReport(
        headline="No News",
        summary="Empty",
        final_article="Empty",
        verified_claims=[],
    )
    script = create_mock_script()
    gate = EditorialGate()

    dec = gate.evaluate(empty_senior, script, auto_approve=True)
    assert dec.status == GateDecisionStatus.REJECTED
    assert "zero verified claims" in dec.decision_notes


def test_media_review_gate_approved_and_pending(tmp_path):
    out_file = tmp_path / "video.mp4"
    out_file.write_bytes(b"dummy_mp4_content")

    valid_render = RenderResult(
        request_id="REQ_01",
        story_id="STORY_01",
        status=RenderStatus.SUCCESS,
        output_path=out_file,
        duration_ms=10000,
    )
    gate = MediaReviewGate()

    # auto_approve = False -> PENDING
    dec_pending = gate.evaluate(valid_render, auto_approve=False)
    assert dec_pending.status == GateDecisionStatus.PENDING
    assert dec_pending.gate_type == GateType.FINAL_MEDIA

    # auto_approve = True -> APPROVED
    dec_approved = gate.evaluate(valid_render, auto_approve=True)
    assert dec_approved.status == GateDecisionStatus.APPROVED
    assert dec_approved.gate_type == GateType.FINAL_MEDIA


def test_media_review_gate_failed_render_rejected():
    failed_render = RenderResult(
        request_id="REQ_02",
        story_id="STORY_01",
        status=RenderStatus.FAILED_EXECUTION,
        error_message="FFmpeg exited with error code 1",
    )
    gate = MediaReviewGate()

    dec = gate.evaluate(failed_render, auto_approve=True)
    assert dec.status == GateDecisionStatus.REJECTED
    assert "Video rendering failed" in dec.decision_notes


def test_media_review_gate_missing_file_rejected(tmp_path):
    missing_file = tmp_path / "non_existent.mp4"
    render_missing = RenderResult(
        request_id="REQ_03",
        story_id="STORY_01",
        status=RenderStatus.SUCCESS,
        output_path=missing_file,
    )
    gate = MediaReviewGate()

    dec = gate.evaluate(render_missing, auto_approve=True)
    assert dec.status == GateDecisionStatus.REJECTED
    assert "missing or empty" in dec.decision_notes
