"""Task status state machine and lifecycle management.

Implements the canonical status vocabulary and transition rules.
All invalid transitions return HTTP 409 Conflict.
"""

from enum import Enum
from typing import Optional


class TaskStatus(str, Enum):
    DRAFT = "draft"
    QUEUED = "queued"
    RUNNING = "running"
    WAITING_FOR_APPROVAL = "waiting_for_approval"
    WAITING_FOR_INPUT = "waiting_for_input"
    BLOCKED = "blocked"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


# Allowed transitions: from_status -> set of allowed to_status
ALLOWED_TRANSITIONS: dict[TaskStatus, set[TaskStatus]] = {
    TaskStatus.DRAFT: {TaskStatus.QUEUED, TaskStatus.CANCELLED},
    TaskStatus.QUEUED: {TaskStatus.RUNNING, TaskStatus.CANCELLED, TaskStatus.BLOCKED},
    TaskStatus.RUNNING: {
        TaskStatus.COMPLETED,
        TaskStatus.FAILED,
        TaskStatus.CANCELLED,
        TaskStatus.WAITING_FOR_APPROVAL,
        TaskStatus.WAITING_FOR_INPUT,
        TaskStatus.BLOCKED,
    },
    TaskStatus.WAITING_FOR_APPROVAL: {TaskStatus.RUNNING, TaskStatus.CANCELLED},
    TaskStatus.WAITING_FOR_INPUT: {TaskStatus.RUNNING, TaskStatus.CANCELLED},
    TaskStatus.BLOCKED: {TaskStatus.QUEUED, TaskStatus.RUNNING, TaskStatus.CANCELLED, TaskStatus.FAILED},
    TaskStatus.COMPLETED: set(),  # Terminal state
    TaskStatus.FAILED: set(),  # Terminal state
    TaskStatus.CANCELLED: set(),  # Terminal state
}


def is_valid_transition(from_status: TaskStatus, to_status: TaskStatus) -> bool:
    """Check if a status transition is valid."""
    if from_status not in ALLOWED_TRANSITIONS:
        return False
    return to_status in ALLOWED_TRANSITIONS[from_status]


def get_valid_transitions(from_status: TaskStatus) -> set[TaskStatus]:
    """Get all valid target statuses for a given status."""
    return ALLOWED_TRANSITIONS.get(from_status, set())


class StateMachine:
    """Task state machine with validation."""

    def __init__(self, current_status: TaskStatus):
        self.current_status = current_status

    def can_transition_to(self, new_status: TaskStatus) -> bool:
        """Check if transition from current to new status is valid."""
        return is_valid_transition(self.current_status, new_status)

    def transition(self, new_status: TaskStatus) -> TaskStatus:
        """Transition to new status. Raises ValueError if invalid."""
        if not self.can_transition_to(new_status):
            valid = get_valid_transitions(self.current_status)
            valid_names = [s.value for s in valid]
            raise ValueError(
                f"Invalid transition from '{self.current_status.value}' to '{new_status.value}'. "
                f"Valid transitions: {valid_names}"
            )
        self.current_status = new_status
        return new_status

    def can_cancel(self) -> bool:
        """Check if task can be cancelled from current status."""
        return TaskStatus.CANCELLED in get_valid_transitions(self.current_status)

    def can_pause_for_approval(self) -> bool:
        """Check if task can be paused for manual approval."""
        return TaskStatus.RUNNING in get_valid_transitions(self.current_status)

    def can_resume_from_approval(self) -> bool:
        """Check if task can resume from waiting for approval."""
        return TaskStatus.WAITING_FOR_APPROVAL in get_valid_transitions(self.current_status)

    def can_resume_from_input(self) -> bool:
        """Check if task can resume from waiting for input."""
        return TaskStatus.WAITING_FOR_INPUT in get_valid_transitions(self.current_status)


def validate_transition(from_status: str, to_status: str) -> tuple[bool, Optional[str]]:
    """
    Validate a status transition.
    Returns (is_valid, error_message).
    """
    try:
        from_enum = TaskStatus(from_status)
        to_enum = TaskStatus(to_status)
    except ValueError:
        return False, f"Invalid status value"

    if from_status == to_status:
        return True, None

    if not is_valid_transition(from_enum, to_enum):
        valid = get_valid_transitions(from_enum)
        valid_names = [s.value for s in valid]
        return False, (
            f"Invalid transition from '{from_status}' to '{to_status}'. "
            f"Valid transitions: {valid_names}"
        )

    return True, None