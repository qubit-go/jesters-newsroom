"""Tests for Phase 8 End-to-End Newsroom Orchestrator."""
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


class StubRenderingService:
    """Offline stub for VideoRenderingService that creates dummy video output."""

    def render(self, plan: RenderPlan, output_path: Path | str, timeout_seconds: float = 180.0) -> RenderResult:
        out = Path(output_path)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(b"STUB_MP4_CONTENT")
        return RenderResult(
            request_id=f"STUB_{plan.plan_id}",
            story_id=plan.story_id,
            status=RenderStatus.SUCCESS,
            output_path=out,
            duration_ms=plan.timeline.total_duration_ms,
        )


def test_full_cycle_automated_approval(tmp_path: Path):
    """Test a complete automated run from discovery to publication."""
    config = ProductionRunConfig(
        use_mock_data=True,
        use_live_llm=False,
        auto_approve_editorial=True,
        auto_approve_media=True,
        publish_target="local_archive",
        output_dir=tmp_path / "artifacts",
    )

    stub_renderer = StubRenderingService()
    orchestrator = NewsroomOrchestrator(
        rendering_service=stub_renderer,
        default_config=config,
    )

    run = orchestrator.run_cycle(
        topic="Breakthrough in Quantum Computing",
        editorial_direction="Satirical breakdown of quantum hype vs reality",
        config=config,
    )

    # Verify final published state
    assert run.state == ProductionState.PUBLISHED
    assert run.failure_stage is None
    assert run.error_message is None

    # Verify all artifacts are referenced (lean references)
    assert len(run.artifacts.research_report_ids) == 3
    assert run.artifacts.senior_report_id is not None
    assert run.artifacts.video_script_id is not None
    assert run.artifacts.audio_manifest_path is not None
    assert run.artifacts.story_visual_plan_id is not None
    assert run.artifacts.visual_resolution_status == "ALL_RESOLVED"
    assert run.artifacts.render_plan_id is not None
    assert run.artifacts.rendered_video_path is not None
    assert run.artifacts.publication_package_id is not None

    # Verify gate decisions recorded
    assert run.editorial_gate_decision is not None
    assert run.editorial_gate_decision.status == GateDecisionStatus.APPROVED
    assert run.final_review_decision is not None
    assert run.final_review_decision.status == GateDecisionStatus.APPROVED

    # Verify publication package and provenance in artifact store
    pkg = orchestrator.artifact_store.get(run.run_id, "publication_package")
    assert pkg is not None
    assert len(pkg.claims_provenance) > 0
    for prov in pkg.claims_provenance:
        assert prov.claim_id is not None
        assert prov.claim_text is not None
        assert prov.verification_status is not None

    # Verify state transition history
    state_names = [t.to_state for t in run.state_history]
    assert ProductionState.SELECTED in state_names
    assert ProductionState.RESEARCHED in state_names
    assert ProductionState.SYNTHESIZED in state_names
    assert ProductionState.SCRIPTED in state_names
    assert ProductionState.EDITORIAL_REVIEW in state_names
    assert ProductionState.APPROVED in state_names
    assert ProductionState.AUDIO_SYNTHESIZED in state_names
    assert ProductionState.VISUALIZED in state_names
    assert ProductionState.ASSETS_RESOLVED in state_names
    assert ProductionState.RENDER_PLANNED in state_names
    assert ProductionState.RENDERED in state_names
    assert ProductionState.FINAL_REVIEW in state_names
    assert ProductionState.PUBLICATION_READY in state_names
    assert ProductionState.PUBLISHED in state_names


def test_paused_at_editorial_review_and_resume(tmp_path: Path):
    """Test pausing cleanly at EDITORIAL_REVIEW and resuming safely without re-running upstream."""
    config = ProductionRunConfig(
        use_mock_data=True,
        use_live_llm=False,
        auto_approve_editorial=False,  # Pause at editorial gate
        auto_approve_media=True,
        publish_target="local_archive",
        output_dir=tmp_path / "artifacts",
    )

    stub_renderer = StubRenderingService()
    orchestrator = NewsroomOrchestrator(
        rendering_service=stub_renderer,
        default_config=config,
    )

    run = orchestrator.run_cycle(
        topic="Government Considers Banning Weekends",
        editorial_direction="Satirical outrage from overworked citizens",
        config=config,
    )

    # Verify paused at EDITORIAL_REVIEW
    assert run.state == ProductionState.EDITORIAL_REVIEW
    assert run.editorial_gate_decision is not None
    assert run.editorial_gate_decision.status == GateDecisionStatus.PENDING

    # Invariant: PENDING is NOT a failure
    assert run.failure_stage is None
    assert run.error_message is None

    # Verify downstream artifacts are not yet created
    assert run.artifacts.render_plan_id is None
    assert run.artifacts.rendered_video_path is None

    # Resume with human approval
    resume_decision = GateDecision(
        gate_type=GateType.EDITORIAL,
        status=GateDecisionStatus.APPROVED,
        reviewer="editor_in_chief",
        decision_notes="Approved for broadcast production.",
    )

    resumed_run = orchestrator.resume_run(run.run_id, resume_decision, config=config)

    assert resumed_run.state == ProductionState.PUBLISHED
    assert resumed_run.editorial_gate_decision.reviewer == "editor_in_chief"
    assert resumed_run.editorial_gate_decision.status == GateDecisionStatus.APPROVED
    assert resumed_run.artifacts.rendered_video_path is not None


def test_editorial_rejection(tmp_path: Path):
    """Test rejection at EDITORIAL_REVIEW transitions to FAILED_EDITORIAL."""
    config = ProductionRunConfig(
        use_mock_data=True,
        auto_approve_editorial=False,
        output_dir=tmp_path / "artifacts",
    )

    orchestrator = NewsroomOrchestrator(default_config=config)
    run = orchestrator.run_cycle(
        topic="Aliens Open Coffee Shop",
        editorial_direction="Tabloid silliness",
        config=config,
    )
    assert run.state == ProductionState.EDITORIAL_REVIEW

    reject_decision = GateDecision(
        gate_type=GateType.EDITORIAL,
        status=GateDecisionStatus.REJECTED,
        reviewer="legal_department",
        decision_notes="Libel risk and ungrounded speculation.",
    )

    failed_run = orchestrator.resume_run(run.run_id, reject_decision, config=config)
    assert failed_run.state == ProductionState.FAILED_EDITORIAL
    assert failed_run.failure_stage == ProductionState.EDITORIAL_REVIEW.value
    assert "Libel risk" in failed_run.error_message


def test_paused_at_final_review_and_resume(tmp_path: Path):
    """Test pausing at FINAL_REVIEW and resuming to publication."""
    config = ProductionRunConfig(
        use_mock_data=True,
        auto_approve_editorial=True,
        auto_approve_media=False,  # Pause at final media gate
        publish_target="local_archive",
        output_dir=tmp_path / "artifacts",
    )

    stub_renderer = StubRenderingService()
    orchestrator = NewsroomOrchestrator(
        rendering_service=stub_renderer,
        default_config=config,
    )

    run = orchestrator.run_cycle(
        topic="Electric Flying Bicycles",
        editorial_direction="Witty tech trends review",
        config=config,
    )

    # Paused at FINAL_REVIEW
    assert run.state == ProductionState.FINAL_REVIEW
    assert run.final_review_decision is not None
    assert run.final_review_decision.status == GateDecisionStatus.PENDING
    assert run.failure_stage is None
    assert run.error_message is None
    assert run.artifacts.rendered_video_path is not None

    # Resume with media approval
    media_approval = GateDecision(
        gate_type=GateType.FINAL_MEDIA,
        status=GateDecisionStatus.APPROVED,
        reviewer="broadcast_director",
        decision_notes="Video audio and visual quality approved.",
    )

    resumed_run = orchestrator.resume_run(run.run_id, media_approval, config=config)
    assert resumed_run.state == ProductionState.PUBLISHED
    assert resumed_run.artifacts.publication_package_id is not None


def test_final_review_rejection(tmp_path: Path):
    """Test rejection at FINAL_REVIEW transitions to FAILED_REVIEW."""
    config = ProductionRunConfig(
        use_mock_data=True,
        auto_approve_editorial=True,
        auto_approve_media=False,
        output_dir=tmp_path / "artifacts",
    )

    stub_renderer = StubRenderingService()
    orchestrator = NewsroomOrchestrator(
        rendering_service=stub_renderer,
        default_config=config,
    )

    run = orchestrator.run_cycle(topic="Space Tourism Review", config=config)
    assert run.state == ProductionState.FINAL_REVIEW

    reject_decision = GateDecision(
        gate_type=GateType.FINAL_MEDIA,
        status=GateDecisionStatus.REJECTED,
        reviewer="qa_inspector",
        decision_notes="Audio distortion detected in scene 3.",
    )

    failed_run = orchestrator.resume_run(run.run_id, reject_decision, config=config)
    assert failed_run.state == ProductionState.FAILED_REVIEW
    assert failed_run.failure_stage == ProductionState.FINAL_REVIEW.value
    assert "Audio distortion" in failed_run.error_message


def test_resumption_validation_rules(tmp_path: Path):
    """Verify strict validation and rejection rules for resume_run()."""
    config = ProductionRunConfig(
        use_mock_data=True,
        auto_approve_editorial=False,
        output_dir=tmp_path / "artifacts",
    )

    orchestrator = NewsroomOrchestrator(default_config=config)
    run = orchestrator.run_cycle(topic="Validation Invariants", config=config)
    assert run.state == ProductionState.EDITORIAL_REVIEW

    # 1. Non-existent run raises KeyError
    with pytest.raises(KeyError, match="not found"):
        orchestrator.resume_run(
            "NON_EXISTENT_RUN_ID",
            GateDecision(gate_type=GateType.EDITORIAL, status=GateDecisionStatus.APPROVED, reviewer="rev"),
        )

    # 2. Reject FINAL_MEDIA decision when awaiting EDITORIAL review
    with pytest.raises(ValueError, match="Cannot apply a FINAL_MEDIA gate decision"):
        orchestrator.resume_run(
            run.run_id,
            GateDecision(gate_type=GateType.FINAL_MEDIA, status=GateDecisionStatus.APPROVED, reviewer="rev"),
        )

    # 3. Reject duplicate decision after definitive resolution
    reject_decision = GateDecision(
        gate_type=GateType.EDITORIAL,
        status=GateDecisionStatus.REJECTED,
        reviewer="rev",
        decision_notes="Rejected",
    )
    failed_run = orchestrator.resume_run(run.run_id, reject_decision)
    assert failed_run.state == ProductionState.FAILED_EDITORIAL

    # Cannot resume from non-pending state (FAILED_EDITORIAL)
    with pytest.raises(ValueError, match="Resumption is only permitted from pending approval gates"):
        orchestrator.resume_run(
            run.run_id,
            GateDecision(gate_type=GateType.EDITORIAL, status=GateDecisionStatus.APPROVED, reviewer="rev"),
        )
