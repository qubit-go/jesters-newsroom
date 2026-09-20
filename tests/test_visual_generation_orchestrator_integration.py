"""Tier 1 Automated Integration Acceptance Tests for Phase 6D.

Verifies end-to-end integration across:
Phase 6C (Visual Requirements)
    ↓
Phase 6B (Asset Library Resolution)
    ↓
Phase 6D (Autonomous Generation, Multi-Candidate Deficit Retries, Validation, Curation)
    ↓
Phase 6B (Review Package & Library Registration Authority)
    ↓
Phase 8 (Orchestration Lifecycle, VISUAL_REVIEW Gate, Resumption, Failure Paths)
    ↓
Phase 7 (Downstream Rendering & Publication)
"""
from pathlib import Path
import pytest

from newsroom.production import (
    GateDecision,
    GateDecisionStatus,
    GateType,
    NewsroomOrchestrator,
    ProductionRunConfig,
    ProductionState,
)
from video.rendering.models import RenderPlan, RenderResult, RenderStatus
from video.visuals.generation.models import (
    GeneratedCandidate,
    VisualGenerationRequest,
)
from video.visuals.generation.policy import VisualReviewPolicy
from video.visuals.generation.provider import VisualGenerationProvider
from video.visuals.generation.service import VisualAssetGenerationService
from video.visuals.library import VisualAssetLibrary
from video.visuals.models import ApprovalStatus


class StubRenderingService:
    """Deterministic offline stub for VideoRenderingService."""

    def render(self, plan: RenderPlan, output_path: Path | str, timeout_seconds: float = 180.0) -> RenderResult:
        out = Path(output_path)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(b"STUB_RENDERED_MP4")
        return RenderResult(
            request_id=f"STUB_{plan.plan_id}",
            story_id=plan.story_id,
            status=RenderStatus.SUCCESS,
            output_path=out,
            duration_ms=plan.timeline.total_duration_ms,
        )


class AlwaysFailingProvider(VisualGenerationProvider):
    """Provider that generates zero valid candidates by producing invalid image files."""

    def __init__(self, output_dir: Path):
        self.output_dir = output_dir

    @property
    def provider_name(self) -> str:
        return "AlwaysFailingProvider"

    def generate(self, request: VisualGenerationRequest) -> list[GeneratedCandidate]:
        results = []
        for i in range(request.desired_valid_candidates):
            bad_path = self.output_dir / f"corrupt_{request.generation_attempt}_{i}.png"
            bad_path.write_bytes(b"NOT_A_VALID_IMAGE_FILE")
            results.append(
                GeneratedCandidate(
                    candidate_id=f"FAIL_{request.generation_attempt}_{i}",
                    request_id=request.request_id,
                    image_path=bad_path,
                    image_sha256="corrupt_hash",
                    dimensions=(100, 100),
                    has_transparency=False,
                    provider_name=self.provider_name,
                    model_name="failing-v1",
                    generation_attempt=request.generation_attempt,
                )
            )
        return results


def test_end_to_end_orchestrator_visual_generation_auto_approved(tmp_path: Path):
    """Test 1: Full cycle automated production with 6D auto-generation & approval."""
    config = ProductionRunConfig(
        use_mock_data=True,
        use_live_llm=False,
        auto_approve_editorial=True,
        auto_approve_media=True,
        visual_review_policy=VisualReviewPolicy.AUTO_APPROVE_TOP_CURATED,
        publish_target="local_archive",
        output_dir=tmp_path / "artifacts",
    )

    stub_renderer = StubRenderingService()
    # Seed library with canonical reference masters only (expressions unseeded so 6D generates them)
    library = VisualAssetLibrary(storage_dir=tmp_path / "lib")
    library.seed_foundation_assets(include_expressions=False)

    gen_service = VisualAssetGenerationService(
        asset_library=library,
        output_dir=tmp_path / "candidates",
    )

    orchestrator = NewsroomOrchestrator(
        rendering_service=stub_renderer,
        visual_library=library,
        visual_generation_service=gen_service,
        default_config=config,
    )

    run = orchestrator.run_cycle(
        topic="Breakthrough in Quantum Computing",
        editorial_direction="Satirical breakdown of quantum hype vs reality",
        config=config,
    )

    # Invariants
    assert run.state == ProductionState.PUBLISHED
    assert run.failure_stage is None
    assert run.error_message is None
    assert run.artifacts.visual_resolution_status == "ALL_RESOLVED"
    assert run.artifacts.rendered_video_path is not None
    assert Path(run.artifacts.rendered_video_path).exists()

    # Verify state transitions include visual generation and resolution
    states = [t.to_state for t in run.state_history]
    assert ProductionState.VISUALIZED in states
    assert ProductionState.ASSETS_RESOLVED in states
    assert ProductionState.RENDER_PLANNED in states
    assert ProductionState.RENDERED in states
    assert ProductionState.PUBLISHED in states

    # Verify that character expressions were generated by 6D and registered as APPROVED in 6B library
    generated_expressions = [a for a in library.list_assets() if "EXPR" in a.asset_id]
    assert len(generated_expressions) > 0
    for asset in generated_expressions:
        assert asset.status == ApprovalStatus.APPROVED
        assert asset.asset_path.exists()
        assert asset.provenance.generation_method.startswith("PHASE_6D_")
        assert asset.provenance.profile_id == "NEWSROOM_BROADCAST_V1"
        assert asset.provenance.strategy_version == "v1.0.0"
        assert len(asset.provenance.prompt_hash) == 64


def test_orchestrator_pauses_at_visual_review_and_resumes(tmp_path: Path):
    """Test 2: Pausing cleanly at VISUAL_REVIEW under ALWAYS_PAUSE_FOR_HUMAN and resuming safely."""
    config = ProductionRunConfig(
        use_mock_data=True,
        use_live_llm=False,
        auto_approve_editorial=True,
        auto_approve_media=True,
        visual_review_policy=VisualReviewPolicy.ALWAYS_PAUSE_FOR_HUMAN,
        publish_target="local_archive",
        output_dir=tmp_path / "artifacts",
    )

    stub_renderer = StubRenderingService()
    library = VisualAssetLibrary(storage_dir=tmp_path / "lib")
    library.seed_foundation_assets(include_expressions=False)

    gen_service = VisualAssetGenerationService(
        asset_library=library,
        output_dir=tmp_path / "candidates",
    )

    orchestrator = NewsroomOrchestrator(
        rendering_service=stub_renderer,
        visual_library=library,
        visual_generation_service=gen_service,
        default_config=config,
    )

    run = orchestrator.run_cycle(
        topic="Government Bans Coffee",
        editorial_direction="Satirical panic across the nation",
        config=config,
    )

    # Verify paused safely at VISUAL_REVIEW gate
    assert run.state == ProductionState.VISUAL_REVIEW
    assert run.visual_gate_decision is not None
    assert run.visual_gate_decision.status == GateDecisionStatus.PENDING
    assert run.visual_gate_decision.gate_type == GateType.VISUAL_ASSET
    assert run.failure_stage is None
    assert run.error_message is None

    # Invariant: downstream rendering not executed yet
    assert run.artifacts.render_plan_id is None
    assert run.artifacts.rendered_video_path is None

    # Resume with human visual gate approval
    resume_decision = GateDecision(
        gate_type=GateType.VISUAL_ASSET,
        status=GateDecisionStatus.APPROVED,
        reviewer="visual_art_director",
        decision_notes="All candidate assets meet character consistency standards.",
    )

    resumed_run = orchestrator.resume_run(run.run_id, resume_decision, config=config)

    # Verify publication completed without re-running upstream
    assert resumed_run.state == ProductionState.PUBLISHED
    assert resumed_run.visual_gate_decision.reviewer == "visual_art_director"
    assert resumed_run.visual_gate_decision.status == GateDecisionStatus.APPROVED
    assert resumed_run.artifacts.rendered_video_path is not None


def test_orchestrator_visual_gate_rejection(tmp_path: Path):
    """Test 3: Human rejection at VISUAL_REVIEW transitions to FAILED_ASSET_RESOLUTION."""
    config = ProductionRunConfig(
        use_mock_data=True,
        auto_approve_editorial=True,
        visual_review_policy=VisualReviewPolicy.ALWAYS_PAUSE_FOR_HUMAN,
        output_dir=tmp_path / "artifacts",
    )

    library = VisualAssetLibrary(storage_dir=tmp_path / "lib")
    library.seed_foundation_assets(include_expressions=False)

    gen_service = VisualAssetGenerationService(
        asset_library=library,
        output_dir=tmp_path / "candidates",
    )
    orchestrator = NewsroomOrchestrator(
        visual_library=library,
        visual_generation_service=gen_service,
        default_config=config,
    )

    run = orchestrator.run_cycle(topic="Robots Demand Overtime", config=config)
    assert run.state == ProductionState.VISUAL_REVIEW

    reject_decision = GateDecision(
        gate_type=GateType.VISUAL_ASSET,
        status=GateDecisionStatus.REJECTED,
        reviewer="brand_lead",
        decision_notes="Facial proportions violate style guide constraints.",
    )

    failed_run = orchestrator.resume_run(run.run_id, reject_decision, config=config)
    assert failed_run.state == ProductionState.FAILED_ASSET_RESOLUTION
    assert failed_run.failure_stage == ProductionState.VISUAL_REVIEW.value
    assert "Facial proportions violate style guide constraints." in failed_run.error_message


def test_orchestrator_zero_valid_candidates_failure(tmp_path: Path):
    """Test 4: Zero valid candidates from provider transitions cleanly to FAILED_ASSET_RESOLUTION."""
    config = ProductionRunConfig(
        use_mock_data=True,
        auto_approve_editorial=True,
        visual_review_policy=VisualReviewPolicy.AUTO_APPROVE_TOP_CURATED,
        output_dir=tmp_path / "artifacts",
    )

    library = VisualAssetLibrary(storage_dir=tmp_path / "lib")
    library.seed_foundation_assets(include_expressions=False)

    failing_provider = AlwaysFailingProvider(output_dir=tmp_path / "candidates")
    gen_service = VisualAssetGenerationService(
        asset_library=library,
        provider=failing_provider,
        output_dir=tmp_path / "candidates",
    )
    orchestrator = NewsroomOrchestrator(
        visual_library=library,
        visual_generation_service=gen_service,
        default_config=config,
    )

    run = orchestrator.run_cycle(topic="Zero Valid Candidates Test", config=config)
    assert run.state == ProductionState.FAILED_ASSET_RESOLUTION
    assert run.failure_stage == ProductionState.VISUALIZED.value
    assert "zero valid candidates produced" in run.error_message
