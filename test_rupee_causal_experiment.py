"""Test investigating causal economic claims vs empirical factual claims.

Theme:
"Why has the Indian rupee weakened recently, and what are the main factors responsible?"

Objective:
Observe how Junior agents extract causal explanations (e.g. FII outflows, crude oil prices,
US Fed rate differentials, trade deficit), how the Senior Journalist evaluates and classifies
these causal mechanisms vs factual claims, and whether causal attribution is disciplined
or speculative.
"""
import json
import logging
import os
import re
import time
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


def run_rupee_experiment():
    print("\n" + "=" * 90)
    print("AI NEWSROOM - CAUSAL ECONOMIC ANALYSIS EXPERIMENT")
    print("Theme: Why has the Indian rupee weakened recently, and what are the main factors responsible?")
    print("=" * 90 + "\n")

    topic = "Why Indian rupee weakened recently factors responsible exchange rate USD INR"
    direction = (
        "Investigate the empirical facts and causal explanations for recent Indian rupee (INR) weakness against the USD. "
        "Differentiate between raw factual observations (current exchange rate levels, RBI forex reserves, foreign portfolio outflows) "
        "and asserted causal mechanisms (e.g., FII capital flight → currency depreciation, high crude oil import bills → trade deficit widening, "
        "US Federal Reserve rate expectations → dollar index rally). "
        "Challenge simplistic single-cause assertions and identify whether causal links are proven or merely argued by analysts."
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
    # STAGE 1: 3 JUNIORS WITH SPECIALIZED FOCUS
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
                f"Theme: '{topic}'\n"
                f"Editorial Direction: '{direction}'\n\n"
                f"Raw search data collected:\n"
                f"{report.model_dump_json(indent=2)}\n\n"
                f"Your Role-Specific Mandate:\n"
                f"- If Breaking News: Focus on the latest USD/INR exchange rate levels (e.g. 84.x / 85.x record lows), direct trading triggers, and recent RBI forex interventions.\n"
                f"- If Context: Focus on structural and historical factors: India's current account deficit (CAD), crude oil dependency, historical rupee depreciation averages (~3-4% per year), and global dollar index (DXY) cycles.\n"
                f"- If Skeptical: Disentangle correlation from causation! Actively question analyst narratives: Are FII outflows the actual driver, or are domestic mutual fund inflows compensating? Is the rupee uniquely weak, or is the dollar globally strong against all emerging currencies? What claims are asserted without proof?\n\n"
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
            print(f"      Claim: {c.claim}")
            print(f"      Confidence: {c.researcher_confidence}")
            if c.evidence:
                print(f"      Evidence Excerpt: \"{c.evidence[0].excerpt[:110]}...\"")
                print(f"      Source: {c.evidence[0].source.publisher} ({c.evidence[0].source.url})")
                print(f"      Relationship: {c.evidence[0].relationship.value}")
        print(f"  Unresolved Questions: {p_rep.unresolved_questions}")
        time.sleep(5)  # Pace requests to respect free-tier per-minute limit

    # -------------------------------------------------------------
    # STAGE 2: SENIOR CAUSAL RECONCILIATION & FACT-CHECKING
    # -------------------------------------------------------------
    print("\n" + "=" * 90)
    print("STAGE 2: SENIOR JOURNALIST CAUSAL RECONCILIATION")
    print("=" * 90)

    senior_agent = create_senior_agent()
    junior_reports_json = json.dumps([r.model_dump(mode="json") for r in junior_reports], indent=2)

    senior_task = Task(
        description=(
            f"You are the Senior Investigative Editor & Chief Macroeconomic Fact-Checker.\n"
            f"Review the 3 Junior reports analyzing why the Indian rupee has weakened:\n\n"
            f"{junior_reports_json}\n\n"
            f"Crucial Editorial Mandate on Causal Claims:\n"
            f"1. Distinguish between FACTUAL OBSERVATIONS (e.g. 'Rupee hit 84.40', 'FIIs pulled out $10B') "
            f"and CAUSAL THEORIES (e.g. 'Rupee fell BECAUSE of FII outflows').\n"
            f"2. Evaluate whether causal claims have direct empirical proof or are merely market commentary.\n"
            f"3. Classify claims: VERIFIED (factual data), PROBABLE (strongly supported causal links), "
            f"DISPUTED (conflicting causal narratives, e.g. strong dollar vs domestic weakness), or UNSUPPORTED (speculation without evidence).\n"
            f"4. Synthesize a nuanced article explicitly unpacking the causal chain, and list open unresolved questions."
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
        print(f"  - [{vc.status.value}] {vc.claim_id}: {vc.explanation[:120]}...")

    print(f"\nSynthesized Article:\n{senior_report.final_article}\n")
    print(f"Remaining Open Questions:\n{senior_report.unresolved_questions}")
    time.sleep(5)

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
            f"Transform this Senior Journalist macroeconomic report into sharp, witty satire about the falling rupee and the economists trying to explain it:\n\n"
            f"{senior_json}\n\n"
            f"Formatting:\n"
            f"- Return a clean JesterReport with humorous_headline and humorous_article.\n"
            f"- Write 2 to 3 punchy paragraphs for humorous_article without nested quotes.\n\n"
            f"Content:\n"
            f"- Mock how financial analysts always find 10 different scapegoats for currency moves (crude oil, the Fed, foreign investors, election cycles).\n"
            f"- STRICTLY preserve all real exchange rates, economic factors, numbers, and uncertainties from the Senior report.\n"
            f"- Highlight the comedy of correlation vs causation!"
        ),
        expected_output="A structured JesterReport conforming to the Pydantic data contract.",
        agent=jester_agent,
        output_pydantic=JesterReport,
    )

    jester_crew = Crew(agents=[jester_agent], tasks=[jester_task], verbose=False)
    jester_out = jester_crew.kickoff()

    jester_report = jester_out.pydantic
    if not jester_report or not isinstance(jester_report, JesterReport):
        raw_text = jester_out.raw
        if "```json" in raw_text:
            raw_text = re.search(r"```json\s*(.*?)\s*```", raw_text, re.DOTALL).group(1)
        elif "```" in raw_text:
            raw_text = re.search(r"```\s*(.*?)\s*```", raw_text, re.DOTALL).group(1)
        jester_report = JesterReport.model_validate_json(raw_text)

    print(f"\nHumorous Headline:\n{jester_report.humorous_headline}")
    print(f"\nHumorous Article:\n{jester_report.humorous_article}")

    print("\n" + "=" * 90)
    print("CAUSAL EXPERIMENT COMPLETED SUCCESSFULLY")
    print("=" * 90 + "\n")


if __name__ == "__main__":
    run_rupee_experiment()
