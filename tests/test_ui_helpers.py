from datetime import date
import pytest

from newsroom.models import (
    ClaimVerificationStatus,
    Evidence,
    EvidenceRelationship,
    HumanEditorialInput,
    JesterReport,
    NewsClaim,
    NewsroomResult,
    ResearcherRole,
    ResearchReport,
    SeniorReport,
    Source,
    VerifiedClaim,
    JesterVideoScript,
    VideoScene,
    VideoSpeaker,
)
from newsroom.ui_helpers import (
    export_newsroom_result_markdown,
    get_relationship_badge,
    get_status_badge,
)


def sample_result() -> NewsroomResult:
    source = Source(
        title="Official Gazette Notice",
        url="https://egazette.gov.in/notice/1",
        publisher="Government of India",
        publication_date=date(2025, 1, 15),
        source_type="press_release",
    )
    ev = Evidence(
        source=source,
        excerpt="No such legalization bill was introduced or passed in Parliament.",
        relationship=EvidenceRelationship.CONTRADICTS,
    )
    claim = NewsClaim(
        claim_id="CLM-SKEP-001",
        claim="Parliament has not legalized recreational marijuana.",
        evidence=[ev],
        researcher_confidence=0.98,
    )
    report = ResearchReport(
        researcher_role=ResearcherRole.SKEPTICAL_RESEARCHER,
        topic="Marijuana Legalization in India",
        claims=[claim],
        unresolved_questions=["Are there state-level industrial hemp initiatives?"],
    )
    vc = VerifiedClaim(
        claim_id=claim.claim_id,
        original_claim=claim,
        status=ClaimVerificationStatus.VERIFIED,
        explanation="Confirmed against parliamentary records and the active NDPS Act.",
        relevant_evidence=[ev],
    )
    senior = SeniorReport(
        headline="Fact Check: Indian Parliament Has Not Legalized Marijuana",
        summary="Viral claims regarding cannabis legalization in India contradict existing statutory laws.",
        verified_claims=[vc],
        final_article="Despite recurring online rumors, cannabis remains controlled under the NDPS Act 1985...",
        unresolved_questions=["Will medicinal CBD regulations expand?"],
    )
    jester = JesterReport(
        humorous_headline="Chai Stalls Stunned as Fake Weed Bill Fails to Light Up Parliament",
        humorous_article="In a tragic blow to stoner economists across the subcontinent...",
    )
    return NewsroomResult(
        human_input=HumanEditorialInput(
            topic="Marijuana Legalization in India",
            editorial_direction="Scrutinize official gazettes.",
        ),
        junior_reports=[report],
        senior_report=senior,
        jester_report=jester,
    )


def test_get_status_badge():
    """Verify status badges map accurately for all 4 statuses."""
    assert "VERIFIED" in get_status_badge(ClaimVerificationStatus.VERIFIED)
    assert "PROBABLE" in get_status_badge(ClaimVerificationStatus.PROBABLE)
    assert "DISPUTED" in get_status_badge(ClaimVerificationStatus.DISPUTED)
    assert "UNSUPPORTED" in get_status_badge(ClaimVerificationStatus.UNSUPPORTED)


def test_get_relationship_badge():
    """Verify relationship badges return appropriate symbols."""
    assert "SUPPORTS" in get_relationship_badge(EvidenceRelationship.SUPPORTS)
    assert "CONTRADICTS" in get_relationship_badge(EvidenceRelationship.CONTRADICTS)
    assert "CONTEXTUALIZES" in get_relationship_badge(EvidenceRelationship.CONTEXTUALIZES)


def test_export_newsroom_result_markdown():
    """Verify Markdown export contains all key sections and hyperlinks."""
    res = sample_result()
    md = export_newsroom_result_markdown(res)

    assert "# AI Newsroom Editorial Report" in md
    assert "Executive Summary" in md
    assert "Fact-Checked Claims" in md
    assert "Jester Satirical Adaptation" in md
    assert "Junior Research Dispatches" in md
    assert "[Official Gazette Notice](https://egazette.gov.in/notice/1)" in md
    assert "CLM-SKEP-001" in md


def test_export_newsroom_result_markdown_with_video_script():
    """Verify Markdown export incorporates Video Production Script when available."""
    res = sample_result()
    res.video_script = JesterVideoScript(
        title="Weed Law Fiction",
        hook="Did Parliament legalize weed?",
        target_duration=12.0,
        scenes=[
            VideoScene(
                scene_id="SCENE-001",
                speaker=VideoSpeaker.SENIOR,
                target_duration=6.0,
                claim_ids=["CLM-SKEP-001"],
                dialogue="No such legalization bill was introduced or passed in Parliament.",
                visual="Statute book graphic.",
            ),
            VideoScene(
                scene_id="SCENE-002",
                speaker=VideoSpeaker.JESTER,
                target_duration=6.0,
                claim_ids=[],
                dialogue="Chai stalls return to normal tea service!",
                visual="Sad teapot animation.",
            ),
        ],
    )
    md = export_newsroom_result_markdown(res)
    assert "## Jester Video Production Script" in md
    assert "Weed Law Fiction" in md
    assert "CLM-SKEP-001" in md
    assert "SCENE-001" in md
    assert "Sad teapot animation." in md
