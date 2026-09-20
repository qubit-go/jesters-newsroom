"""Standalone Live Integration Test for Phase 3 Research Tools."""
import logging
import os
import sys

from newsroom.flows import NewsroomFlow
from newsroom.models import HumanEditorialInput, ResearcherRole
from newsroom.research import (
    DuckDuckGoSearchProvider,
    JuniorResearchService,
    fetch_page_content,
    get_search_provider,
)

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("live_test")


def main():
    print("\n" + "=" * 75)
    print("AI NEWSROOM - PHASE 3 LIVE SEARCH & WEBPAGE FETCHING INTEGRATION TEST")
    print("=" * 75 + "\n")

    provider_name = os.environ.get("SEARCH_PROVIDER", "duckduckgo")
    provider = get_search_provider(provider_name)
    print(f"Active Search Provider: {provider.__class__.__name__}\n")

    # 1. Test basic query
    query = "James Webb Space Telescope exoplanet atmosphere discovery"
    print(f"1. Searching live web for: '{query}'")
    results = provider.search(query, max_results=3)
    print(f"Retrieved {len(results)} search results:")
    for i, r in enumerate(results, 1):
        print(f"  [{i}] Title:     {r.title}")
        print(f"      Publisher: {r.publisher}")
        print(f"      URL:       {r.url}")
        print(f"      Snippet:   {r.snippet[:120]}...\n")

    if not results:
        print("Warning: Live search returned 0 results (network or rate limit).")
        return

    # 2. Test webpage content inspection on the first result
    first_url = results[0].url
    print(f"2. Inspecting actual webpage content from:\n   {first_url}")
    page_text = fetch_page_content(first_url, timeout=6, max_chars=400)
    print(f"   Excerpt extracted ({len(page_text)} chars):")
    print(f"   \"{page_text}\"\n")

    # 3. Test Junior Journalist Research Service
    print("3. Testing JuniorResearchService with real web queries...")
    service = JuniorResearchService(search_provider=provider, inspect_pages=True)
    report = service.conduct_research(
        role=ResearcherRole.NEWS_RESEARCHER,
        topic="James Webb Space Telescope exoplanet discovery",
        editorial_direction="Focus on observational data and atmospheric findings.",
    )

    print(f"   Report Topic:     {report.topic}")
    print(f"   Researcher Role:  {report.researcher_role.value}")
    print(f"   Claims Generated: {len(report.claims)}")
    for c in report.claims[:2]:
        print(f"   - Claim ID:   {c.claim_id}")
        print(f"     Text:       {c.claim[:100]}...")
        if c.evidence:
            ev = c.evidence[0]
            print(f"     Evidence:   {ev.excerpt[:100]}...")
            print(f"     Source URL: {ev.source.url}")
            print(f"     Rel:        {ev.relationship.value}")

    print("\n" + "=" * 75)
    print("LIVE SEARCH & EXTRACTION TEST SUCCESSFUL")
    print("=" * 75 + "\n")


if __name__ == "__main__":
    main()
