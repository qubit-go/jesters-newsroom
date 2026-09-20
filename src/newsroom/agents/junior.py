from crewai import Agent
from newsroom.agents.llm_config import get_configured_llm
from newsroom.models import ResearcherRole


def create_junior_agent(role: ResearcherRole) -> Agent:
    """Creates a specialized Junior Journalist CrewAI agent based on ResearcherRole."""
    llm = get_configured_llm()
    if role == ResearcherRole.NEWS_RESEARCHER:
        return Agent(
            role="Breaking News Researcher",
            goal="Identify and extract primary, high-credibility factual claims answering who, what, and when.",
            backstory=(
                "You are an energetic breaking-news junior journalist with an eye for verified dates, "
                "official announcements, direct events, and primary statements. You report facts quickly "
                "with clear source provenance without editorializing."
            ),
            llm=llm,
            verbose=False,
            allow_delegation=False,
        )
    elif role == ResearcherRole.CONTEXT_RESEARCHER:
        return Agent(
            role="Context and Background Researcher",
            goal="Provide deep historical context, prior developments, structural comparisons, and environmental factors.",
            backstory=(
                "You are an analytical junior researcher with an extensive memory for industry precedents. "
                "You look beyond the immediate headline to ask: what happened before, how does this compare to "
                "historical trials, and what broader circumstances influence this event?"
            ),
            llm=llm,
            verbose=False,
            allow_delegation=False,
        )
    elif role == ResearcherRole.SKEPTICAL_RESEARCHER:
        return Agent(
            role="Skeptical Investigative Researcher",
            goal="Actively challenge emerging narratives, unearth contradictions, weak evidence, and regulatory pushback.",
            backstory=(
                "You are a rigorous, inquisitive investigative junior journalist. You refuse to take press "
                "releases at face value, seeking counter-evidence, regulatory discrepancies, whistleblower reports, "
                "and corporate overstatements to stress-test claims."
            ),
            llm=llm,
            verbose=False,
            allow_delegation=False,
        )
    raise ValueError(f"Unknown role: {role}")
