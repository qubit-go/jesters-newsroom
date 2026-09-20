from datetime import date
from unittest.mock import MagicMock, patch
import pytest

from newsroom.models import (
    EvidenceRelationship,
    HumanEditorialInput,
    NewsroomResult,
    ResearcherRole,
    ResearchReport,
    SeniorReport,
)
from newsroom.flows import NewsroomFlow
from newsroom.research.junior_researcher import JuniorResearchService
from newsroom.research.search_tool import (
    DuckDuckGoSearchProvider,
    MockSearchProvider,
    SearchResult,
    fetch_page_content,
    get_search_provider,
)


def sample_search_results() -> list[SearchResult]:
    return [
        SearchResult(
            title="Quantum Chip Achieves 1 Million Qubit Breakthrough",
            url="https://techjournal.example.com/quantum/breakthrough",
            snippet="Researchers announced a scalable silicon-spin quantum processor.",
            publisher="Tech Journal",
            publication_date=date(2025, 2, 10),
            source_type="news_outlet",
        ),
        SearchResult(
            title="Independent Scientists Question Quantum Scaling Claims",
            url="https://physicsreview.example.org/critique-scaling",
            snippet="Peer review highlights thermal dissipation challenges at scale.",
            publisher="Physics Review",
            publication_date=date(2025, 2, 12),
            source_type="academic_paper",
        ),
    ]


def test_search_results_conversion_and_provenance():
    """Verify search results are parsed and metadata is preserved."""
    res = sample_search_results()[0]
    assert res.title.startswith("Quantum Chip")
    assert res.url == "https://techjournal.example.com/quantum/breakthrough"
    assert res.publisher == "Tech Journal"
    assert res.publication_date == date(2025, 2, 10)
    assert res.source_type == "news_outlet"


def test_mock_search_provider_query_matching():
    """Verify MockSearchProvider returns configured results based on query terms."""
    custom_results = {
        "quantum": sample_search_results(),
    }
    provider = MockSearchProvider(predefined_results=custom_results)
    results = provider.search("quantum computing update")
    assert len(results) == 2
    assert results[0].title == "Quantum Chip Achieves 1 Million Qubit Breakthrough"

    # Fallback for unmatched query
    fallback = provider.search("biotechnology update")
    assert len(fallback) == 1
    assert "biotechnology" in fallback[0].title


def test_junior_research_service_converts_search_to_contract():
    """Verify JuniorResearchService transforms search results into valid ResearchReport."""
    provider = MockSearchProvider({"quantum": sample_search_results()})
    service = JuniorResearchService(search_provider=provider, inspect_pages=False)

    report = service.conduct_research(
        role=ResearcherRole.NEWS_RESEARCHER,
        topic="quantum chip release",
    )

    assert isinstance(report, ResearchReport)
    assert report.researcher_role == ResearcherRole.NEWS_RESEARCHER
    assert len(report.claims) == 2

    c1 = report.claims[0]
    assert c1.claim_id == "CLM-NEWS-001"
    assert len(c1.evidence) == 1
    assert str(c1.evidence[0].source.url) == "https://techjournal.example.com/quantum/breakthrough"
    assert c1.evidence[0].source.publisher == "Tech Journal"
    assert c1.evidence[0].relationship == EvidenceRelationship.SUPPORTS


def test_junior_research_service_handles_empty_search():
    """Verify empty search results are handled gracefully without crashing."""
    empty_provider = MockSearchProvider()
    # Mock provider returning empty list
    empty_provider.search = MagicMock(return_value=[])

    service = JuniorResearchService(search_provider=empty_provider, inspect_pages=False)
    report = service.conduct_research(
        role=ResearcherRole.SKEPTICAL_RESEARCHER,
        topic="nonexistent obscure event 9821731",
    )

    assert isinstance(report, ResearchReport)
    assert len(report.claims) == 0
    assert len(report.unresolved_questions) > 0
    assert "No credible online sources" in report.unresolved_questions[0]


def test_junior_research_service_handles_provider_errors():
    """Verify provider exceptions are caught and reported cleanly in flow."""
    error_provider = MockSearchProvider()
    error_provider.search = MagicMock(side_effect=RuntimeError("Search API rate limited"))

    service = JuniorResearchService(search_provider=error_provider, inspect_pages=False)
    flow = NewsroomFlow(
        human_input=HumanEditorialInput(topic="Error Handling Test", editorial_direction="Test error cases"),
        search_provider=error_provider,
        use_mock_data=False,
    )
    result = flow.kickoff()
    assert isinstance(result, NewsroomResult)
    # The Junior reports should exist, each capturing the search error as an unresolved question
    for jr in result.junior_reports:
        assert len(jr.claims) == 0
        assert any("Search tool encountered an error" in q for q in jr.unresolved_questions)


def test_fetch_page_content_handles_bad_urls_and_timeouts():
    """Verify fetch_page_content handles invalid URLs, timeouts, and network failures gracefully."""
    # Invalid scheme/domain
    empty_res = fetch_page_content("http://invalid.domain.that.does.not.exist.example/test", timeout=1)
    assert empty_res == ""

    # Mocked HTML extraction
    mock_html = b"<html><head><title>Test</title><style>p{color:red}</style></head><body><header>Nav</header><p>This is substantive clean paragraph text extracted for evidence inspection.</p></body></html>"
    with patch("urllib.request.urlopen") as mock_urlopen:
        mock_response = MagicMock()
        mock_response.headers.get.return_value = "text/html"
        mock_response.read.return_value = mock_html
        mock_urlopen.return_value.__enter__.return_value = mock_response

        text = fetch_page_content("https://example.com/article", timeout=5)
        assert "substantive clean paragraph text" in text
        assert "Nav" not in text  # Header stripped
        assert "color:red" not in text  # Style stripped


def test_get_search_provider_factory():
    """Verify search provider factory instantiates the expected classes."""
    p_ddg = get_search_provider("duckduckgo")
    assert isinstance(p_ddg, DuckDuckGoSearchProvider)

    p_mock = get_search_provider("mock")
    assert isinstance(p_mock, MockSearchProvider)
