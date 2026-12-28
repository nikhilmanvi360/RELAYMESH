"""Explicit finite-state machine for RelayMesh collaborative runs."""

from __future__ import annotations

from app.core.schemas import RunState

ALLOWED_TRANSITIONS: dict[RunState, frozenset[RunState]] = {
    "draft": frozenset({"discovering", "cancelled"}),
    "discovering": frozenset({"awaiting_approval", "failed", "cancelled"}),
    "awaiting_approval": frozenset({"running", "cancelled"}),
    "running": frozenset({"paused", "evaluating", "failed", "cancelled", "needs_review"}),
    "paused": frozenset({"running", "cancelled"}),
    "evaluating": frozenset({"succeeded", "failed", "needs_review", "cancelled"}),
    "succeeded": frozenset(),
    "failed": frozenset(),
    "needs_review": frozenset({"succeeded", "failed", "cancelled"}),
    "cancelled": frozenset(),
}

TERMINAL_STATES: frozenset[RunState] = frozenset({"succeeded", "failed", "cancelled"})


class InvalidTransitionError(ValueError):
    """Raised when an invalid run state transition is attempted."""


def assert_transition(current: RunState, target: RunState) -> None:
    if target not in ALLOWED_TRANSITIONS[current]:
        raise InvalidTransitionError(
            f"Cannot transition run state from '{current}' to '{target}'."
        )


def is_terminal(state: RunState) -> bool:
    return state in TERMINAL_STATES
