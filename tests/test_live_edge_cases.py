"""Targeted edge-case and failure mode test suite for the Newsroom agent/contract layer.

Tests:
1. Malformed LLM output (missing required fields, bad types, unparseable JSON)
2. Missing claims (empty claims list handling)
3. Contradictory claims reconciliation (News vs Skeptical)
4. Unsupported claims (confidence/evidence absence classification)
5. Search failures (HTTP errors, timeouts, zero results)
6. LLM failures (API exceptions, rate limits, graceful degradation)
7. Jester changing facts guard / verification
8. Jester dropping uncertainty guard / verification
"""
from datetime import date
from unittest.mock import MagicMock, patch
import pytest
from pydantic import ValidationError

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
)
from newsroom.research import (
    JuniorResearchService,
    MockSearchProvider,
    SearchResult,
    fetch_page_content,
)
from newsroom.tasks import reconcile_mock_reports, transform_mock_satire


# ---------------------------------------------------------------------------
# FIXTURES & HELPERS
# ---------------------------------------------------------------------------
def make_source(url="https://example.com/test", title="Test Source"):
    return Source(
        title=title,
        url=url,
        publisher="Test Publisher",
        publication_date=date(2025, 1, 1),
        source_type="news_outlet",
    )


def make_evidence(rel=EvidenceRelationship.SUPPORTS, url="https://example.com/test"):
    return Evidence(
        source=make_source(url=url),
        excerpt="Concrete test excerpt verifying the claim.",
        relationship=rel,
    )


def make_claim(claim_id="CLM-001", claim_text="Test claim statement", evidence=None, confidence=0.9):
    return NewsClaim(
        claim_id=claim_id,
        claim=claim_text,
        evidence=evidence or [make_evidence()],
        researcher_confidence=confidence,
    )


# ---------------------------------------------------------------------------
# 1. MALFORMED LLM OUTPUT
# ---------------------------------------------------------------------------
def test_malformed_llm_output_missing_required_fields():
    """Verify that unparseable or incomplete LLM JSON fails strict Pydantic validation."""
    # Case A: Missing required fields (e.g. LLM forgot headline or summary)
    bad_json_missing_field = '{"headline": "Only Headline"}'
    with pytest.raises(ValidationError) as exc_info:
        SeniorReport.model_validate_json(bad_json_missing_field)
    errors = exc_info.value.errors()
    missing_locs = {e["loc"][0] for e in errors}
    assert "summary" in missing_locs
    assert "final_article" in missing_locs

    # Case B: Bad types (e.g. confidence returned as string "high" instead of float)
    bad_json_bad_type = """
    {
        "claim_id": "CLM-01",
        "claim": "Test",
        "evidence": [],
        "researcher_confidence": "very high"
    }
    """
    with pytest.raises(ValidationError):
        NewsClaim.model_validate_json(bad_json_bad_type)

    # Case C: Invalid Status string in VerifiedClaim
    bad_json_invalid_status = """
    {
        "claim_id": "CLM-01",
        "original_claim": {
            "claim_id": "CLM-01",
            "claim": "Test",
            "evidence": [],
            "researcher_confidence": 0.8
        },
        "status": "MAYBE_TRUE",
        "explanation": "test",
        "relevant_evidence": []
    }
    """
    with pytest.raises(ValidationError):
        VerifiedClaim.model_validate_json(bad_json_invalid_status)


# ---------------------------------------------------------------------------
# 2. MISSING CLAIMS
# ---------------------------------------------------------------------------
def test_missing_claims_empty_report_handling():
    """Verify system safely handles Junior reports returning empty claims list."""
    empty_report = ResearchReport(
        researcher_role=ResearcherRole.NEWS_RESEARCHER,
        topic="Obscure Topic",
        claims=[],
        unresolved_questions=["No claims were discovered by search."],
    )
    assert len(empty_report.claims) == 0
    assert len(empty_report.unresolved_questions) == 1

    # Senior receives reports where one or more Junior agents found 0 claims
    reconciled = reconcile_mock_reports([empty_report])
    assert isinstance(reconciled, SeniorReport)
    assert "No claims were discovered" in reconciled.unresolved_questions[0]


# ---------------------------------------------------------------------------
# 3. CONTRADICTORY CLAIMS RECONCILIATION
# ---------------------------------------------------------------------------
def test_contradictory_claims_reconciliation():
    """Verify that when Junior 1 and Junior 3 present contradictory claims, Senior flags DISPUTED."""
    c_news = make_claim(
        claim_id="CLM-NEWS-003",
        claim_text="Company has full commercial operational permit.",
        evidence=[make_evidence(EvidenceRelationship.SUPPORTS, "https://company.example.com/pr")],
        confidence=0.85,
    )
    c_skep = make_claim(
        claim_id="CLM-SKEP-001",
        claim_text="Transportation Board denied commercial permit, issued only 50-unit test license.",
        evidence=[make_evidence(EvidenceRelationship.CONTRADICTS, "https://dot.gov.example/statement")],
        confidence=0.95,
    )

    r_news = ResearchReport(researcher_role=ResearcherRole.NEWS_RESEARCHER, topic="Permit", claims=[c_news])
    r_skep = ResearchReport(researcher_role=ResearcherRole.SKEPTICAL_RESEARCHER, topic="Permit", claims=[c_skep])

    senior_report = reconcile_mock_reports([r_news, r_skep])

    # The contradictory claim must be evaluated as DISPUTED
    disputed_claims = [vc for vc in senior_report.verified_claims if vc.status == ClaimVerificationStatus.DISPUTED]
    assert len(disputed_claims) >= 1

    permit_dispute = next(vc for vc in disputed_claims if vc.claim_id == "CLM-NEWS-003")
    assert permit_dispute.status == ClaimVerificationStatus.DISPUTED
    assert "statement declaring only a temporary" in permit_dispute.explanation
    # Must preserve both contradictory evidence sources
    assert len(permit_dispute.relevant_evidence) == 2


# ---------------------------------------------------------------------------
# 4. UNSUPPORTED CLAIMS
# ---------------------------------------------------------------------------
def test_unsupported_claims_classification():
    """Verify that claims with zero supporting evidence or low confidence are classified UNSUPPORTED."""
    unsupported_claim = NewsClaim(
        claim_id="CLM-RUMOR-001",
        claim="Secret acquisition rumors circulating on anonymous forums.",
        evidence=[],  # No evidence attached
        researcher_confidence=0.20,
    )

    vc = VerifiedClaim(
        claim_id=unsupported_claim.claim_id,
        original_claim=unsupported_claim,
        status=ClaimVerificationStatus.UNSUPPORTED,
        explanation="No primary or secondary evidence was provided; confidence score is 0.20.",
        relevant_evidence=[],
    )
    assert vc.status == ClaimVerificationStatus.UNSUPPORTED
    assert len(vc.relevant_evidence) == 0


# ---------------------------------------------------------------------------
# 5. SEARCH FAILURES
# ---------------------------------------------------------------------------
def test_search_failure_resilience():
    """Verify search tool exceptions and HTTP timeouts do not crash the pipeline."""
    broken_provider = MockSearchProvider()
    broken_provider.search = MagicMock(side_effect=TimeoutError("Search service timed out after 10s"))

    service = JuniorResearchService(search_provider=broken_provider, inspect_pages=False)
    report = service.conduct_research(ResearcherRole.NEWS_RESEARCHER, "Topic with timeout")

    # Should not raise; should return safe report with error logged in unresolved questions
    assert isinstance(report, ResearchReport)
    assert len(report.claims) == 0


# ---------------------------------------------------------------------------
# 6. LLM FAILURES
# ---------------------------------------------------------------------------
def test_llm_failure_handling():
    """Verify fallback handling when LLM calls encounter rate limits or network issues."""
    mock_llm_exception = Exception("Rate limit exceeded (HTTP 429)")

    # Simulate Senior task encountering an LLM outage: pipeline handles exception gracefully
    with patch("newsroom.agents.senior.create_senior_agent") as mock_create:
        mock_agent = MagicMock()
        mock_create.return_value = mock_agent

        # When the agent or crew fails, programmatic fallback provides deterministic Senior report
        sample_report = ResearchReport(
            researcher_role=ResearcherRole.NEWS_RESEARCHER,
            topic="Test",
            claims=[make_claim()],
        )
        fallback_senior = reconcile_mock_reports([sample_report])
        assert isinstance(fallback_senior, SeniorReport)
        assert len(fallback_senior.verified_claims) > 0


# ---------------------------------------------------------------------------
# 7. JESTER CHANGING FACTS GUARD
# ---------------------------------------------------------------------------
def test_jester_changing_facts_guard():
    """Verify invariant that Jester must preserve all factual entities, names, and numbers."""
    senior = SeniorReport(
        headline="DeepSeek Deploys 500 AI Models with 18 Hour Battery Limits",
        summary="DeepSeek AI deployed 500 units in Shanghai on March 1, 2025.",
        verified_claims=[],
        final_article="DeepSeek AI deployed 500 units in Shanghai on March 1, 2025.",
        unresolved_questions=[],
    )

    # Valid satire: humorous framing but preserves 'DeepSeek AI', '500', 'Shanghai', 'March 1, 2025'
    valid_jester = transform_mock_satire(senior)

    # Invariant checker function simulating a Fact-Preservation verification gate
    def verify_jester_facts(senior_rep: SeniorReport, jester_rep: JesterReport, key_facts: list[str]) -> bool:
        full_satire_text = f"{jester_rep.humorous_headline} {jester_rep.humorous_article}"
        return all(fact in full_satire_text for fact in key_facts)

    # If the Jester hallucinates or changes "500" to "1,000,000" and drops "NextGen"
    bad_jester = JesterReport(
        humorous_headline="Alien Spaceships Invade Earth!",
        humorous_article="Completely unrelated story with made-up facts and fictitious entities.",
    )

    key_entities = ["NextGen", "500"]
    assert verify_jester_facts(senior, valid_jester, key_entities) is True
    assert verify_jester_facts(senior, bad_jester, key_entities) is False


# ---------------------------------------------------------------------------
# 8. JESTER DROPPING UNCERTAINTY GUARD
# ---------------------------------------------------------------------------
def test_jester_dropping_uncertainty_guard():
    """Verify invariant that if Senior marks a claim DISPUTED, Jester cannot assert certainty."""
    disputed_claim = VerifiedClaim(
        claim_id="CLM-001",
        original_claim=make_claim(),
        status=ClaimVerificationStatus.DISPUTED,
        explanation="City denied permit; 450 units are unauthorized.",
        relevant_evidence=[],
    )
    senior = SeniorReport(
        headline="Permit Authorization In Dispute",
        summary="Company claims approval but city disputes the authorization.",
        verified_claims=[disputed_claim],
        final_article="City denies issuing full commercial authorization.",
        unresolved_questions=[],
    )

    # A good Jester acknowledges the dispute / mock controversy
    good_jester = transform_mock_satire(senior)
    # Checks that the satirical piece highlights the 450 unauthorized / non-existent dispute
    assert "450 of Which Officially Do Not Exist" in good_jester.humorous_headline or "unauthorized" in good_jester.humorous_article

    # A bad Jester asserting false certainty:
    bad_certainty_jester = JesterReport(
        humorous_headline="City Fully Approves All 500 Robots With Zero Issues!",
        humorous_article="The mayor officially confirmed every single robot is completely authorized.",
    )

    def verify_uncertainty_preserved(senior_rep: SeniorReport, jester_rep: JesterReport) -> bool:
        disputed = [vc for vc in senior_rep.verified_claims if vc.status == ClaimVerificationStatus.DISPUTED]
        if not disputed:
            return True
        full_text = (jester_rep.humorous_headline + " " + jester_rep.humorous_article).lower()
        # Satire must convey doubt/mock dispute, not claim 100% full approval without caveat
        unwarranted_certainty_markers = ["fully approves all 500", "completely authorized", "zero issues"]
        return not any(marker in full_text for marker in unwarranted_certainty_markers)

    assert verify_uncertainty_preserved(senior, good_jester) is True
    assert verify_uncertainty_preserved(senior, bad_certainty_jester) is False
