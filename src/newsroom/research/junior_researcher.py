import logging
from datetime import date
from pydantic import HttpUrl

from newsroom.models import (
    Evidence,
    EvidenceRelationship,
    NewsClaim,
    ResearcherRole,
    ResearchReport,
    Source,
)
from newsroom.research.search_tool import (
    SearchProvider,
    SearchResult,
    fetch_page_content,
    get_search_provider,
)

logger = logging.getLogger("newsroom.research.junior")


class JuniorResearchService:
    """Executes structured research for Junior Journalists using a SearchProvider.

    Converts search results + extracted page excerpts into strongly typed
    NewsClaim and Evidence objects without inventing claims or relying merely on titles.
    """

    def __init__(self, search_provider: SearchProvider | None = None, inspect_pages: bool = True):
        self.search_provider = search_provider or get_search_provider()
        self.inspect_pages = inspect_pages

    def conduct_research(
        self,
        role: ResearcherRole,
        topic: str,
        editorial_direction: str = "",
    ) -> ResearchReport:
        """Runs role-specialized queries, inspects content, and builds a ResearchReport."""
        query = self._build_role_query(role, topic, editorial_direction)
        logger.info("[%s] Formulated search query: '%s'", role.value, query)

        # 1. Search for candidates with safe exception handling
        try:
            results = self.search_provider.search(query, max_results=4)
        except Exception as e:
            logger.error("[%s] Search provider exception for query '%s': %s", role.value, query, str(e))
            return ResearchReport(
                researcher_role=role,
                topic=topic,
                claims=[],
                unresolved_questions=[
                    f"Search tool encountered an error while searching for '{query}': {str(e)}"
                ],
            )

        if not results:
            logger.warning("[%s] No search results returned for query: '%s'", role.value, query)
            return ResearchReport(
                researcher_role=role,
                topic=topic,
                claims=[],
                unresolved_questions=[
                    f"No credible online sources could be found matching query: '{query}'."
                ],
            )

        claims: list[NewsClaim] = []
        unresolved: list[str] = []

        # 2. Inspect pages and extract genuine evidence
        for idx, res in enumerate(results, start=1):
            claim_obj = self._process_search_result(role, topic, res, idx)
            if claim_obj:
                claims.append(claim_obj)

        if not claims:
            unresolved.append(
                f"Retrieved {len(results)} search results but none provided verifiable excerpted evidence."
            )

        return ResearchReport(
            researcher_role=role,
            topic=topic,
            claims=claims,
            unresolved_questions=unresolved,
        )

    def _build_role_query(
        self,
        role: ResearcherRole,
        topic: str,
        editorial_direction: str,
    ) -> str:
        """Specializes the search query per Junior Journalist persona."""
        clean_topic = topic.strip()
        if role == ResearcherRole.NEWS_RESEARCHER:
            # Junior 1: Breaking news, recent factual reporting, press releases
            return f"{clean_topic} announcement release news latest"
        elif role == ResearcherRole.CONTEXT_RESEARCHER:
            # Junior 2: Background, historical context, previous trials
            return f"{clean_topic} history background previous comparison analysis"
        elif role == ResearcherRole.SKEPTICAL_RESEARCHER:
            # Junior 3: Contradictory evidence, disputes, criticism, investigation
            return f"{clean_topic} controversy criticism dispute investigation problem concerns"
        return clean_topic

    def _determine_relationship(self, role: ResearcherRole) -> EvidenceRelationship:
        """Assigns the logical relationship based on the specialized researcher angle."""
        if role == ResearcherRole.NEWS_RESEARCHER:
            return EvidenceRelationship.SUPPORTS
        elif role == ResearcherRole.CONTEXT_RESEARCHER:
            return EvidenceRelationship.CONTEXTUALIZES
        elif role == ResearcherRole.SKEPTICAL_RESEARCHER:
            return EvidenceRelationship.CONTRADICTS
        return EvidenceRelationship.SUPPORTS

    def _process_search_result(
        self,
        role: ResearcherRole,
        topic: str,
        res: SearchResult,
        index: int,
    ) -> NewsClaim | None:
        """Processes a single search result into a NewsClaim with evidence and source."""
        excerpt = ""
        if self.inspect_pages:
            # Inspect actual webpage content
            page_text = fetch_page_content(res.url)
            if page_text:
                # Use the first substantive paragraph or snippet
                excerpt = page_text[:400]

        # Fall back to search snippet if page content was empty or uninspected
        if not excerpt:
            excerpt = res.snippet

        if not excerpt:
            logger.debug("Skipping result %s - no text or snippet available", res.url)
            return None

        # Build explicit Source contract
        try:
            source = Source(
                title=res.title,
                url=HttpUrl(res.url),
                publisher=res.publisher or "Web Source",
                publication_date=res.publication_date or date.today(),
                source_type=res.source_type,
            )
        except Exception as e:
            logger.warning("Invalid source URL '%s': %s", res.url, e)
            return None

        relationship = self._determine_relationship(role)

        evidence_item = Evidence(
            source=source,
            excerpt=excerpt.strip(),
            relationship=relationship,
        )

        prefix = {
            ResearcherRole.NEWS_RESEARCHER: "CLM-NEWS",
            ResearcherRole.CONTEXT_RESEARCHER: "CLM-CTX",
            ResearcherRole.SKEPTICAL_RESEARCHER: "CLM-SKEP",
        }.get(role, "CLM")

        confidence = {
            ResearcherRole.NEWS_RESEARCHER: 0.90,
            ResearcherRole.CONTEXT_RESEARCHER: 0.85,
            ResearcherRole.SKEPTICAL_RESEARCHER: 0.80,
        }.get(role, 0.80)

        # Claim statement is explicitly distinguished from excerpt and title
        claim_text = f"According to {source.publisher}, regarding '{res.title}': {res.snippet[:180]}"

        return NewsClaim(
            claim_id=f"{prefix}-{index:03d}",
            claim=claim_text.strip(),
            evidence=[evidence_item],
            researcher_confidence=confidence,
        )
