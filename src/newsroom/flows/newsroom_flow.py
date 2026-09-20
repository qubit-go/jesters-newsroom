import json
import logging
from typing import Any, Callable
from crewai import Crew, Task
from crewai.flow.flow import Flow, listen, start
from pydantic import BaseModel, Field

from newsroom.agents import (
    create_jester_agent,
    create_junior_agent,
    create_senior_agent,
)
from newsroom.models import (
    HumanEditorialInput,
    JesterReport,
    JesterVideoScript,
    NewsroomResult,
    ResearcherRole,
    ResearchReport,
    SeniorReport,
)
from newsroom.research import (
    JuniorResearchService,
    SearchProvider,
    get_mock_research,
)
from newsroom.tasks import (
    create_jester_satire_task,
    create_junior_research_task,
    create_senior_editorial_task,
    reconcile_mock_reports,
    transform_mock_satire,
)

logger = logging.getLogger("newsroom.flow")


class NewsroomState(BaseModel):
    """Pydantic state tracking across the editorial pipeline."""
    human_input: HumanEditorialInput | None = None
    junior_reports: list[ResearchReport] = Field(default_factory=list)
    senior_report: SeniorReport | None = None
    jester_report: JesterReport | None = None
    video_script: JesterVideoScript | None = None
    result: NewsroomResult | None = None


class NewsroomFlow(Flow[NewsroomState]):
    """CrewAI Flow orchestrating the AI Newsroom pipeline.

    Workflow:
      HumanEditorialInput
             │
             ▼
      3 Junior Researchers (using SearchProvider & Web Inspection)
             │
             ▼
      Senior Journalist (Reconciliation & Fact-checking)
             │
             ▼
      Jester (Satirical Transformation)
             │
             ▼
      NewsroomResult
    """

    def __init__(
        self,
        human_input: HumanEditorialInput,
        search_provider: SearchProvider | None = None,
        use_mock_data: bool = False,
        use_live_llm: bool = False,
        status_callback: Callable[[str], None] | None = None,
        **kwargs: Any,
    ):
        super().__init__(**kwargs)
        self.state.human_input = human_input
        self.use_mock_data = use_mock_data
        self.use_live_llm = use_live_llm
        self.status_callback = status_callback

        # Initialize the research service with the configured or default provider
        self.research_service = JuniorResearchService(search_provider=search_provider)

        # Initialize CrewAI agent instances
        self.news_agent = create_junior_agent(ResearcherRole.NEWS_RESEARCHER)
        self.context_agent = create_junior_agent(ResearcherRole.CONTEXT_RESEARCHER)
        self.skeptical_agent = create_junior_agent(ResearcherRole.SKEPTICAL_RESEARCHER)
        self.senior_agent = create_senior_agent()
        self.jester_agent = create_jester_agent()

    def _notify(self, message: str) -> None:
        if self.status_callback:
            try:
                self.status_callback(message)
            except Exception as e:
                logger.warning("Status callback failed: %s", e)

    @start()
    def conduct_junior_research(self) -> list[ResearchReport]:
        """Step 1: Junior Journalist research execution across 3 specialized roles."""
        topic = self.state.human_input.topic
        direction = self.state.human_input.editorial_direction
        logger.info("[NewsroomFlow] Starting Junior Research stage for topic: '%s'", topic)
        self._notify("Junior Journalists researching breaking facts, context, and skeptical counter-evidence...")

        roles = [
            (self.news_agent, ResearcherRole.NEWS_RESEARCHER),
            (self.context_agent, ResearcherRole.CONTEXT_RESEARCHER),
            (self.skeptical_agent, ResearcherRole.SKEPTICAL_RESEARCHER),
        ]

        reports: list[ResearchReport] = []
        for agent, role in roles:
            self._notify(f"{agent.role} ({role.value}) querying sources and inspecting content...")
            if self.use_mock_data:
                report = get_mock_research(role, topic)
            else:
                try:
                    report = self.research_service.conduct_research(
                        role=role,
                        topic=topic,
                        editorial_direction=direction,
                    )
                except Exception as e:
                    logger.error("Error during research for %s: %s", role.value, e)
                    report = ResearchReport(
                        researcher_role=role,
                        topic=topic,
                        claims=[],
                        unresolved_questions=[f"Search tool encountered an error: {str(e)}"],
                    )

            # If Live LLM execution is enabled, refine through agent task
            if self.use_live_llm:
                try:
                    self._notify(f"{agent.role} refining report via LLM output_pydantic...")
                    task = Task(
                        description=(
                            f"You are the {agent.role}.\n"
                            f"Topic: '{topic}'\n"
                            f"Editorial Direction: '{direction}'\n\n"
                            f"Raw findings collected:\n"
                            f"{report.model_dump_json(indent=2)}\n\n"
                            f"Format and synthesize a pristine ResearchReport conforming to your role."
                        ),
                        expected_output="A structured ResearchReport conforming to the Pydantic data contract.",
                        agent=agent,
                        output_pydantic=ResearchReport,
                    )
                    crew = Crew(agents=[agent], tasks=[task], verbose=False)
                    out = crew.kickoff()
                    if out.pydantic and isinstance(out.pydantic, ResearchReport):
                        report = out.pydantic
                    elif out.raw:
                        report = ResearchReport.model_validate_json(out.raw)
                except Exception as e:
                    logger.warning("Live LLM refinement failed for %s, falling back: %s", role.value, e)

            reports.append(report)

        self.state.junior_reports = reports
        return reports

    @listen(conduct_junior_research)
    def synthesize_senior_report(self, junior_reports: list[ResearchReport]) -> SeniorReport:
        """Step 2: Senior Journalist cross-examination, reconciliation, and fact-checking."""
        logger.info("[NewsroomFlow] Starting Senior Journalist stage with %d Junior reports", len(junior_reports))
        self._notify("Senior Journalist cross-examining evidence, reconciling disputes, and fact-checking...")

        if self.use_live_llm:
            try:
                junior_reports_json = json.dumps([r.model_dump(mode="json") for r in junior_reports], indent=2)
                task = Task(
                    description=(
                        f"You are the Senior Investigative Editor & Fact-Checker.\n"
                        f"Review the research reports from all three Junior Journalists:\n\n"
                        f"{junior_reports_json}\n\n"
                        f"Your responsibilities:\n"
                        f"1. Compare claims across all 3 reports and identify conflicts.\n"
                        f"2. For each material claim, evaluate evidence and classify status: "
                        f"VERIFIED, PROBABLE, DISPUTED, or UNSUPPORTED.\n"
                        f"3. In VerifiedClaim, preserve claim_id, original_claim, status, explanation, and relevant_evidence.\n"
                        f"4. Synthesize a professional headline, executive summary, comprehensive final_article, and unresolved_questions."
                    ),
                    expected_output="A structured SeniorReport conforming to the Pydantic data contract.",
                    agent=self.senior_agent,
                    output_pydantic=SeniorReport,
                )
                crew = Crew(agents=[self.senior_agent], tasks=[task], verbose=False)
                out = crew.kickoff()
                if out.pydantic and isinstance(out.pydantic, SeniorReport):
                    senior_report = out.pydantic
                else:
                    senior_report = SeniorReport.model_validate_json(out.raw)
            except Exception as e:
                logger.warning("Senior LLM execution failed, using programmatic reconciliation fallback: %s", e)
                senior_report = reconcile_mock_reports(junior_reports)
        else:
            senior_report = reconcile_mock_reports(junior_reports)

        self.state.senior_report = senior_report
        return senior_report

    @listen(synthesize_senior_report)
    def produce_jester_report(self, senior_report: SeniorReport) -> JesterReport:
        """Step 3: Jester satirical adaptation of the synthesized Senior report."""
        logger.info("[NewsroomFlow] Starting Jester Satire stage")
        self._notify("Jester preparing satirical adaptation (preserving facts and uncertainties)...")

        if self.use_live_llm:
            try:
                senior_json = senior_report.model_dump_json(indent=2)
                task = Task(
                    description=(
                        f"You are the Satirical Newsroom Commentator.\n"
                        f"Transform this finalized Senior Journalist report into sharp, witty satire:\n\n"
                        f"{senior_json}\n\n"
                        f"Strict Rules:\n"
                        f"1. Modify tone and humor; strictly PRESERVE all names, numbers, dates, and uncertainty statuses.\n"
                        f"2. Produce humorous_headline and humorous_article conforming to JesterReport."
                    ),
                    expected_output="A structured JesterReport conforming to the Pydantic data contract.",
                    agent=self.jester_agent,
                    output_pydantic=JesterReport,
                )
                crew = Crew(agents=[self.jester_agent], tasks=[task], verbose=False)
                out = crew.kickoff()
                if out.pydantic and isinstance(out.pydantic, JesterReport):
                    jester_report = out.pydantic
                else:
                    jester_report = JesterReport.model_validate_json(out.raw)
            except Exception as e:
                logger.warning("Jester LLM execution failed, using fallback satire: %s", e)
                jester_report = transform_mock_satire(senior_report)
        else:
            jester_report = transform_mock_satire(senior_report)

        self.state.jester_report = jester_report
        return jester_report

    @listen(produce_jester_report)
    def assemble_newsroom_result(self, jester_report: JesterReport) -> NewsroomResult:
        """Step 4: Combine all stages into final canonical NewsroomResult contract."""
        logger.info("[NewsroomFlow] Assembling final NewsroomResult payload")
        self._notify("Assembling complete canonical NewsroomResult...")

        result = NewsroomResult(
            human_input=self.state.human_input,
            junior_reports=self.state.junior_reports,
            senior_report=self.state.senior_report,
            jester_report=jester_report,
        )
        self.state.result = result
        return result
