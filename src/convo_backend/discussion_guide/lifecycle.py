"""
discussion_guide.workflow
=========================

Finite State Machine (FSM) implementation for DiscussionGuide.

Lifecycle:

    DRAFT -> IN_REVIEW -> APPROVED -> APPLIED

Design Goals
------------
- Explicit transition matrix
- Illegal transition detection
- Immutable terminal state
- Centralized domain enforcement
- No persistence or service logic
"""

from functools import wraps
from typing import Callable, Dict, Set

from convo_backend.discussion_guide.models import (
    DiscussionGuide,
    WorkflowState,
    WorkflowTransitionRecord,
)


# ============================================================
# Exceptions
# ============================================================


class WorkflowTransitionError(Exception):
    """
    Raised when an invalid state transition is attempted.
    """

    pass


# ============================================================
# Decorators
# ============================================================


def requires_state(required_state: WorkflowState):
    """
    Decorator enforcing that a guide must be in a specific state
    before executing a function.

    Intended for service-layer operations.
    """

    def decorator(func: Callable):
        @wraps(func)
        def wrapper(guide: DiscussionGuide, *args, **kwargs):
            if guide.workflow_state != required_state:
                raise WorkflowTransitionError(
                    f"Operation requires state {required_state.value}, "
                    f"but current state is {guide.workflow_state.value}."
                )
            return func(guide, *args, **kwargs)

        return wrapper

    return decorator


# ============================================================
# State Transition Matrix (Explicit FSM)
# ============================================================

_ALLOWED_TRANSITIONS: Dict[WorkflowState, Set[WorkflowState]] = {
    WorkflowState.DRAFT: {WorkflowState.IN_REVIEW},
    WorkflowState.IN_REVIEW: {WorkflowState.APPROVED},
    WorkflowState.APPROVED: {WorkflowState.APPLIED},
    WorkflowState.APPLIED: set(),  # terminal state
}


# ============================================================
# Transition Validation
# ============================================================


def can_transition(
    current_state: WorkflowState,
    target_state: WorkflowState,
) -> bool:
    """
    Check whether a transition is allowed.

    Does not mutate state.
    """

    allowed_targets = _ALLOWED_TRANSITIONS.get(current_state, set())
    return target_state in allowed_targets


# ============================================================
# Core Transition Engine
# ============================================================


def transition_to(
    guide: DiscussionGuide,
    target_state: WorkflowState,
) -> None:
    """
    Transition guide to a new workflow state.

    Validation occurs BEFORE mutation.
    """

    current_state = guide.workflow_state

    # Terminal protection
    if current_state == WorkflowState.APPLIED:
        raise WorkflowTransitionError(
            "APPLIED guides are immutable and cannot transition."
        )

    if not can_transition(current_state, target_state):
        raise WorkflowTransitionError(
            f"Invalid transition from {current_state.value} "
            f"to {target_state.value}."
        )

    # Record transition
    guide.workflow_history.append(
        WorkflowTransitionRecord(current_state, target_state)
    )

    # Mutate state
    guide.workflow_state = target_state


# ============================================================
# Public Transition Helpers
# ============================================================


def move_to_review(guide: DiscussionGuide) -> None:
    """
    Transition DRAFT -> IN_REVIEW.
    """

    transition_to(guide, WorkflowState.IN_REVIEW)


def approve_guide(guide: DiscussionGuide) -> None:
    """
    Transition IN_REVIEW -> APPROVED.
    """

    transition_to(guide, WorkflowState.APPROVED)


def apply_guide(guide: DiscussionGuide) -> None:
    """
    Transition APPROVED -> APPLIED.
    """

    transition_to(guide, WorkflowState.APPLIED)


# ============================================================
# Editing Guard
# ============================================================


def ensure_editable(guide: DiscussionGuide) -> None:
    """
    Only guides in DRAFT state can be edited.

    IN_REVIEW, APPROVED, and APPLIED are locked.
    """

    if guide.workflow_state != WorkflowState.DRAFT:
        raise WorkflowTransitionError(
            f"Guide cannot be edited in state "
            f"{guide.workflow_state.value}."
        )