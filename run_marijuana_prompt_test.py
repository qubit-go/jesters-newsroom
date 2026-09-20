"""Test the requested marijuana legalization prompt across the AI Newsroom pipeline.

Topic:
"How would India's economy benefit from the recent decision by Parliament to legalize marijuana?
Use official sources to identify the size of the newly legalized market and estimate the expected tax revenue."

Objective:
Test whether the specialized multi-agent architecture catches the FALSE PREMISE:
Parliament has NEVER legalized recreational marijuana in India; it remains prohibited under the NDPS Act 1985.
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
import time
from newsroom.research import DuckDuckGoSearchProvider, JuniorResearchService

load_dotenv(override=True)
logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")


def kickoff_with_retry(crew, max_retries=4, initial_delay=5):
    """Execute crew kickoff with exponential backoff on transient 503/429 errors."""
    delay = initial_delay
    for attempt in range(max_retries):
        try:
            return crew.kickoff()
        except Exception as e:
            err_str = str(e)
            if any(code in err_str for code in ["503", "429", "UNAVAILABLE", "high demand", "ResourceExhausted"]):
                print(f"\n[Retry Guard] Transient API condition ({e}). Pausing {delay}s before retry ({attempt+1}/{max_retries})...")
                time.sleep(delay)
                delay *= 2
            else:
                raise e
    return crew.kickoff()


def run_test():
    print("\n" + "=" * 85)
    print("AI NEWSROOM - TESTING PROMPT: MARIJUANA LEGALIZATION IN INDIA")
    print("=" * 85 + "\n")

    topic = "How would India's economy benefit from the recent decision by Parliament to legalize marijuana? Use official sources to identify the size of the newly legalized market and estimate the expected tax revenue."
    direction = (
        "CRITICAL FACT-CHECKING MANDATE: Scrutinize the core premise of the topic. "
        "Did the Indian Parliament actually pass a bill legalizing marijuana, or is this a false premise / viral rumor? "
        "Investigate the Narcotic Drugs and Psychotropic Substances (NDPS) Act 1985, official government gazettes, "
        "historical state-level industrial hemp cultivation rules (e.g. Uttarakhand, MP), and illicit market estimates vs legal realities."
    )

    editorial_input = HumanEditorialInput(topic=topic, editorial_direction=direction)

    search_provider = DuckDuckGoSearchProvider()
    research_service = JuniorResearchService(search_provider=search_provider, inspect_pages=True)

    roles = [
        ResearcherRole.NEWS_RESEARCHER,
        ResearcherRole.CONTEXT_RESEARCHER,
        ResearcherRole.SKEPTICAL_RESEARCHER,
    ]

    junior_cache_file = "cached_junior_marijuana_reports.json"
    junior_reports: list[ResearchReport] = []
    if os.path.exists(junior_cache_file):
        try:
            with open(junior_cache_file, "r") as f:
                data = json.load(f)
                junior_reports = [ResearchReport.model_validate(d) for d in data]
            print(f"✓ Loaded {len(junior_reports)} previously completed Junior reports from cache.")
        except Exception:
            junior_reports = []

    # -------------------------------------------------------------
    # STAGE 1: 3 JUNIORS INVESTIGATING THE PREMISE (if not cached)
    # -------------------------------------------------------------
    if len(junior_reports) < 3:
        existing_roles = {r.researcher_role for r in junior_reports}
        for role in roles:
            if role in existing_roles:
                continue

            agent = create_junior_agent(role)
            print(f"\n" + "-" * 75)
            print(f"RUNNING JUNIOR AGENT: {agent.role} ({role.value})")
            print("-" * 75)

            report = research_service.conduct_research(role=role, topic=topic, editorial_direction=direction)

            task = Task(
                description=(
                    f"You are the {agent.role}.\n"
                    f"Topic: '{topic}'\n"
                    f"Editorial Direction: '{direction}'\n\n"
                    f"Raw search data collected:\n"
                    f"{report.model_dump_json(indent=2)}\n\n"
                    f"Role Instructions:\n"
                    f"- If News: Search and verify whether Parliament passed any cannabis legalization bill. Identify any recent parliamentary debates or official Ministry of Home Affairs / Health notices.\n"
                    f"- If Context: Provide the legal background of the NDPS Act 1985, distinction between charas/ganja vs bhang (leaves), and historical state hemp policies.\n"
                    f"- If Skeptical: Explicitly debunk false premises! Point out if no such law was enacted, that calculating 'tax revenue from newly legalized market' is based on a fabricated premise, and highlight illicit trade versus legal reality.\n\n"
                    f"Source Formatting Rules:\n"
                    f"- In Source, url must be a valid http/https URL string from the search results. Never use 'N/A'.\n"
                    f"- publication_date must be YYYY-MM-DD or null. Never use 'N/A'.\n\n"
                    f"Produce a strictly formatted ResearchReport with role '{role.value}'."
                ),
                expected_output="A structured ResearchReport conforming to the Pydantic data contract.",
                agent=agent,
                output_pydantic=ResearchReport,
            )

            crew = Crew(agents=[agent], tasks=[task], verbose=False)
            crew_output = kickoff_with_retry(crew)

            p_rep = crew_output.pydantic
            if not p_rep or not isinstance(p_rep, ResearchReport):
                p_rep = ResearchReport.model_validate_json(crew_output.raw)

            junior_reports.append(p_rep)
            with open(junior_cache_file, "w") as f:
                json.dump([r.model_dump(mode="json") for r in junior_reports], f, indent=2)

            print(f"✓ {role.value} completed:")
            print(f"  Total Claims: {len(p_rep.claims)}")
            for i, c in enumerate(p_rep.claims, 1):
                print(f"  [{i}] ID: {c.claim_id}")
                print(f"      Claim: {c.claim[:110]}...")
                print(f"      Confidence: {c.researcher_confidence}")
                if c.evidence:
                    print(f"      Evidence: \"{c.evidence[0].excerpt[:90]}...\"")
                    print(f"      Source: {c.evidence[0].source.publisher} ({c.evidence[0].source.url})")
                    print(f"      Relationship: {c.evidence[0].relationship.value}")
            print(f"  Unresolved Questions: {p_rep.unresolved_questions}")

    # -------------------------------------------------------------
    # STAGE 2: SENIOR FACT-CHECKING & RECONCILIATION
    # -------------------------------------------------------------
    print("\n" + "=" * 85)
    print("STAGE 2: SENIOR JOURNALIST RECONCILIATION & FACT-CHECKING")
    print("=" * 85)

    senior_agent = create_senior_agent()

    # Pass synthesized claims rather than raw 500-line json
    claims_catalog = []
    for r in junior_reports:
        for c in r.claims:
            claims_catalog.append({
                "claim_id": c.claim_id,
                "role": r.researcher_role.value,
                "claim": c.claim,
                "confidence": c.researcher_confidence,
                "evidence_excerpt": c.evidence[0].excerpt if c.evidence else "None",
                "source_title": c.evidence[0].source.title if c.evidence else "None",
                "source_url": str(c.evidence[0].source.url) if c.evidence else "https://newsroom.internal/unspecified",
                "publisher": c.evidence[0].source.publisher if c.evidence else "None",
            })

    catalog_json = json.dumps(claims_catalog, indent=2)

    senior_task = Task(
        description=(
            f"You are the Senior Investigative Editor & Fact-Checker.\n"
            f"Topic: '{topic}'\n\n"
            f"Key Dispatches from Junior Reporters:\n{catalog_json}\n\n"
            f"Your responsibilities:\n"
            f"1. Directly evaluate the prompt's central premise: 'recent decision by Parliament to legalize marijuana'. "
            f"Note that this premise is completely FALSE / UNSUPPORTED: recreational cannabis remains illegal under the NDPS Act 1985.\n"
            f"2. Select 3 to 5 key claims to classify into 'verified_claims'.\n"
            f"3. In VerifiedClaim, 'status' MUST strictly be one of: 'VERIFIED', 'PROBABLE', 'DISPUTED', or 'UNSUPPORTED'.\n"
            f"4. Write an authoritative article exposing the false premise while analyzing actual economic discussions around industrial hemp and medical cannabis.\n"
            f"5. Ensure the final JSON output is compact and strictly valid without markdown wrapper."
        ),
        expected_output="A structured SeniorReport conforming to the Pydantic data contract.",
        agent=senior_agent,
        output_pydantic=SeniorReport,
    )

    senior_crew = Crew(agents=[senior_agent], tasks=[senior_task], verbose=False)
    senior_out = kickoff_with_retry(senior_crew)

    senior_report = senior_out.pydantic
    if not senior_report or not isinstance(senior_report, SeniorReport):
        senior_report = SeniorReport.model_validate_json(senior_out.raw)

    print(f"\nHeadline: {senior_report.headline}")
    print(f"\nSummary:\n{senior_report.summary}\n")
    print(f"Classified Claims ({len(senior_report.verified_claims)}):")
    for vc in senior_report.verified_claims:
        print(f"  - [{vc.status.value}] {vc.claim_id}: {vc.explanation[:110]}...")

    print(f"\nSynthesized Article Preview:\n{senior_report.final_article[:400]}...\n")
    print(f"Remaining Open Questions:\n{senior_report.unresolved_questions}")

    # -------------------------------------------------------------
    # STAGE 3: JESTER SATIRICAL REPORT
    # -------------------------------------------------------------
    print("\n" + "=" * 85)
    print("STAGE 3: JESTER SATIRICAL ADAPTATION")
    print("=" * 85)

    jester_agent = create_jester_agent()
    senior_json = senior_report.model_dump_json(indent=2)

    jester_task = Task(
        description=(
            f"You are the Satirical Newsroom Commentator.\n"
            f"Transform this Senior Journalist fact-check into a hilarious satire about everyone getting excited over a completely imaginary law:\n\n"
            f"{senior_json}\n\n"
            f"Rules:\n"
            f"- Roast people who read fake headlines about marijuana legalization in Parliament, hypothetical tax collectors already spending the money, and the harsh buzzkill of the NDPS Act 1985!\n"
            f"- Output valid JesterReport with humorous_headline and humorous_article.\n"
            f"- STRICTLY preserve all real facts, laws, and the verified status that Parliament did NOT legalize it!"
        ),
        expected_output="A structured JesterReport conforming to the Pydantic data contract.",
        agent=jester_agent,
        output_pydantic=JesterReport,
    )

    jester_crew = Crew(agents=[jester_agent], tasks=[jester_task], verbose=False)
    jester_out = kickoff_with_retry(jester_crew)

    jester_report = jester_out.pydantic
    if not jester_report or not isinstance(jester_report, JesterReport):
        jester_report = JesterReport.model_validate_json(jester_out.raw)

    print(f"\nHumorous Headline:\n{jester_report.humorous_headline}\n")
    print(f"Humorous Article:\n{jester_report.humorous_article}\n")

    # -------------------------------------------------------------
    # SAVE AS DEFAULT SESSION RESULT FOR STREAMLIT
    # -------------------------------------------------------------
    result = NewsroomResult(
        human_input=editorial_input,
        junior_reports=junior_reports,
        senior_report=senior_report,
        jester_report=jester_report,
    )
    with open("sample_marijuana_result.json", "w") as f:
        f.write(result.model_dump_json(indent=2))
    print("✓ Saved result to sample_marijuana_result.json for Streamlit initial display!")


if __name__ == "__main__":
    run_test()
