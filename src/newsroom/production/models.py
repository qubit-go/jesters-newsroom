"""Data contracts for Phase 8 — Jester's Newsroom: End-to-End Production Orchestration.

Architectural Principles:
- run_id uniquely identifies one execution instance. It is not an artifact identity.
- NewsroomRun stores lean RunArtifactReferences (IDs, paths, statuses), not giant duplicated payloads.
- GateDecision explicitly captures GateType, GateDecisionStatus (PENDING, APPROVED, REJECTED),
  reviewer, and decision notes.
- A pending gate is a valid paused execution state, not a failure state.
- ProductionRunConfig decouples execution parameters from orchestrator method signatures.
"""
from datetime import datetime, timezone
from enum import Enum
from pathlib import Path
from typing import Any
from pydantic import BaseModel, ConfigDict, Field

from newsroom.models import ClaimVerificationStatus
from video.visuals.generation.policy import VisualReviewPolicy


class GateType(str, Enum):
    """Classification of production approval gate."""
    EDITORIAL = "editorial"
    VISUAL_ASSET = "visual_asset"
    FINAL_MEDIA = "final_media"


class GateDecisionStatus(str, Enum):
    """Outcome of an approval gate evaluation."""
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"


class GateDecision(BaseModel):
    """Structured decision recorded at an approval gate."""
    model_config = ConfigDict(frozen=True)

    gate_type: GateType
    status: GateDecisionStatus
    reviewer: str = Field(..., min_length=1)
    decision_notes: str = ""
    timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class RunArtifactReferences(BaseModel):
    """Lean, non-duplicative pointers to run artifacts produced across phases."""
    model_config = ConfigDict(frozen=True)

    research_report_ids: list[str] = Field(default_factory=list)
    senior_report_id: str | None = None
    jester_report_id: str | None = None
    video_script_id: str | None = None
    audio_manifest_path: Path | None = None
    story_visual_plan_id: str | None = None
    visual_resolution_status: str | None = None
    render_plan_id: str | None = None
    rendered_video_path: Path | None = None
    publication_package_id: str | None = None


class ProductionState(str, Enum):
    """Explicit lifecycle states for a NewsroomRun."""
    # Discovery & Story Selection
    DISCOVERED = "discovered"
    SELECTED = "selected"

    # Upstream Intelligence (CrewAI)
    RESEARCHED = "researched"
    SYNTHESIZED = "synthesized"
    SCRIPTED = "scripted"

    # Editorial Gate (Gate Activity & Approval)
    EDITORIAL_REVIEW = "editorial_review"
    APPROVED = "approved"

    # Deterministic Media Production
    AUDIO_SYNTHESIZED = "audio_synthesized"
    VISUALIZED = "visualized"
    VISUAL_REVIEW = "visual_review"
    ASSETS_RESOLVED = "assets_resolved"
    RENDER_PLANNED = "render_planned"
    RENDERED = "rendered"

    # Final Media Gate & Publication
    FINAL_REVIEW = "final_review"
    PUBLICATION_READY = "publication_ready"
    PUBLISHED = "published"

    # Stage-Specific Failure States
    FAILED_DISCOVERY = "failed_discovery"
    FAILED_RESEARCH = "failed_research"
    FAILED_EDITORIAL = "failed_editorial"
    FAILED_AUDIO = "failed_audio"
    FAILED_VISUAL_PLANNING = "failed_visual_planning"
    FAILED_ASSET_RESOLUTION = "failed_asset_resolution"
    FAILED_RENDER_PLANNING = "failed_render_planning"
    FAILED_RENDER = "failed_render"
    FAILED_REVIEW = "failed_review"
    FAILED_PUBLICATION = "failed_publication"


class StateTransitionRecord(BaseModel):
    """Audit record capturing an individual lifecycle transition."""
    model_config = ConfigDict(frozen=True)

    from_state: ProductionState
    to_state: ProductionState
    timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    reason: str = ""


class NewsroomRun(BaseModel):
    """Durable record of a single newsroom production run.

    Invariants:
    - run_id uniquely identifies one execution instance. It is not an artifact identity.
    - Does not store heavy duplicated artifact payloads, only lean RunArtifactReferences.
    - PENDING gate decisions represent safe pauses; failure_stage and error_message remain None.
    """
    model_config = ConfigDict(frozen=True)

    run_id: str = Field(..., description="Unique execution instance identifier.")
    topic: str = Field(..., min_length=1)
    editorial_direction: str = Field(..., min_length=1)
    state: ProductionState = Field(default=ProductionState.DISCOVERED)
    state_history: list[StateTransitionRecord] = Field(default_factory=list)
    artifacts: RunArtifactReferences = Field(default_factory=RunArtifactReferences)
    editorial_gate_decision: GateDecision | None = None
    visual_gate_decision: GateDecision | None = None
    final_review_decision: GateDecision | None = None
    failure_stage: str | None = None
    error_message: str | None = None
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class ProductionRunConfig(BaseModel):
    """Configuration governing an individual newsroom production run."""
    model_config = ConfigDict(frozen=True)

    use_mock_data: bool = Field(default=True, description="Use deterministic mock research/audio for CI/testing.")
    use_live_llm: bool = Field(default=False, description="Enable live CrewAI LLM generation.")
    auto_approve_editorial: bool = Field(default=False, description="Automatically grant editorial approval if validation passes.")
    auto_approve_media: bool = Field(default=False, description="Automatically grant final media approval if render succeeds.")
    auto_approve_visuals: bool = Field(default=False, description="Backwards-compatible toggle to auto-approve generated visual assets.")
    visual_review_policy: VisualReviewPolicy = Field(
        default=VisualReviewPolicy.ALWAYS_PAUSE_FOR_HUMAN,
        description="Explicit review policy for newly generated visual assets.",
    )
    desired_valid_candidates: int = Field(default=2, description="Target valid candidates per missing asset.")
    publish_target: str | None = Field(default=None, description="'local_archive' or None (stops at PUBLICATION_READY).")
    output_dir: Path = Field(default=Path("artifacts/runs"))
    render_timeout_seconds: float = Field(default=900.0, description="Timeout for video rendering in seconds.")
