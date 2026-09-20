"""Dry run experiment on RBI's open-market bond sales (OMO).

Topic:
"Why is the RBI conducting a ₹1 trillion open-market sale of government bonds in September 2026,
and what does it mean for liquidity, bond yields, inflation and the rupee?"

Pipeline execution:
  HumanEditorialInput
         ↓
  3 Junior CrewAI agents (NEWS, CONTEXT, SKEPTICAL)
         ↓
  Senior Journalist (Reconciliation, conflict analysis, verdict assignment)
         ↓
  Jester (Satirical breakdown preserving facts, yields, liquidity metrics, and disputes)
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


def run_rbi_experiment():
    print("\n" + "=" * 90)
    print("AI NEWSROOM - DRY RUN: RBI ₹1 TRILLION OPEN-MARKET BOND SALES (OMO)")
    print("=" * 90 + "\n")

    topic = "RBI open market sale of government bonds OMO liquidity bond yields inflation rupee"
    direction = (
        "Investigate the mechanics and motives behind the RBI conducting open-market operations (OMO) sales "
        "of government securities totaling approximately ₹1 trillion. Analyze the specific transmission channels: "
        "draining systemic surplus liquidity, impacts on benchmark 10-year sovereign bond yields, inflation control, "
        "and foreign exchange defense/stabilization of the Indian rupee against the US dollar."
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
    # STAGE 1: 3 JUNIORS WITH SPECIALIZED ROLES
    # -------------------------------------------------------------
    for role in roles:
        agent = create_junior_agent(role)
        print(f"\n" + "-" * 80)
        print(f"RUNNING JUNIOR AGENT: {agent.role} ({role.value})")
        print("-" * 80)

        report = research_service.conduct_research(role=role, topic=topic, editorial_direction=direction)

        task = Task(
            description=(
                f"You are the {agent.role}.\n"
                f"Topic: '{topic}'\n"
                f"Editorial Direction: '{direction}'\n\n"
                f"Raw search data collected:\n"
                f"{report.model_dump_json(indent=2)}\n\n"
                f"Your Role-Specific Mandate:\n"
                f"- If Breaking News: Focus on official RBI OMO sale auction notices, quantum (₹1 trillion / ₹100,000 crore), yield movements, and direct banking liquidity deficit/surplus figures.\n"
                f"- If Context: Focus on monetary policy history, why central banks use OMO vs repo rates, historical OMO interventions, and structural macroeconomic dynamics.\n"
                f"- If Skeptical: Focus on unintended consequences: crowding out corporate credit, spiking government borrowing costs, bond market volatility, and whether rupee defense via liquidity tightening hurts domestic growth.\n\n"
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
                print(f"      Source: {c.evidence[0].source.publisher} ({c.evidence[0].source.url})")
                print(f"      Relationship: {c.evidence[0].relationship.value}")
        print(f"  Unresolved Questions: {p_rep.unresolved_questions}")

    # -------------------------------------------------------------
    # STAGE 2: SENIOR RECONCILIATION & FACT-CHECKING
    # -------------------------------------------------------------
    print("\n" + "=" * 90)
    print("STAGE 2: SENIOR JOURNALIST RECONCILIATION & MACRO ANALYSIS")
    print("=" * 90)

    senior_agent = create_senior_agent()
    junior_reports_json = json.dumps([r.model_dump(mode="json") for r in junior_reports], indent=2)

    senior_task = Task(
        description=(
            f"You are the Senior Investigative Editor & Chief Financial Journalist.\n"
            f"Review the 3 Junior reports analyzing the RBI's OMO bond sales:\n\n"
            f"{junior_reports_json}\n\n"
            f"Your responsibilities:\n"
            f"1. Cross-examine the 3 reports across the 4 key dimensions: Systemic Liquidity, Bond Yields, Inflation, and the Rupee exchange rate.\n"
            f"2. Reconcile tensions between the central bank's inflation/rupee goals and the skeptical concerns (credit squeeze, borrowing costs for Indian Inc).\n"
            f"3. Classify claims: VERIFIED, PROBABLE, DISPUTED, or UNSUPPORTED.\n"
            f"4. Write an authoritative financial analysis and list remaining unanswered questions."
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

    print(f"\nSynthesized Article:\n{senior_report.final_article}\n")
    print(f"Remaining Open Questions:\n{senior_report.unresolved_questions}")

    # -------------------------------------------------------------
    # STAGE 3: JESTER SATIRICAL REPORT
    # -------------------------------------------------------------
    print("\n" + "=" * 90)
    print("STAGE 3: JESTER SATIRICAL REPORT")
    print("=" * 90)

    jester_agent = create_jester_agent()
    senior_json = senior_report.model_dump_json(indent=2)

    jester_task = Task(
        description=(
            f"You are the Satirical Newsroom Commentator.\n"
            f"Transform this finalized Senior Journalist macroeconomic report into sharp, hilarious satire about the RBI's bond sale:\n\n"
            f"{senior_json}\n\n"
            f"Rules:\n"
            f"- Roast financial jargon, bond traders staring at Bloomberg terminals, central bank 'liquidity vacuums', the rupee's rollercoaster, and inflation headaches.\n"
            f"- STRICTLY preserve all economic mechanisms, numbers, and uncertainties from the Senior report.\n"
            f"- Make the macroeconomic tug-of-war entertaining without falsifying the underlying facts!"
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

    print("\n" + "=" * 90)
    print("DRY RUN EXPERIMENT COMPLETED SUCCESSFULLY")
    print("=" * 90 + "\n")


if __name__ == "__main__":
    run_rbi_experiment()
