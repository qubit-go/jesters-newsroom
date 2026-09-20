"""Full Live CrewAI Execution with real LLM inference and output_pydantic validation."""
import json
import logging
import os
from crewai import Crew, Task
from dotenv import load_dotenv

# Importing newsroom ensures HttpUrl JSON serializer patch is active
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
logger = logging.getLogger("live_crewai")


def run_live_pipeline():
    print("\n" + "=" * 80)
    print("LIVE CREWAI EXECUTION PIPELINE WITH OUTPUT_PYDANTIC VALIDATION")
    print("=" * 80 + "\n")

    topic = "DeepSeek AI releases open-weights reasoning model"
    direction = "Focus on performance claims, open weights licensing, independent evaluations, and hardware efficiency."

    editorial_input = HumanEditorialInput(
        topic=topic,
        editorial_direction=direction,
    )

    print(f"Topic: {editorial_input.topic}")
    print(f"Editorial Direction: {editorial_input.editorial_direction}\n")

    # -------------------------------------------------------------
    # STAGE 1: 3 JUNIOR CREWAI AGENTS + SEARCH TOOL
    # -------------------------------------------------------------
    print("-" * 80)
    print("STAGE 1: 3 JUNIOR JOURNALIST AGENTS EXECUTING RESEARCH")
    print("-" * 80)

    search_provider = DuckDuckGoSearchProvider()
    research_service = JuniorResearchService(search_provider=search_provider, inspect_pages=True)

    roles = [
        ResearcherRole.NEWS_RESEARCHER,
        ResearcherRole.CONTEXT_RESEARCHER,
        ResearcherRole.SKEPTICAL_RESEARCHER,
    ]

    junior_reports: list[ResearchReport] = []
    for role in roles:
        agent = create_junior_agent(role)
        print(f"\n[Junior Agent: {agent.role} ({role.value})]")
        report = research_service.conduct_research(role=role, topic=topic, editorial_direction=direction)

        task = Task(
            description=(
                f"You are the {agent.role}.\n"
                f"Topic: '{topic}'\n"
                f"Editorial Direction: '{direction}'\n\n"
                f"You have retrieved these research findings:\n"
                f"{report.model_dump_json(indent=2)}\n\n"
                f"Task:\n"
                f"Refine and return a ResearchReport with role '{role.value}', preserving all claims, "
                f"evidence excerpts, source URLs, and open questions."
            ),
            expected_output="A structured ResearchReport conforming to the Pydantic data contract.",
            agent=agent,
            output_pydantic=ResearchReport,
        )

        crew = Crew(agents=[agent], tasks=[task], verbose=False)
        crew_output = crew.kickoff()

        pydantic_report = crew_output.pydantic
        if not pydantic_report or not isinstance(pydantic_report, ResearchReport):
            pydantic_report = ResearchReport.model_validate_json(crew_output.raw)

        print(f"  ✓ output_pydantic validated: {type(pydantic_report).__name__}")
        print(f"  ✓ Claims extracted: {len(pydantic_report.claims)}")
        for c in pydantic_report.claims[:2]:
            print(f"    - [{c.claim_id}] {c.claim[:80]}... (Confidence: {c.researcher_confidence})")
        junior_reports.append(pydantic_report)

    # -------------------------------------------------------------
    # STAGE 2: SENIOR CREWAI AGENT RECONCILIATION & FACT-CHECKING
    # -------------------------------------------------------------
    print("\n" + "-" * 80)
    print("STAGE 2: SENIOR JOURNALIST AGENT FACT-CHECKING & RECONCILIATION")
    print("-" * 80)

    senior_agent = create_senior_agent()
    print(f"[Senior Agent: {senior_agent.role}]")

    junior_reports_json = json.dumps([r.model_dump(mode="json") for r in junior_reports], indent=2)

    senior_task = Task(
        description=(
            f"You are the Senior Investigative Editor & Fact-Checker.\n"
            f"Review the research reports from all three Junior Journalists:\n\n"
            f"{junior_reports_json}\n\n"
            f"Your responsibilities:\n"
            f"1. Compare claims across all 3 reports and identify conflicts.\n"
            f"2. For each material claim, evaluate evidence and classify status: "
            f"VERIFIED, PROBABLE, DISPUTED, or UNSUPPORTED.\n"
            f"3. In VerifiedClaim, preserve the claim_id, original_claim, status, explanation, and relevant_evidence.\n"
            f"4. Synthesize a professional headline, executive summary, comprehensive final_article, and unresolved_questions.\n"
            f"5. Do NOT fabricate citations; ground everything in the junior evidence."
        ),
        expected_output="A structured SeniorReport conforming to the Pydantic data contract.",
        agent=senior_agent,
        output_pydantic=SeniorReport,
    )

    senior_crew = Crew(agents=[senior_agent], tasks=[senior_task], verbose=False)
    senior_crew_output = senior_crew.kickoff()

    senior_report = senior_crew_output.pydantic
    if not senior_report or not isinstance(senior_report, SeniorReport):
        senior_report = SeniorReport.model_validate_json(senior_crew_output.raw)

    print(f"  ✓ output_pydantic validated: {type(senior_report).__name__}")
    print(f"  ✓ Headline: {senior_report.headline}")
    print(f"  ✓ Summary:  {senior_report.summary[:120]}...")
    print(f"  ✓ Evaluated Claims ({len(senior_report.verified_claims)}):")
    for vc in senior_report.verified_claims:
        print(f"    - [{vc.status.value}] {vc.claim_id}: {vc.explanation[:70]}...")

    # -------------------------------------------------------------
    # STAGE 3: JESTER CREWAI AGENT SATIRICAL TRANSFORMATION
    # -------------------------------------------------------------
    print("\n" + "-" * 80)
    print("STAGE 3: JESTER AGENT SATIRICAL ADAPTATION")
    print("-" * 80)

    jester_agent = create_jester_agent()
    print(f"[Jester Agent: {jester_agent.role}]")

    senior_report_json = senior_report.model_dump_json(indent=2)

    jester_task = Task(
        description=(
            f"You are the Satirical Newsroom Commentator.\n"
            f"Transform this finalized Senior Journalist report into a sharp, witty satirical piece:\n\n"
            f"{senior_report_json}\n\n"
            f"Strict Rules:\n"
            f"1. Change presentation and tone, NEVER facts, names, dates, or numbers.\n"
            f"2. If a claim is DISPUTED or PROBABLE, keep that uncertainty intact (mock the dispute, do not resolve it!).\n"
            f"3. Produce humorous_headline and humorous_article conforming to JesterReport."
        ),
        expected_output="A structured JesterReport conforming to the Pydantic data contract.",
        agent=jester_agent,
        output_pydantic=JesterReport,
    )

    jester_crew = Crew(agents=[jester_agent], tasks=[jester_task], verbose=False)
    jester_crew_output = jester_crew.kickoff()

    jester_report = jester_crew_output.pydantic
    if not jester_report or not isinstance(jester_report, JesterReport):
        jester_report = JesterReport.model_validate_json(jester_crew_output.raw)

    print(f"  ✓ output_pydantic validated: {type(jester_report).__name__}")
    print(f"  ✓ Humorous Headline: {jester_report.humorous_headline}")
    print(f"  ✓ Humorous Article Preview:\n    {jester_report.humorous_article[:200]}...\n")

    # -------------------------------------------------------------
    # STAGE 4: FINAL NEWSROOM RESULT ASSEMBLY
    # -------------------------------------------------------------
    print("-" * 80)
    print("STAGE 4: TOP-LEVEL NEWSROOMRESULT ASSEMBLY")
    print("-" * 80)

    result = NewsroomResult(
        human_input=editorial_input,
        junior_reports=junior_reports,
        senior_report=senior_report,
        jester_report=jester_report,
    )

    print(f"  ✓ NewsroomResult successfully assembled!")
    print(f"  ✓ Junior reports count: {len(result.junior_reports)}")
    print(f"  ✓ Senior report present: {result.senior_report is not None}")
    print(f"  ✓ Jester report present: {result.jester_report is not None}")
    print("\n" + "=" * 80)
    print("LIVE CREWAI EXECUTION COMPLETED SUCCESSFULLY!")
    print("=" * 80 + "\n")


if __name__ == "__main__":
    run_live_pipeline()
