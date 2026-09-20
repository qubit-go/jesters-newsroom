# AI Newsroom (Phase 3 - Research Tools)

An educational proof-of-concept exploring multi-agent workflows and agentic architecture using Python, Pydantic, and CrewAI.

---

## Architecture Overview

The application simulates an automated editorial pipeline using specialized agents:

```
Human Editor
     │  (Topic & Editorial Guidance)
     ▼
3 Junior Journalists (Specialized Roles + Search Tools)
  ├── Junior 1 (NEWS_RESEARCHER): Recent announcements, breaking facts, primary sources
  ├── Junior 2 (CONTEXT_RESEARCHER): Historical background, precedents, sector dynamics
  └── Junior 3 (SKEPTICAL_RESEARCHER): Regulatory disputes, counter-evidence, criticisms
     │  (Queries web via SearchProvider, inspects webpage content, compiles ResearchReport)
     ▼
Senior Journalist Agent
     │  (Cross-examines evidence, rejects syndicated duplicates, classifies claims:
     │   VERIFIED / PROBABLE / DISPUTED / UNSUPPORTED, preserves uncertainty)
     ▼  (Produces SeniorReport)
Jester Agent
     │  (Transforms tone and adds satire; strictly preserves facts, names, dates, numbers, and uncertainty)
     ▼  (Produces JesterReport)
NewsroomFlow (CrewAI Flow)
     │
     ▼
NewsroomResult (Composite workflow output ready for review)
```

---

## Research Tools Architecture (`src/newsroom/research/`)

Phase 3 introduces real web search capability without tight coupling to a single provider:

### 1. Replaceable Search Providers (`search_tool.py`)
- **`SearchProvider`**: Abstract base class defining `search(query, max_results) -> list[SearchResult]`.
- **`DuckDuckGoSearchProvider`**: Default provider using `ddgs`. Completely free, requires no API keys or accounts.
- **`SerperSearchProvider`**: Optional Google Search provider requiring `SERPER_API_KEY`.
- **`MockSearchProvider`**: Deterministic in-memory search provider for fast, isolated unit tests.
- Provider selection is controlled via the `SEARCH_PROVIDER` environment variable (`duckduckgo`, `serper`, or `mock`).

### 2. Source Discipline & Content Inspection (`fetch_page_content`)
Junior agents do not treat search titles alone as evidence. The search layer:
- Fetches actual destination webpages with strict timeouts (6s) and memory caps (150KB).
- Strips script, styling, and navigation headers using `BeautifulSoup`.
- Extracts genuine textual excerpts for the `Evidence.excerpt` contract.
- Captures full source metadata (`Source.title`, `publisher`, `url: HttpUrl`, `publication_date`, `source_type`).

### 3. Junior Researcher Query Strategies (`junior_researcher.py`)
Each Junior Journalist role queries the search provider with specialized intent:
- **`NEWS_RESEARCHER`**: Appends search terms targeting breaking news, press releases, and primary statements.
- **`CONTEXT_RESEARCHER`**: Appends search terms targeting historical precedents, trial comparisons, and background analysis.
- **`SKEPTICAL_RESEARCHER`**: Appends search terms targeting controversies, lawsuits, regulatory warnings, and contradictory data.

### 4. Resilient Error Handling
Network timeouts, rate limits, empty results, or malformed pages are trapped safely:
- If a query returns no results, the agent produces 0 claims and records the reason in `unresolved_questions`.
- Pipeline execution does not crash on individual search hiccups.
- All search operations and HTTP errors are logged explicitly.

---

## Senior Journalist Evaluation & Fact-Checking

The Senior Journalist does not conduct web research. Instead, it exercises editorial discipline:
- **Weighs Source Provenance**: Prefers primary/official sources over secondary aggregators.
- **Identifies Syndicated Copies**: Treats multiple identical wire reports as a single source of truth rather than independent confirmation.
- **Preserves Uncertainty**: Explicitly marks contradictory evidence between Junior 1 and Junior 3 as `DISPUTED`.

---

## Configuration & Environment Variables

Copy `.env.example` to `.env`:

```bash
cp .env.example .env
```

| Variable | Default | Description |
|---|---|---|
| `SEARCH_PROVIDER` | `duckduckgo` | Selected provider (`duckduckgo`, `serper`, or `mock`). |
| `SERPER_API_KEY` | *(None)* | Required only if `SEARCH_PROVIDER=serper`. |
| `OPENAI_API_KEY` | *(None)* | For live LLM evaluation; dummy key used in offline test mode. |
| `CREWAI_TRACING_ENABLED` | `false` | Disables interactive telemetry prompts. |

---

## Installation & Setup

```bash
# Create and activate a virtual environment
python3 -m venv .venv
source .venv/bin/activate

# Install the package with dependencies and dev tools
pip install -e ".[dev]"
```

---

## Web Interface (Phase 4 - Streamlit)

A presentation layer built with Streamlit renders the multi-agent pipeline and editorial results without taking over orchestration duties.

### Architectural Separation
- **Presentation Layer (`app.py`)**: Responsible only for user input (topic, editorial direction, toggles) and rendering the returned `NewsroomResult`.
- **Orchestration Layer (`NewsroomFlow`)**: Retains complete ownership of agent execution, search queries, reconciliation, and satire generation.

### Running the Web Interface

Launch the Streamlit app locally:

```bash
streamlit run app.py
```

### Features
- **Editorial Input**: Edit News Topic and Editorial Direction text areas.
- **Dual Execution Modes**:
  - *Fast Deterministic Mode*: Executes live web search with deterministic conflict resolution and satire transformation for instant rendering.
  - *Live LLM Agent Mode*: Executes full CrewAI multi-agent crews using Gemini/OpenAI models.
- **Multi-Perspective Junior Tabs**: Inspect individual dispatches, source URLs, publisher attribution, and discovered claims from News, Context, and Skeptical researchers.
- **Reconciliation & Fact-Checking**: View the Senior Journalist's structured verdicts (`VERIFIED`, `PROBABLE`, `DISPUTED`, `UNSUPPORTED`) with grounding evidence excerpts.
- **Side-by-Side Comparison**: Compare the Senior investigative article with the Jester's satirical take.
- **Markdown Export**: Download the complete verified report as a formatted `.md` document.

---

## Running the Tests

### 1. Offline Unit Tests
Run the comprehensive test suite with `pytest`:

```bash
pytest -v
```

All unit tests run offline using `MockSearchProvider` and mock fixtures without external network dependencies.

### 2. Live Search Integration Test
To verify real network search and live webpage text extraction:

```bash
python3 live_test_search.py
```
