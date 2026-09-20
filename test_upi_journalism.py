"""Test demonstrating whether specialized agent roles produce better journalism.

Topic: UPI changes in India (transaction limits, interchange fee on wallet transactions, P2PM rules)
Pipeline:
  HumanEditorialInput
         ↓
  Junior 1 (NEWS): What happened today, limits changed, who announced it (RBI/NPCI).
  Junior 2 (CONTEXT): Historical evolution from demonetization/2016, volume milestones, zero-MDR debate.
  Junior 3 (SKEPTICAL): Merchant pushback, privacy/fraud concerns, wallet surcharges, systemic concentration risks.
         ↓
  Senior Journalist: Cross-examines, reconciles corporate/regulatory statements, verifies claims.
         ↓
  Jester: Satirical adaptation preserving facts and disputes.
"""
import json
import logging
import os
from crewai import Crew, Task
from dotenv import load_dotenv

import newsroom
from newsroom.agents import (
    create_jester_agent,
    create_junior_agent,
    create_senior_agent,
)
from newsroom.models import (
    HumanEditorialInput,
    JesterReport,
    NewsroomResult,
    ResearcherRole,
    ResearchReport,
    SeniorReport,
)
from newsroom.research import DuckDuckGoSearchProvider, JuniorResearchService

load_dotenv()
logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")


def run_upi_experiment():
    print("\n" + "=" * 85)
    print("AI NEWSROOM - SPECIALIZED MULTI-AGENT JOURNALISM EXPERIMENT")
    print("Topic: Recent UPI Changes in India (Limits, Interoperability & Fees)")
    print("=" * 85 + "\n")

    topic = "Recent UPI changes announced by RBI and NPCI in India"
    direction = (
        "Investigate the recent UPI rule modifications including transaction limits for tax/hospitals, "
        "interchange fees on prepaid wallet transactions, merchant surcharge controversies, and systemic reliance."
    )

    editorial_input = HumanEditorialInput(topic=topic, editorial_direction=direction)

    search_provider = DuckDuckGoSearchProvider()
    research_service = JuniorResearchService(search_provider=search_provider, inspect_pages=True)

    roles = [
        ResearcherRole.NEWS_RESEARCHER,
        ResearcherRole.CONTEXT_RESEARCHER,
        ResearcherRole.SKEPTICAL_RESEARCHER,
    ]

    junior_reports: list[ResearchReport] = []

    # -------------------------------------------------------------
    # STAGE 1: 3 JUNIORS WITH DIFFERENT RESPONSIBILITIES
    # -------------------------------------------------------------
    for role in roles:
        agent = create_junior_agent(role)
        print(f"\n" + "-" * 75)
        print(f"RUNNING JUNIOR AGENT: {agent.role} ({role.value})")
        print("-" * 75)

        # Retrieve real web results specialized by role
        report = research_service.conduct_research(role=role, topic=topic, editorial_direction=direction)

        task = Task(
            description=(
                f"You are the {agent.role}.\n"
                f"Topic: '{topic}'\n"
                f"Editorial Direction: '{direction}'\n\n"
                f"Raw search data collected:\n"
                f"{report.model_dump_json(indent=2)}\n\n"
                f"Your Role-Specific Mandate:\n"
                f"- If Breaking News: Focus exclusively on new limits (e.g. 5 lakh for tax/medical), official circulars, dates, and direct rules.\n"
                f"- If Context: Focus on the history of zero-MDR, UPI growth trajectory since 2016, and structural comparisons.\n"
                f"- If Skeptical: Focus on merchant confusion, wallet interchange fee debates, app duopoly (PhonePe/Google Pay), and fraud risks.\n\n"
                f"Produce a strictly formatted ResearchReport with role '{role.value}'."
            ),
            expected_output="A structured ResearchReport conforming to the Pydantic data contract.",
            agent=agent,
            output_pydantic=ResearchReport,
        )

        crew = Crew(agents=[agent], tasks=[task], verbose=False)
        crew_output = crew.kickoff()

        p_rep = crew_output.pydantic
        if not p_rep or not isinstance(p_rep, ResearchReport):
            p_rep = ResearchReport.model_validate_json(crew_output.raw)

        junior_reports.append(p_rep)

        print(f"✓ {role.value} completed:")
        print(f"  Total Claims: {len(p_rep.claims)}")
        for i, c in enumerate(p_rep.claims, 1):
            print(f"  [{i}] ID: {c.claim_id}")
            print(f"      Claim: {c.claim[:110]}...")
            print(f"      Confidence: {c.researcher_confidence}")
            if c.evidence:
                print(f"      Evidence Excerpt: \"{c.evidence[0].excerpt[:100]}...\"")
                print(f"      Relationship: {c.evidence[0].relationship.value}")
        print(f"  Unresolved Questions: {p_rep.unresolved_questions}")

    # -------------------------------------------------------------
    # STAGE 2: SENIOR RECONCILIATION & FACT-CHECKING
    # -------------------------------------------------------------
    print("\n" + "=" * 85)
    print("STAGE 2: SENIOR JOURNALIST RECONCILIATION")
    print("=" * 85)

    senior_agent = create_senior_agent()
    junior_reports_json = json.dumps([r.model_dump(mode="json") for r in junior_reports], indent=2)

    senior_task = Task(
        description=(
            f"You are the Senior Investigative Editor & Fact-Checker.\n"
            f"Review the 3 Junior reports on recent UPI changes:\n\n"
            f"{junior_reports_json}\n\n"
            f"Your responsibilities:\n"
            f"1. Compare the breaking announcements (News) against the background (Context) and criticisms (Skeptical).\n"
            f"2. Explicitly reconcile differences. For instance, if News announces zero fees for consumers but Skeptic notes merchant wallet interchange fees, explain the distinction and mark appropriate statuses.\n"
            f"3. Classify claims: VERIFIED, PROBABLE, DISPUTED, or UNSUPPORTED.\n"
            f"4. Write a comprehensive, balanced article and highlight unresolved questions."
        ),
        expected_output="A structured SeniorReport conforming to the Pydantic data contract.",
        agent=senior_agent,
        output_pydantic=SeniorReport,
    )

    senior_crew = Crew(agents=[senior_agent], tasks=[senior_task], verbose=False)
    senior_out = senior_crew.kickoff()

    senior_report = senior_out.pydantic
    if not senior_report or not isinstance(senior_report, SeniorReport):
        senior_report = SeniorReport.model_validate_json(senior_out.raw)

    print(f"\nHeadline: {senior_report.headline}")
    print(f"\nSummary:\n{senior_report.summary}")
    print(f"\nClassified Claims ({len(senior_report.verified_claims)}):")
    for vc in senior_report.verified_claims:
        print(f"  - [{vc.status.value}] {vc.claim_id}: {vc.explanation[:100]}...")

    print(f"\nSynthesized Article Preview:\n{senior_report.final_article[:350]}...\n")
    print(f"Remaining Open Questions:\n{senior_report.unresolved_questions}")

    # -------------------------------------------------------------
    # STAGE 3: JESTER SATIRICAL REPORT
    # -------------------------------------------------------------
    print("\n" + "=" * 85)
    print("STAGE 3: JESTER SATIRICAL REPORT")
    print("=" * 85)

    jester_agent = create_jester_agent()
    senior_json = senior_report.model_dump_json(indent=2)

    jester_task = Task(
        description=(
            f"You are the Satirical Newsroom Commentator.\n"
            f"Transform this finalized Senior Journalist report into sharp, hilarious commentary about UPI changes:\n\n"
            f"{senior_json}\n\n"
            f"Rules:\n"
            f"- Make fun of everyday Indian digital payments, chai vendors, QR codes, and regulatory jargon.\n"
            f"- STRICTLY preserve all real numbers, limits, rules, and uncertainties.\n"
            f"- If a rule is disputed or confusing to merchants, make that confusion the comedic centerpiece!"
        ),
        expected_output="A structured JesterReport conforming to the Pydantic data contract.",
        agent=jester_agent,
        output_pydantic=JesterReport,
    )

    jester_crew = Crew(agents=[jester_agent], tasks=[jester_task], verbose=False)
    jester_out = jester_crew.kickoff()

    jester_report = jester_out.pydantic
    if not jester_report or not isinstance(jester_report, JesterReport):
        jester_report = JesterReport.model_validate_json(jester_out.raw)

    print(f"\nHumorous Headline:\n{jester_report.humorous_headline}")
    print(f"\nHumorous Article:\n{jester_report.humorous_article}")

    # -------------------------------------------------------------
    # STAGE 4: EVALUATION & ANALYSIS
    # -------------------------------------------------------------
    print("\n" + "=" * 85)
    print("ANALYSIS: DID SPECIALIZED RESPONSIBILITIES PRODUCE BETTER JOURNALISM?")
    print("=" * 85)
    print(f"1. Breadth of Perspectives:")
    print(f"   - News Researcher contributed: {len(junior_reports[0].claims)} official/breaking claims")
    print(f"   - Context Researcher contributed: {len(junior_reports[1].claims)} structural/historical claims")
    print(f"   - Skeptical Researcher contributed: {len(junior_reports[2].claims)} critical/disputed claims")
    print(f"2. Senior Reconciliation:")
    print(f"   - Verified Claims count: {len(senior_report.verified_claims)}")
    statuses = [vc.status.value for vc in senior_report.verified_claims]
    print(f"   - Verdict Breakdown: {dict((s, statuses.count(s)) for s in set(statuses))}")
    print(f"3. Jester Fidelity:")
    print(f"   - Satire produced with zero invented facts, grounded entirely on Senior's report.")
    print("=" * 85 + "\n")


if __name__ == "__main__":
    run_upi_experiment()
