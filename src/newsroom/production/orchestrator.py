"""Phase 8 — Jester's Newsroom: End-to-End Production Orchestration.

Architectural Guarantees:
- Orchestration Rule: The orchestrator owns only the arrows, not the boxes.
- Durable NewsroomRun: Stores lean RunArtifactReferences (IDs, paths, statuses),
  never large duplicated payloads.
- Invariant: run_id uniquely identifies an execution instance.
- Invariant: PENDING gate is a valid paused execution state, not a failure.
  (failure_stage and error_message remain None).
- Resumable Execution: resume_run() validates gate correspondence, rejects non-pending
  states, rejects cross-gate decisions, rejects duplicate decisions, and resumes downstream
  execution safely without re-running completed upstream stages.
- Strongly-typed claims provenance: list[ClaimProvenance] attached to PublicationPackage.
"""
from __future__ import annotations

import logging
from pathlib import Path
import tempfile
from typing import Any, Protocol
import uuid

from newsroom.flows import NewsroomFlow
from newsroom.models import (
    HumanEditorialInput,
    JesterReport,
    JesterVideoScript,
    NewsroomResult,
    ResearcherRole,
    ResearchReport,
    SeniorReport,
)
from newsroom.research import JuniorResearchService, get_mock_research
from newsroom.tasks import reconcile_mock_reports, transform_mock_satire
from video.audio.azure import AzureTTSProvider
from video.audio.mock import MockTTSProvider
from video.audio.models import AudioManifest
from video.audio.pipeline import prepare_script_with_audio
from video.audio.provider import TTSProvider
from video.rendering.builder import RenderPlanBuilder
from video.rendering.models import RenderPlan, RenderResult, RenderStatus
from video.rendering.service import VideoRenderingService
from video.script_generator import VideoScriptGenerator
from video.visuals.library import VisualAssetLibrary
from video.visuals.models import (
    ApprovalStatus,
    HumanDecision,
    HumanReviewDecision,
    ResolutionStatus,
)
from video.visuals.planner import VisualRequirementPlanner, to_asset_requirement
from video.visuals.planner_models import StoryVisualPlan
from video.visuals.generation import (
    AssetGenerationError,
    MockVisualGenerationProvider,
    VisualAssetGenerationService,
    VisualReviewPolicy,
)
from newsroom.production.gates import EditorialGate, MediaReviewGate
from newsroom.production.lifecycle import transition_to
from newsroom.production.models import (
    GateDecision,
    GateDecisionStatus,
    GateType,
    NewsroomRun,
    ProductionRunConfig,
    ProductionState,
    RunArtifactReferences,
)
from newsroom.production.publication import (
    ClaimProvenance,
    LocalArchivePublicationProvider,
    PublicationPackage,
    PublicationPackageStatus,
    PublicationProvider,
    PublicationResult,
    PublicationStatus,
)

logger = logging.getLogger("newsroom.orchestrator")


class RunStore(Protocol):
    """Protocol for persisting and retrieving NewsroomRun records."""

    def save(self, run: NewsroomRun) -> None: ...
    def get(self, run_id: str) -> NewsroomRun | None: ...
    def list_runs(self) -> list[NewsroomRun]: ...


class InMemoryRunStore:
    """In-memory store for NewsroomRun instances."""

    def __init__(self) -> None:
        self._runs: dict[str, NewsroomRun] = {}

    def save(self, run: NewsroomRun) -> None:
        self._runs[run.run_id] = run

    def get(self, run_id: str) -> NewsroomRun | None:
        return self._runs.get(run_id)

    def list_runs(self) -> list[NewsroomRun]:
        return list(self._runs.values())


class ArtifactStore(Protocol):
    """Protocol for storing intermediate runtime artifacts across stages and pauses."""

    def put(self, run_id: str, key: str, artifact: Any) -> None: ...
    def get(self, run_id: str, key: str) -> Any | None: ...


class InMemoryArtifactStore:
    """In-memory runtime cache for intermediate artifacts."""

    def __init__(self) -> None:
        self._store: dict[tuple[str, str], Any] = {}

    def put(self, run_id: str, key: str, artifact: Any) -> None:
        self._store[(run_id, key)] = artifact

    def get(self, run_id: str, key: str) -> Any | None:
        return self._store.get((run_id, key))


class NewsroomOrchestrator:
    """End-to-end production orchestrator executing the full newsroom lifecycle."""

    def __init__(
        self,
        run_store: RunStore | None = None,
        artifact_store: ArtifactStore | None = None,
        research_service: JuniorResearchService | None = None,
        script_generator: VideoScriptGenerator | None = None,
        editorial_gate: EditorialGate | None = None,
        tts_provider: TTSProvider | None = None,
        visual_planner: VisualRequirementPlanner | None = None,
        visual_library: VisualAssetLibrary | None = None,
        render_plan_builder: RenderPlanBuilder | None = None,
        rendering_service: VideoRenderingService | None = None,
        media_gate: MediaReviewGate | None = None,
        publication_provider: PublicationProvider | None = None,
        visual_generation_service: VisualAssetGenerationService | None = None,
        default_config: ProductionRunConfig | None = None,
    ) -> None:
        self.run_store = run_store or InMemoryRunStore()
        self.artifact_store = artifact_store or InMemoryArtifactStore()
        self.research_service = research_service
        self.script_generator = script_generator or VideoScriptGenerator()
        self.editorial_gate = editorial_gate or EditorialGate()
        self.tts_provider = tts_provider or MockTTSProvider()
        self.visual_planner = visual_planner or VisualRequirementPlanner()

        if visual_library is None:
            project_library_dir = Path("assets/visual_library")
            if project_library_dir.exists():
                self.visual_library = VisualAssetLibrary(storage_dir=project_library_dir)
            else:
                self.visual_library = VisualAssetLibrary(storage_dir=Path(tempfile.mkdtemp()))
            self.visual_library.seed_foundation_assets()
        else:
            self.visual_library = visual_library

        self.visual_generation_service = visual_generation_service or VisualAssetGenerationService(
            asset_library=self.visual_library,
            output_dir=self.visual_library.storage_dir / "candidates",
        )
        self.render_plan_builder = render_plan_builder or RenderPlanBuilder()
        self.rendering_service = rendering_service or VideoRenderingService(visual_library=self.visual_library)
        self.media_gate = media_gate or MediaReviewGate()
        self.publication_provider = publication_provider or LocalArchivePublicationProvider()
        self.default_config = default_config or ProductionRunConfig()

    def run_cycle(
        self,
        topic: str,
        editorial_direction: str = "",
        config: ProductionRunConfig | None = None,
        human_input: HumanEditorialInput | None = None,
    ) -> NewsroomRun:
        """Executes an end-to-end newsroom production cycle from topic selection through review."""
        cfg = config or self.default_config
        run_id = f"RUN_{uuid.uuid4().hex[:10].upper()}"

        direction = editorial_direction.strip() or "Standard satirical commentary."
        run = NewsroomRun(
            run_id=run_id,
            topic=topic,
            editorial_direction=direction,
            state=ProductionState.DISCOVERED,
        )
        self.run_store.save(run)

        # 1. DISCOVERED -> SELECTED
        run = transition_to(run, ProductionState.SELECTED, reason=f"Topic selected: '{topic}'")
        self.run_store.save(run)

        flow = NewsroomFlow(
            human_input=human_input or HumanEditorialInput(topic=topic, editorial_direction=direction),
            search_provider=self.research_service.search_provider if self.research_service else None,
            use_mock_data=cfg.use_mock_data,
            use_live_llm=cfg.use_live_llm,
        )

        # 2. SELECTED -> RESEARCHED
        try:
            run = transition_to(run, ProductionState.RESEARCHED, reason="Junior researchers gathering facts")
            junior_reports = flow.conduct_junior_research()
            self.artifact_store.put(run.run_id, "junior_reports", junior_reports)
            report_ids = [f"{r.researcher_role.value}_{idx}" for idx, r in enumerate(junior_reports)]
            run = run.model_copy(
                update={"artifacts": run.artifacts.model_copy(update={"research_report_ids": report_ids})}
            )
            self.run_store.save(run)
        except Exception as e:
            run = transition_to(
                run,
                ProductionState.FAILED_RESEARCH,
                reason=str(e),
                failure_stage=ProductionState.SELECTED.value,
                error_message=str(e),
            )
            self.run_store.save(run)
            return run

        # 3. RESEARCHED -> SYNTHESIZED
        try:
            run = transition_to(run, ProductionState.SYNTHESIZED, reason="Senior journalist synthesizing evidence")
            senior_report = flow.synthesize_senior_report(junior_reports)
            senior_report_id = f"SR_{run.run_id}"
            self.artifact_store.put(run.run_id, "senior_report", senior_report)
            run = run.model_copy(
                update={"artifacts": run.artifacts.model_copy(update={"senior_report_id": senior_report_id})}
            )
            self.run_store.save(run)
        except Exception as e:
            run = transition_to(
                run,
                ProductionState.FAILED_RESEARCH,
                reason=str(e),
                failure_stage=ProductionState.RESEARCHED.value,
                error_message=str(e),
            )
            self.run_store.save(run)
            return run

        # 4. SYNTHESIZED -> SCRIPTED
        try:
            run = transition_to(run, ProductionState.SCRIPTED, reason="Video script generator scripting beats")
            jester_report = flow.produce_jester_report(senior_report)
            newsroom_result = flow.assemble_newsroom_result(jester_report)
            video_script = self.script_generator.generate(
                newsroom_result=newsroom_result,
                use_live_llm=cfg.use_live_llm,
            )
            script_id = f"SCRIPT_{run.run_id}"
            self.artifact_store.put(run.run_id, "jester_report", jester_report)
            self.artifact_store.put(run.run_id, "newsroom_result", newsroom_result)
            self.artifact_store.put(run.run_id, "video_script", video_script)
            run = run.model_copy(
                update={
                    "artifacts": run.artifacts.model_copy(
                        update={"video_script_id": script_id, "jester_report_id": f"JR_{run.run_id}"}
                    )
                }
            )
            self.run_store.save(run)
        except Exception as e:
            run = transition_to(
                run,
                ProductionState.FAILED_EDITORIAL,
                reason=str(e),
                failure_stage=ProductionState.SYNTHESIZED.value,
                error_message=str(e),
            )
            self.run_store.save(run)
            return run

        # 5. SCRIPTED -> EDITORIAL_REVIEW
        run = transition_to(run, ProductionState.EDITORIAL_REVIEW, reason="Evaluating editorial approval gate")
        decision = self.editorial_gate.evaluate(
            senior_report=senior_report,
            script=video_script,
            auto_approve=cfg.auto_approve_editorial,
        )
        run = run.model_copy(update={"editorial_gate_decision": decision})
        self.run_store.save(run)

        if decision.status == GateDecisionStatus.REJECTED:
            run = transition_to(
                run,
                ProductionState.FAILED_EDITORIAL,
                reason=decision.decision_notes,
                failure_stage=ProductionState.EDITORIAL_REVIEW.value,
                error_message=decision.decision_notes,
            )
            self.run_store.save(run)
            return run

        if decision.status == GateDecisionStatus.PENDING:
            # Safe pause at EDITORIAL_REVIEW
            self.run_store.save(run)
            return run

        # APPROVED
        run = transition_to(run, ProductionState.APPROVED, reason="Editorial gate approved")
        self.run_store.save(run)

        return self._execute_downstream(run, cfg)

    def resume_run(
        self,
        run_id: str,
        gate_decision: GateDecision,
        config: ProductionRunConfig | None = None,
    ) -> NewsroomRun:
        """Resumes a paused newsroom run from an awaiting approval gate without re-running upstream stages."""
        run = self.run_store.get(run_id)
        if not run:
            raise KeyError(f"NewsroomRun '{run_id}' not found.")

        cfg = config or self.default_config

        # 1. Reject attempts to resume from any non-pending state
        if run.state not in (ProductionState.EDITORIAL_REVIEW, ProductionState.VISUAL_REVIEW, ProductionState.FINAL_REVIEW):
            raise ValueError(
                f"Cannot resume run '{run_id}' from state '{run.state.value}'. "
                f"Resumption is only permitted from pending approval gates (EDITORIAL_REVIEW, VISUAL_REVIEW, FINAL_REVIEW)."
            )

        # 2. Reject mismatched decisions
        if run.state == ProductionState.FINAL_REVIEW and gate_decision.gate_type != GateType.FINAL_MEDIA:
            raise ValueError(f"Cannot apply a {gate_decision.gate_type.name} gate decision to a run awaiting FINAL_MEDIA review.")
        if run.state == ProductionState.EDITORIAL_REVIEW and gate_decision.gate_type != GateType.EDITORIAL:
            raise ValueError(f"Cannot apply a {gate_decision.gate_type.name} gate decision to a run awaiting EDITORIAL review.")
        if run.state == ProductionState.VISUAL_REVIEW and gate_decision.gate_type != GateType.VISUAL_ASSET:
            raise ValueError(f"Cannot apply a {gate_decision.gate_type.name} gate decision to a run awaiting VISUAL_ASSET review.")

        # 3. Validate gate correspondence
        if run.state == ProductionState.EDITORIAL_REVIEW:
            expected_gate = GateType.EDITORIAL
        elif run.state == ProductionState.VISUAL_REVIEW:
            expected_gate = GateType.VISUAL_ASSET
        else:
            expected_gate = GateType.FINAL_MEDIA

        if gate_decision.gate_type != expected_gate:
            raise ValueError(
                f"Mismatched gate decision: expected '{expected_gate.value}', got '{gate_decision.gate_type.value}'."
            )

        # 4. Reject duplicate/conflicting gate decisions
        if run.state == ProductionState.EDITORIAL_REVIEW:
            if run.editorial_gate_decision is not None and run.editorial_gate_decision.status in (
                GateDecisionStatus.APPROVED,
                GateDecisionStatus.REJECTED,
            ):
                raise ValueError(
                    f"Run '{run_id}' already has a definitive editorial decision: {run.editorial_gate_decision.status.value}"
                )
        elif run.state == ProductionState.VISUAL_REVIEW:
            if run.visual_gate_decision is not None and run.visual_gate_decision.status in (
                GateDecisionStatus.APPROVED,
                GateDecisionStatus.REJECTED,
            ):
                raise ValueError(
                    f"Run '{run_id}' already has a definitive visual decision: {run.visual_gate_decision.status.value}"
                )
        elif run.state == ProductionState.FINAL_REVIEW:
            if run.final_review_decision is not None and run.final_review_decision.status in (
                GateDecisionStatus.APPROVED,
                GateDecisionStatus.REJECTED,
            ):
                raise ValueError(
                    f"Run '{run_id}' already has a definitive final media decision: {run.final_review_decision.status.value}"
                )

        # 5. Process decision
        if gate_decision.status == GateDecisionStatus.PENDING:
            if run.state == ProductionState.EDITORIAL_REVIEW:
                run = run.model_copy(update={"editorial_gate_decision": gate_decision})
            elif run.state == ProductionState.VISUAL_REVIEW:
                run = run.model_copy(update={"visual_gate_decision": gate_decision})
            else:
                run = run.model_copy(update={"final_review_decision": gate_decision})
            self.run_store.save(run)
            return run

        if gate_decision.status == GateDecisionStatus.REJECTED:
            if run.state == ProductionState.EDITORIAL_REVIEW:
                run = run.model_copy(update={"editorial_gate_decision": gate_decision})
                run = transition_to(
                    run,
                    ProductionState.FAILED_EDITORIAL,
                    reason=gate_decision.decision_notes,
                    failure_stage=ProductionState.EDITORIAL_REVIEW.value,
                    error_message=gate_decision.decision_notes,
                )
            elif run.state == ProductionState.VISUAL_REVIEW:
                run = run.model_copy(update={"visual_gate_decision": gate_decision})
                run = transition_to(
                    run,
                    ProductionState.FAILED_ASSET_RESOLUTION,
                    reason=gate_decision.decision_notes,
                    failure_stage=ProductionState.VISUAL_REVIEW.value,
                    error_message=gate_decision.decision_notes,
                )
            else:
                run = run.model_copy(update={"final_review_decision": gate_decision})
                run = transition_to(
                    run,
                    ProductionState.FAILED_REVIEW,
                    reason=gate_decision.decision_notes,
                    failure_stage=ProductionState.FINAL_REVIEW.value,
                    error_message=gate_decision.decision_notes,
                )
            self.run_store.save(run)
            return run

        # APPROVED
        if run.state == ProductionState.EDITORIAL_REVIEW:
            run = run.model_copy(update={"editorial_gate_decision": gate_decision})
            run = transition_to(run, ProductionState.APPROVED, reason="Resuming after editorial approval")
            self.run_store.save(run)
            return self._execute_downstream(run, cfg)
        elif run.state == ProductionState.VISUAL_REVIEW:
            run = run.model_copy(update={"visual_gate_decision": gate_decision})
            self._approve_pending_visual_packages()
            run = transition_to(run, ProductionState.ASSETS_RESOLVED, reason="Resuming after visual asset approval")
            run = run.model_copy(
                update={"artifacts": run.artifacts.model_copy(update={"visual_resolution_status": "ALL_RESOLVED"})}
            )
            self.run_store.save(run)
            return self._execute_render_and_publication(run, cfg)
        else:  # FINAL_REVIEW
            run = run.model_copy(update={"final_review_decision": gate_decision})
            self.run_store.save(run)
            return self._execute_publication_stage(run, cfg)

    def _execute_downstream(self, run: NewsroomRun, cfg: ProductionRunConfig) -> NewsroomRun:
        """Executes downstream media production from APPROVED through FINAL_REVIEW."""
        video_script: JesterVideoScript | None = self.artifact_store.get(run.run_id, "video_script")
        senior_report: SeniorReport | None = self.artifact_store.get(run.run_id, "senior_report")

        if not video_script or not senior_report:
            run = transition_to(
                run,
                ProductionState.FAILED_EDITORIAL,
                reason="Required upstream artifacts (video_script or senior_report) missing from runtime store",
                failure_stage=ProductionState.APPROVED.value,
                error_message="Missing upstream artifacts for downstream media production.",
            )
            self.run_store.save(run)
            return run

        # 1. APPROVED -> AUDIO_SYNTHESIZED
        try:
            run = transition_to(run, ProductionState.AUDIO_SYNTHESIZED, reason="Synthesizing speech audio")
            audio_dir = cfg.output_dir / run.run_id / "audio"
            tts = self.tts_provider
            if isinstance(self.tts_provider, MockTTSProvider) and not cfg.use_mock_data:
                import os
                if os.environ.get("AZURE_SPEECH_KEY") and os.environ.get("AZURE_SPEECH_REGION"):
                    try:
                        tts = AzureTTSProvider()
                    except Exception:
                        tts = self.tts_provider
            adjusted_script, audio_manifest = prepare_script_with_audio(
                script=video_script,
                provider=tts,
                output_dir=audio_dir,
            )
            self.artifact_store.put(run.run_id, "adjusted_script", adjusted_script)
            self.artifact_store.put(run.run_id, "audio_manifest", audio_manifest)
            run = run.model_copy(
                update={"artifacts": run.artifacts.model_copy(update={"audio_manifest_path": audio_dir})}
            )
            self.run_store.save(run)
        except Exception as e:
            run = transition_to(
                run,
                ProductionState.FAILED_AUDIO,
                reason=str(e),
                failure_stage=ProductionState.APPROVED.value,
                error_message=str(e),
            )
            self.run_store.save(run)
            return run

        # 2. AUDIO_SYNTHESIZED -> VISUALIZED
        try:
            run = transition_to(run, ProductionState.VISUALIZED, reason="Extracting visual requirements")
            story_visual_plan = self.visual_planner.plan_story(story=senior_report, script=adjusted_script)
            self.artifact_store.put(run.run_id, "story_visual_plan", story_visual_plan)
            run = run.model_copy(
                update={
                    "artifacts": run.artifacts.model_copy(
                        update={"story_visual_plan_id": story_visual_plan.story_id}
                    )
                }
            )
            self.run_store.save(run)
        except Exception as e:
            run = transition_to(
                run,
                ProductionState.FAILED_VISUAL_PLANNING,
                reason=str(e),
                failure_stage=ProductionState.AUDIO_SYNTHESIZED.value,
                error_message=str(e),
            )
            self.run_store.save(run)
            return run

        # 3. VISUALIZED -> ASSETS_RESOLVED (or VISUAL_REVIEW if awaiting human review)
        try:
            run, should_continue = self._resolve_visuals_stage(run, story_visual_plan, cfg)
            if not should_continue:
                return run
        except Exception as e:
            run = transition_to(
                run,
                ProductionState.FAILED_ASSET_RESOLUTION,
                reason=str(e),
                failure_stage=ProductionState.VISUALIZED.value,
                error_message=str(e),
            )
            self.run_store.save(run)
            return run

        return self._execute_render_and_publication(run, cfg)

    def _execute_render_and_publication(self, run: NewsroomRun, cfg: ProductionRunConfig) -> NewsroomRun:
        """Executes rendering and final publication downstream of ASSETS_RESOLVED."""
        adjusted_script: JesterVideoScript | None = self.artifact_store.get(run.run_id, "adjusted_script") or self.artifact_store.get(run.run_id, "video_script")
        audio_manifest: AudioManifest | None = self.artifact_store.get(run.run_id, "audio_manifest")
        story_visual_plan: StoryVisualPlan | None = self.artifact_store.get(run.run_id, "story_visual_plan")

        # 4. ASSETS_RESOLVED -> RENDER_PLANNED
        try:
            run = transition_to(run, ProductionState.RENDER_PLANNED, reason="Compiling RenderPlan")
            render_plan = self.render_plan_builder.build(
                script=adjusted_script,
                audio_manifest=audio_manifest,
                story_visual_plan=story_visual_plan,
                visual_library=self.visual_library,
            )
            self.artifact_store.put(run.run_id, "render_plan", render_plan)
            run = run.model_copy(
                update={"artifacts": run.artifacts.model_copy(update={"render_plan_id": render_plan.plan_id})}
            )
            self.run_store.save(run)
        except Exception as e:
            run = transition_to(
                run,
                ProductionState.FAILED_RENDER_PLANNING,
                reason=str(e),
                failure_stage=ProductionState.ASSETS_RESOLVED.value,
                error_message=str(e),
            )
            self.run_store.save(run)
            return run

        # 5. RENDER_PLANNED -> RENDERED
        render_output_dir = cfg.output_dir / run.run_id / "render"
        render_output_dir.mkdir(parents=True, exist_ok=True)
        output_video_path = render_output_dir / "final_cut.mp4"

        render_result = self.rendering_service.render(
            plan=render_plan,
            output_path=output_video_path,
            timeout_seconds=cfg.render_timeout_seconds,
        )
        if render_result.status != RenderStatus.SUCCESS:
            run = transition_to(
                run,
                ProductionState.FAILED_RENDER,
                reason=render_result.error_message or "Rendering failed",
                failure_stage=ProductionState.RENDER_PLANNED.value,
                error_message=render_result.error_message or "Rendering failed",
            )
            self.run_store.save(run)
            return run

        self.artifact_store.put(run.run_id, "render_result", render_result)
        run = run.model_copy(
            update={"artifacts": run.artifacts.model_copy(update={"rendered_video_path": render_result.output_path})}
        )
        run = transition_to(run, ProductionState.RENDERED, reason="Video rendering succeeded")
        self.run_store.save(run)

        # 6. RENDERED -> FINAL_REVIEW
        run = transition_to(run, ProductionState.FINAL_REVIEW, reason="Evaluating final media review gate")
        decision = self.media_gate.evaluate(
            render_result=render_result,
            auto_approve=cfg.auto_approve_media,
        )
        run = run.model_copy(update={"final_review_decision": decision})
        self.run_store.save(run)

        if decision.status == GateDecisionStatus.REJECTED:
            run = transition_to(
                run,
                ProductionState.FAILED_REVIEW,
                reason=decision.decision_notes,
                failure_stage=ProductionState.FINAL_REVIEW.value,
                error_message=decision.decision_notes,
            )
            self.run_store.save(run)
            return run

        if decision.status == GateDecisionStatus.PENDING:
            # Paused safely at FINAL_REVIEW
            self.run_store.save(run)
            return run

        return self._execute_publication_stage(run, cfg)

    def _execute_publication_stage(self, run: NewsroomRun, cfg: ProductionRunConfig) -> NewsroomRun:
        """Executes publication packaging and distribution from approved FINAL_REVIEW."""
        senior_report: SeniorReport = self.artifact_store.get(run.run_id, "senior_report")
        video_script: JesterVideoScript = self.artifact_store.get(run.run_id, "adjusted_script") or self.artifact_store.get(run.run_id, "video_script")
        render_plan: RenderPlan | None = self.artifact_store.get(run.run_id, "render_plan")
        render_result: RenderResult = self.artifact_store.get(run.run_id, "render_result")

        # Strongly typed ClaimProvenance extraction
        provenance_list: list[ClaimProvenance] = []
        if senior_report:
            for vc in senior_report.verified_claims:
                scene_ids: list[str] = []
                if video_script:
                    for scene in video_script.scenes:
                        if vc.claim_id in scene.claim_ids:
                            scene_ids.append(scene.scene_id)

                publishers: list[str] = []
                for ev in vc.relevant_evidence:
                    if hasattr(ev, "publisher") and ev.publisher:
                        publishers.append(ev.publisher)
                    elif isinstance(ev, dict) and "publisher" in ev:
                        publishers.append(ev["publisher"])

                claim_text = vc.original_claim.claim if hasattr(vc.original_claim, "claim") else str(vc.original_claim)
                status_val = vc.status.value if hasattr(vc.status, "value") else str(vc.status)
                provenance_list.append(
                    ClaimProvenance(
                        claim_id=vc.claim_id,
                        claim_text=claim_text,
                        verification_status=status_val,
                        senior_report_id=run.artifacts.senior_report_id or f"SR_{run.run_id}",
                        source_publishers=list(dict.fromkeys(publishers)),
                        scene_ids=scene_ids,
                    )
                )

        video_path_str = str(render_result.output_path) if render_result.output_path else ""
        duration = render_result.duration_ms or (render_plan.timeline.total_duration_ms if render_plan else 60000)

        package = PublicationPackage(
            episode_id=f"EP_{run.run_id}",
            story_id=run.topic,
            title=video_script.title if video_script else run.topic,
            description=senior_report.summary if senior_report else run.editorial_direction,
            video_path=video_path_str,
            duration_ms=duration,
            claims_provenance=provenance_list,
            render_plan_id=render_plan.plan_id if render_plan else (run.artifacts.render_plan_id or ""),
            status=PublicationPackageStatus.READY,
        )

        self.artifact_store.put(run.run_id, "publication_package", package)
        run = run.model_copy(
            update={"artifacts": run.artifacts.model_copy(update={"publication_package_id": package.episode_id})}
        )
        run = transition_to(run, ProductionState.PUBLICATION_READY, reason="Publication package created and ready")
        self.run_store.save(run)

        # Distribute if publish target is configured
        if cfg.publish_target:
            pub_provider = self.publication_provider or LocalArchivePublicationProvider(
                base_dir=cfg.output_dir / "episodes"
            )
            pub_result = pub_provider.publish(package)
            if pub_result.status in (PublicationStatus.SUCCESS, PublicationStatus.ALREADY_PUBLISHED):
                run = transition_to(
                    run,
                    ProductionState.PUBLISHED,
                    reason=f"Published successfully to {pub_result.target}",
                )
                self.run_store.save(run)
            else:
                run = transition_to(
                    run,
                    ProductionState.FAILED_PUBLICATION,
                    reason=pub_result.error_message or "Publication attempt failed",
                    failure_stage=ProductionState.PUBLICATION_READY.value,
                    error_message=pub_result.error_message,
                )
                self.run_store.save(run)

        return run

    def _resolve_visuals_stage(
        self,
        run: NewsroomRun,
        story_visual_plan: StoryVisualPlan,
        cfg: ProductionRunConfig,
    ) -> tuple[NewsroomRun, bool]:
        """Resolves visual requirements against asset library, autonomously invoking 6D when unresolved.

        Returns (updated_run, should_continue):
        - True if assets are completely resolved and pipeline should advance to RENDER_PLANNED.
        - False if run paused at VISUAL_REVIEW for human approval.
        """
        unresolved_reqs: list[tuple[Any, Any]] = []
        for req in story_visual_plan.requirements:
            asset_req = to_asset_requirement(req)
            res = self.visual_library.resolve(asset_req)
            if res.status != ResolutionStatus.FOUND:
                unresolved_reqs.append((req, asset_req))

        # Case 1: All requirements already found in library
        if not unresolved_reqs:
            run = transition_to(run, ProductionState.ASSETS_RESOLVED, reason="All visual requirements resolved in library")
            run = run.model_copy(
                update={"artifacts": run.artifacts.model_copy(update={"visual_resolution_status": "ALL_RESOLVED"})}
            )
            self.run_store.save(run)
            return run, True

        # Case 2: Unresolved requirements exist -> generate candidates via 6D VisualAssetGenerationService
        generated_packages = []
        for req, asset_req in unresolved_reqs:
            created_req = self.visual_library.create_request(asset_req)
            pkg, curation = self.visual_generation_service.generate_candidates_for_request(
                request_id=created_req.request_id,
                desired_valid_candidates=cfg.desired_valid_candidates,
            )
            generated_packages.append((created_req.request_id, pkg, curation))

        # Determine review policy
        should_auto_approve = (
            cfg.auto_approve_visuals
            or cfg.visual_review_policy == VisualReviewPolicy.AUTO_APPROVE_TOP_CURATED
            or (
                cfg.visual_review_policy == VisualReviewPolicy.AUTO_APPROVE_MOCK_ONLY
                and isinstance(self.visual_generation_service.provider, MockVisualGenerationProvider)
            )
        )

        if should_auto_approve:
            for req_id, pkg, curation in generated_packages:
                top_cand_id = (
                    curation.top_candidate.candidate.candidate_id
                    if curation.top_candidate
                    else (pkg.candidates[0].candidate_id if pkg.candidates else None)
                )
                if not top_cand_id:
                    raise AssetGenerationError(f"No valid candidate available to approve for request '{req_id}'.")
                decision = HumanReviewDecision(
                    decision=HumanDecision.APPROVE,
                    selected_candidate_id=top_cand_id,
                    notes="Auto-approved by VisualReviewPolicy",
                )
                self.visual_library.submit_review(req_id, decision)

            run = transition_to(run, ProductionState.ASSETS_RESOLVED, reason="Visual assets generated and approved by policy")
            run = run.model_copy(
                update={"artifacts": run.artifacts.model_copy(update={"visual_resolution_status": "ALL_RESOLVED"})}
            )
            self.run_store.save(run)
            return run, True

        # Case 3: ALWAYS_PAUSE_FOR_HUMAN policy
        run = transition_to(run, ProductionState.VISUAL_REVIEW, reason="Visual asset candidates generated, awaiting human review")
        gate_decision = GateDecision(
            gate_type=GateType.VISUAL_ASSET,
            status=GateDecisionStatus.PENDING,
            reviewer="visual_production_director",
            decision_notes=f"{len(generated_packages)} asset candidate package(s) awaiting human curation and approval.",
        )
        run = run.model_copy(update={"visual_gate_decision": gate_decision})
        self.run_store.save(run)
        return run, False

    def _approve_pending_visual_packages(self) -> None:
        """Approves pending visual packages in HUMAN_REVIEW status using top candidate."""
        for req_id, pkg in list(self.visual_library._packages.items()):
            if pkg.status == ApprovalStatus.HUMAN_REVIEW and pkg.candidates:
                decision = HumanReviewDecision(
                    decision=HumanDecision.APPROVE,
                    selected_candidate_id=pkg.candidates[0].candidate_id,
                    notes="Approved via visual gate resumption",
                )
                self.visual_library.submit_review(req_id, decision)

    def _ensure_visual_requirements_resolved(self, story_visual_plan: StoryVisualPlan) -> None:
        """Resolves all visual requirements against the asset library, auto-generating and approving missing assets."""
        for req in story_visual_plan.requirements:
            asset_req = to_asset_requirement(req)
            res = self.visual_library.resolve(asset_req)
            if res.status != ResolutionStatus.FOUND:
                created_req = self.visual_library.create_request(asset_req)
                pkg, _ = self.visual_generation_service.generate_candidates_for_request(created_req.request_id)
                if not pkg.candidates:
                    raise ValueError(f"Failed to generate candidates for requirement '{req.requirement_id}'.")
                decision = HumanReviewDecision(
                    decision=HumanDecision.APPROVE,
                    selected_candidate_id=pkg.candidates[0].candidate_id,
                    notes="Auto-approved by Newsroom Orchestration lifecycle",
                )
                self.visual_library.submit_review(created_req.request_id, decision)
