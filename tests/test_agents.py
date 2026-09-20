import pytest
from newsroom.agents import (
    create_jester_agent,
    create_junior_agent,
    create_senior_agent,
)
from newsroom.flows import NewsroomFlow
from newsroom.models import (
    ClaimVerificationStatus,
    HumanEditorialInput,
    JesterReport,
    NewsroomResult,
    ResearcherRole,
    ResearchReport,
    SeniorReport,
)
from newsroom.research import get_mock_research
from newsroom.tasks import (
    create_jester_satire_task,
    create_junior_research_task,
    create_senior_editorial_task,
    reconcile_mock_reports,
    transform_mock_satire,
)


def test_three_junior_roles_exist_and_are_distinct():
    """Verify the 3 Junior roles exist and have distinct configurations."""
    news_agent = create_junior_agent(ResearcherRole.NEWS_RESEARCHER)
    context_agent = create_junior_agent(ResearcherRole.CONTEXT_RESEARCHER)
    skeptical_agent = create_junior_agent(ResearcherRole.SKEPTICAL_RESEARCHER)

    # Roles and goals should be distinct
    assert news_agent.role != context_agent.role
    assert context_agent.role != skeptical_agent.role
    assert "Breaking News" in news_agent.role
    assert "Context" in context_agent.role
    assert "Skeptical" in skeptical_agent.role


def test_junior_outputs_conform_to_research_report():
    """Verify mock research outputs conform strictly to ResearchReport schema."""
    topic = "NextGen Robotics announces autonomous delivery robot fleet"

    for role in [
        ResearcherRole.NEWS_RESEARCHER,
        ResearcherRole.CONTEXT_RESEARCHER,
        ResearcherRole.SKEPTICAL_RESEARCHER,
    ]:
        report = get_mock_research(role, topic)
        assert isinstance(report, ResearchReport)
        assert report.researcher_role == role
        assert report.topic == topic
        assert len(report.claims) > 0
        assert all(len(c.evidence) > 0 for c in report.claims)
        assert all(0.0 <= c.researcher_confidence <= 1.0 for c in report.claims)


def test_mock_research_demonstrates_cross_claim_contradictions():
    """Verify the mock data demonstrates cross-agent conflicts to test reconciliation."""
    topic = "NextGen Robotics"
    news_report = get_mock_research(ResearcherRole.NEWS_RESEARCHER, topic)
    skep_report = get_mock_research(ResearcherRole.SKEPTICAL_RESEARCHER, topic)

    # News claims municipal authorization was granted
    permit_claims = [c for c in news_report.claims if "authorization" in c.claim.lower()]
    assert len(permit_claims) == 1

    # Skeptical claims authorization is only 50 test units
    skep_permit = [c for c in skep_report.claims if "NOT have full commercial authorization" in c.claim]
    assert len(skep_permit) == 1


def test_senior_receives_all_three_reports_and_reconciles():
    """Verify Senior receives all 3 reports, resolves conflicts, and outputs SeniorReport."""
    topic = "NextGen Robotics announces autonomous delivery robot fleet"
    r1 = get_mock_research(ResearcherRole.NEWS_RESEARCHER, topic)
    r2 = get_mock_research(ResearcherRole.CONTEXT_RESEARCHER, topic)
    r3 = get_mock_research(ResearcherRole.SKEPTICAL_RESEARCHER, topic)

    senior_agent = create_senior_agent()
    assert "Senior" in senior_agent.role

    senior_report = reconcile_mock_reports([r1, r2, r3])
    assert isinstance(senior_report, SeniorReport)
    assert len(senior_report.verified_claims) >= 3

    statuses = {vc.status for vc in senior_report.verified_claims}
    # Reconciliation should yield both VERIFIED (undisputed) and DISPUTED (permit/battery)
    assert ClaimVerificationStatus.VERIFIED in statuses
    assert ClaimVerificationStatus.DISPUTED in statuses

    # Disputed permit claim should preserve both evidence sets
    disputed_permit = next(
        vc for vc in senior_report.verified_claims if vc.claim_id == "CLM-NEWS-003"
    )
    assert disputed_permit.status == ClaimVerificationStatus.DISPUTED
    assert any("NextGen" in ev.source.publisher for ev in disputed_permit.relevant_evidence)
    assert any("Department of Transportation" in ev.source.publisher for ev in disputed_permit.relevant_evidence)


def test_jester_receives_senior_report_and_produces_jester_report():
    """Verify Jester receives the SeniorReport and outputs JesterReport preserving facts."""
    topic = "NextGen Robotics announces autonomous delivery robot fleet"
    r1 = get_mock_research(ResearcherRole.NEWS_RESEARCHER, topic)
    r2 = get_mock_research(ResearcherRole.CONTEXT_RESEARCHER, topic)
    r3 = get_mock_research(ResearcherRole.SKEPTICAL_RESEARCHER, topic)
    senior_report = reconcile_mock_reports([r1, r2, r3])

    jester_agent = create_jester_agent()
    assert "Satirical" in jester_agent.role

    jester_report = transform_mock_satire(senior_report)
    assert isinstance(jester_report, JesterReport)
    assert len(jester_report.humorous_headline) > 0
    assert len(jester_report.humorous_article) > 0

    # Key facts/entities preserved in humor
    assert "NextGen" in jester_report.humorous_article
    assert "500" in jester_report.humorous_headline or "500" in jester_report.humorous_article
    assert "50" in jester_report.humorous_article


def test_overall_flow_produces_newsroom_result():
    """Verify that NewsroomFlow orchestrates the complete workflow and produces NewsroomResult."""
    human_in = HumanEditorialInput(
        topic="NextGen Robotics announces autonomous delivery robot fleet",
        editorial_direction="Scrutinize safety records, municipal permits, and technical battery claims.",
    )

    flow = NewsroomFlow(human_input=human_in)
    result = flow.kickoff()

    assert isinstance(result, NewsroomResult)
    assert result.human_input == human_in
    assert len(result.junior_reports) == 3
    assert result.senior_report is not None
    assert result.jester_report is not None

    # Check that the 3 junior roles are represented
    roles = {r.researcher_role for r in result.junior_reports}
    assert roles == {
        ResearcherRole.NEWS_RESEARCHER,
        ResearcherRole.CONTEXT_RESEARCHER,
        ResearcherRole.SKEPTICAL_RESEARCHER,
    }

    # Verify flow state was preserved
    assert flow.state.result == result
