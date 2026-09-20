"""Lifecycle state machine and transition engine for Phase 8.

Guarantees:
- Validates all state transitions against an explicit transition graph.
- Invalid state transitions raise InvalidStateTransitionError.
- Tracks transition history on NewsroomRun with timestamps and reasons.
- Produces a new immutable NewsroomRun instance upon transition.
"""
from datetime import datetime, timezone
from newsroom.production.models import (
    NewsroomRun,
    ProductionState,
    StateTransitionRecord,
)


class InvalidStateTransitionError(ValueError):
    """Raised when an illegal lifecycle state transition is attempted."""
    pass


VALID_TRANSITIONS: dict[ProductionState, set[ProductionState]] = {
    ProductionState.DISCOVERED: {
        ProductionState.SELECTED,
        ProductionState.FAILED_DISCOVERY,
    },
    ProductionState.SELECTED: {
        ProductionState.RESEARCHED,
        ProductionState.FAILED_RESEARCH,
    },
    ProductionState.RESEARCHED: {
        ProductionState.SYNTHESIZED,
        ProductionState.FAILED_RESEARCH,
    },
    ProductionState.SYNTHESIZED: {
        ProductionState.SCRIPTED,
        ProductionState.FAILED_EDITORIAL,
    },
    ProductionState.SCRIPTED: {
        ProductionState.EDITORIAL_REVIEW,
        ProductionState.FAILED_EDITORIAL,
    },
    ProductionState.EDITORIAL_REVIEW: {
        ProductionState.APPROVED,
        ProductionState.FAILED_EDITORIAL,
        ProductionState.FAILED_REVIEW,
    },
    ProductionState.APPROVED: {
        ProductionState.AUDIO_SYNTHESIZED,
        ProductionState.FAILED_AUDIO,
    },
    ProductionState.AUDIO_SYNTHESIZED: {
        ProductionState.VISUALIZED,
        ProductionState.FAILED_VISUAL_PLANNING,
    },
    ProductionState.VISUALIZED: {
        ProductionState.ASSETS_RESOLVED,
        ProductionState.VISUAL_REVIEW,
        ProductionState.FAILED_VISUAL_PLANNING,
        ProductionState.FAILED_ASSET_RESOLUTION,
    },
    ProductionState.VISUAL_REVIEW: {
        ProductionState.ASSETS_RESOLVED,
        ProductionState.FAILED_ASSET_RESOLUTION,
        ProductionState.FAILED_REVIEW,
    },
    ProductionState.ASSETS_RESOLVED: {
        ProductionState.RENDER_PLANNED,
        ProductionState.FAILED_RENDER_PLANNING,
    },
    ProductionState.RENDER_PLANNED: {
        ProductionState.RENDERED,
        ProductionState.FAILED_RENDER,
        ProductionState.FAILED_RENDER_PLANNING,
    },
    ProductionState.RENDERED: {
        ProductionState.FINAL_REVIEW,
        ProductionState.FAILED_RENDER,
    },
    ProductionState.FINAL_REVIEW: {
        ProductionState.PUBLICATION_READY,
        ProductionState.FAILED_REVIEW,
    },
    ProductionState.PUBLICATION_READY: {
        ProductionState.PUBLISHED,
        ProductionState.FAILED_PUBLICATION,
    },
    # Terminal / Failure states have no outgoing transitions by default
    ProductionState.PUBLISHED: set(),
    ProductionState.FAILED_DISCOVERY: set(),
    ProductionState.FAILED_RESEARCH: set(),
    ProductionState.FAILED_EDITORIAL: set(),
    ProductionState.FAILED_AUDIO: set(),
    ProductionState.FAILED_VISUAL_PLANNING: set(),
    ProductionState.FAILED_ASSET_RESOLUTION: set(),
    ProductionState.FAILED_RENDER_PLANNING: set(),
    ProductionState.FAILED_RENDER: set(),
    ProductionState.FAILED_REVIEW: set(),
    ProductionState.FAILED_PUBLICATION: set(),
}


def can_transition(from_state: ProductionState, to_state: ProductionState) -> bool:
    """Return True if transition from from_state to to_state is valid."""
    allowed = VALID_TRANSITIONS.get(from_state, set())
    return to_state in allowed


def transition_to(
    run: NewsroomRun,
    to_state: ProductionState,
    reason: str = "",
    failure_stage: str | None = None,
    error_message: str | None = None,
) -> NewsroomRun:
    """Transition a NewsroomRun to a new lifecycle state.

    Raises:
        InvalidStateTransitionError: If the transition is not allowed by VALID_TRANSITIONS.
    """
    if not can_transition(run.state, to_state):
        raise InvalidStateTransitionError(
            f"Cannot transition NewsroomRun from '{run.state.value}' to '{to_state.value}'."
        )

    now = datetime.now(timezone.utc)
    record = StateTransitionRecord(
        from_state=run.state,
        to_state=to_state,
        timestamp=now,
        reason=reason,
    )

    update_payload = {
        "state": to_state,
        "state_history": [*run.state_history, record],
        "updated_at": now,
    }

    if failure_stage is not None:
        update_payload["failure_stage"] = failure_stage
    if error_message is not None:
        update_payload["error_message"] = error_message

    return run.model_copy(update=update_payload)
