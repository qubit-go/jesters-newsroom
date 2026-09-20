import abc
from datetime import date, datetime
import json
import logging
import os
import re
import urllib.parse
import urllib.request
from typing import Any
from bs4 import BeautifulSoup
from pydantic import BaseModel, Field

logger = logging.getLogger("newsroom.search")


class SearchResult(BaseModel):
    """Standardized search result DTO across search providers."""
    title: str = Field(..., description="Title or headline of the result.", min_length=1)
    url: str = Field(..., description="Direct destination URL.")
    snippet: str = Field(..., description="Search snippet or summary text.")
    publisher: str | None = Field(default=None, description="Publishing organization or domain.")
    publication_date: date | None = Field(default=None, description="Publication date if available.")
    source_type: str = Field(
        default="news_outlet",
        description="Source category (e.g., 'news_outlet', 'press_release', 'academic_paper', 'webpage').",
    )


class SearchProvider(abc.ABC):
    """Abstract interface for replaceable web search capability."""

    @abc.abstractmethod
    def search(self, query: str, max_results: int = 5) -> list[SearchResult]:
        """Execute query and return standardized search results."""
        pass


class DuckDuckGoSearchProvider(SearchProvider):
    """DuckDuckGo search provider using ddgs. Free, no API key required."""

    def search(self, query: str, max_results: int = 5) -> list[SearchResult]:
        logger.info("[DuckDuckGo] Executing search query: '%s' (max: %d)", query, max_results)
        results: list[SearchResult] = []
        try:
            try:
                from ddgs import DDGS
            except ImportError:
                from duckduckgo_search import DDGS  # Fallback

            with DDGS() as ddgs:
                raw_results = list(ddgs.text(query, max_results=max_results))

            for r in raw_results:
                url = r.get("href") or r.get("link") or ""
                if not url.startswith("http"):
                    continue

                # Parse domain as default publisher
                domain = ""
                try:
                    parsed = urllib.parse.urlparse(url)
                    domain = parsed.netloc.replace("www.", "")
                except Exception:
                    domain = "web"

                title = r.get("title") or domain
                snippet = r.get("body") or r.get("snippet") or ""

                results.append(
                    SearchResult(
                        title=title.strip(),
                        url=url.strip(),
                        snippet=snippet.strip(),
                        publisher=domain,
                        source_type="news_outlet" if any(k in domain for k in ["news", "times", "post", "reuters", "bloomberg"]) else "webpage",
                    )
                )
        except Exception as e:
            logger.error("[DuckDuckGo] Search failed for query '%s': %s", query, str(e))
        return results


class SerperSearchProvider(SearchProvider):
    """Serper (Google Search API) provider. Requires SERPER_API_KEY."""

    def __init__(self, api_key: str | None = None):
        self.api_key = api_key or os.environ.get("SERPER_API_KEY", "")

    def search(self, query: str, max_results: int = 5) -> list[SearchResult]:
        if not self.api_key:
            logger.warning("[Serper] No SERPER_API_KEY configured. Returning empty results.")
            return []

        logger.info("[Serper] Executing search query: '%s' (max: %d)", query, max_results)
        results: list[SearchResult] = []
        url = "https://google.serper.dev/search"
        payload = json.dumps({"q": query, "num": max_results}).encode("utf-8")
        headers = {
            "X-API-KEY": self.api_key,
            "Content-Type": "application/json",
            "User-Agent": "AINewsroom/0.3",
        }

        try:
            req = urllib.request.Request(url, data=payload, headers=headers, method="POST")
            with urllib.request.urlopen(req, timeout=10) as resp:
                data = json.loads(resp.read().decode("utf-8"))

            for item in data.get("organic", [])[:max_results]:
                link = item.get("link", "")
                if not link.startswith("http"):
                    continue

                date_val = None
                date_raw = item.get("date")
                if date_raw:
                    try:
                        date_val = datetime.strptime(date_raw, "%b %d, %Y").date()
                    except Exception:
                        pass

                results.append(
                    SearchResult(
                        title=item.get("title", "Untitled"),
                        url=link,
                        snippet=item.get("snippet", ""),
                        publisher=item.get("source") or urllib.parse.urlparse(link).netloc,
                        publication_date=date_val,
                        source_type="news_outlet",
                    )
                )
        except Exception as e:
            logger.error("[Serper] Search failed for query '%s': %s", query, str(e))

        return results


class MockSearchProvider(SearchProvider):
    """In-memory mock search provider for unit tests and offline demonstration."""

    def __init__(self, predefined_results: dict[str, list[SearchResult]] | None = None):
        self.predefined_results = predefined_results or {}

    def search(self, query: str, max_results: int = 5) -> list[SearchResult]:
        logger.info("[MockSearch] Received query: '%s'", query)
        for key, res in self.predefined_results.items():
            if key.lower() in query.lower():
                return res[:max_results]

        # Default fallback results for generic testing
        return [
            SearchResult(
                title=f"Report on {query}",
                url="https://example.com/report/1",
                snippet=f"Detailed investigation and findings regarding {query}.",
                publisher="Example News",
                publication_date=date(2025, 3, 1),
                source_type="news_outlet",
            )
        ]


def get_search_provider(provider_name: str | None = None) -> SearchProvider:
    """Factory creating the appropriate SearchProvider based on config/environment."""
    name = (provider_name or os.environ.get("SEARCH_PROVIDER", "duckduckgo")).lower().strip()
    if name == "serper":
        return SerperSearchProvider()
    elif name == "mock":
        return MockSearchProvider()
    return DuckDuckGoSearchProvider()


def fetch_page_content(url: str, timeout: int = 6, max_chars: int = 2500) -> str:
    """Safely retrieves webpage text content and cleans HTML for evidence extraction.

    Guards against timeouts, network errors, SSL issues, and huge payloads.
    """
    logger.debug("Fetching page content from: %s", url)
    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
            "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36"
        ),
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    }
    try:
        req = urllib.request.Request(url, headers=headers)
        with urllib.request.urlopen(req, timeout=timeout) as response:
            content_type = response.headers.get("Content-Type", "")
            if "text/html" not in content_type and "text/plain" not in content_type:
                return ""

            raw_bytes = response.read(150000)  # Read at most 150KB
            html_text = raw_bytes.decode("utf-8", errors="ignore")

        soup = BeautifulSoup(html_text, "html.parser")

        # Remove irrelevant non-content elements
        for element in soup(["script", "style", "nav", "footer", "header", "noscript", "aside"]):
            element.decompose()

        # Extract text from paragraphs and headers
        paragraphs = [p.get_text(separator=" ", strip=True) for p in soup.find_all(["p", "h1", "h2", "h3"])]
        clean_text = " ".join(p for p in paragraphs if len(p) > 20)
        clean_text = re.sub(r"\s+", " ", clean_text).strip()

        if len(clean_text) > max_chars:
            clean_text = clean_text[:max_chars] + "..."

        return clean_text
    except Exception as e:
        logger.warning("Failed to fetch page content from %s: %s", url, str(e))
        return ""
