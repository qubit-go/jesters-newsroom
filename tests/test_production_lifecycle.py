"""Unit tests for Phase 8 production lifecycle and state machine."""
import pytest
from pydantic import ValidationError

from newsroom.production.lifecycle import (
    InvalidStateTransitionError,
    can_transition,
    transition_to,
)
from newsroom.production.models import (
    GateDecision,
    GateDecisionStatus,
    GateType,
    NewsroomRun,
    ProductionRunConfig,
    ProductionState,
    RunArtifactReferences,
)


def create_test_run(state: ProductionState = ProductionState.DISCOVERED) -> NewsroomRun:
    return NewsroomRun(
        run_id="RUN_20260918_001",
        topic="Government Drone Regulation",
        editorial_direction="Focus on commercial airspace conflicts",
        state=state,
    )


def test_newsroom_run_initialization():
    run = create_test_run()
    assert run.run_id == "RUN_20260918_001"
    assert run.state == ProductionState.DISCOVERED
    assert len(run.state_history) == 0
    assert run.failure_stage is None
    assert run.error_message is None
    assert isinstance(run.artifacts, RunArtifactReferences)


def test_valid_lifecycle_transitions():
    run = create_test_run()
    assert can_transition(run.state, ProductionState.SELECTED) is True

    run = transition_to(run, ProductionState.SELECTED, reason="Story chosen")
    assert run.state == ProductionState.SELECTED
    assert len(run.state_history) == 1
    assert run.state_history[0].from_state == ProductionState.DISCOVERED
    assert run.state_history[0].to_state == ProductionState.SELECTED
    assert run.state_history[0].reason == "Story chosen"

    run = transition_to(run, ProductionState.RESEARCHED, reason="Junior research complete")
    assert run.state == ProductionState.RESEARCHED
    assert len(run.state_history) == 2


def test_invalid_lifecycle_transition_rejected():
    run = create_test_run(ProductionState.DISCOVERED)
    assert can_transition(run.state, ProductionState.RENDERED) is False

    with pytest.raises(InvalidStateTransitionError, match="Cannot transition NewsroomRun"):
        transition_to(run, ProductionState.RENDERED)


def test_stage_failure_transition():
    run = create_test_run(ProductionState.SELECTED)
    run_failed = transition_to(
        run,
        ProductionState.FAILED_RESEARCH,
        reason="Search provider timeout",
        failure_stage="research",
        error_message="Connection timed out after 30s",
    )
    assert run_failed.state == ProductionState.FAILED_RESEARCH
    assert run_failed.failure_stage == "research"
    assert run_failed.error_message == "Connection timed out after 30s"
    assert len(run_failed.state_history) == 1


def test_gate_decision_models():
    decision = GateDecision(
        gate_type=GateType.EDITORIAL,
        status=GateDecisionStatus.APPROVED,
        reviewer="chief_editor",
        decision_notes="Fact-checking complete and verified.",
    )
    assert decision.gate_type == GateType.EDITORIAL
    assert decision.status == GateDecisionStatus.APPROVED
    assert decision.reviewer == "chief_editor"

    # Immutability
    with pytest.raises(ValidationError):
        decision.status = GateDecisionStatus.REJECTED


def test_production_run_config():
    config = ProductionRunConfig()
    assert config.use_mock_data is True
    assert config.use_live_llm is False
    assert config.auto_approve_editorial is False
    assert config.auto_approve_media is False
    assert config.publish_target is None
