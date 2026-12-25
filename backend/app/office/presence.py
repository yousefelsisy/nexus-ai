"""Presence: Derive employee presence from real task state."""

from pydantic import BaseModel, ConfigDict


class CurrentTaskInfo(BaseModel):
    model_config = ConfigDict(protected_namespaces=())

    id: str
    title: str
    status: str


class PresenceItem(BaseModel):
    model_config = ConfigDict(protected_namespaces=())

    employee_id: str
    name: str
    title: str
    status: str
    status_text: str
    current_task: CurrentTaskInfo | None = None
    model_name: str | None = None


def derive_task_status_to_office_status(task_status: str, employee_status: str) -> tuple[str, str]:
    """Map task status to office presence status.
    Returns (status_code, status_text).

    Task statuses: draft, queued, running, waiting_for_approval, waiting_for_input,
                   blocked, completed, failed, cancelled

    Office presence statuses: working, waiting_approval, waiting_input, blocked, idle
    """
    if employee_status == "archived":
        return "idle", "Archived"
    if employee_status == "inactive":
        return "idle", "Inactive"

    if task_status == TaskStatusValues.RUNNING:
        return "working", "Working"
    if task_status == TaskStatusValues.WAITING_FOR_APPROVAL:
        return "waiting_approval", "Waiting for approval"
    if task_status == TaskStatusValues.WAITING_FOR_INPUT:
        return "waiting_input", "Waiting for input"
    if task_status == TaskStatusValues.BLOCKED:
        return "blocked", "Blocked"
    if task_status == TaskStatusValues.FAILED:
        return "idle", "Failed"
    if task_status == TaskStatusValues.CANCELLED:
        return "idle", "Cancelled"
    if task_status == TaskStatusValues.COMPLETED:
        return "idle", "Completed"

    # For draft, queued - task not yet started
    return "idle", "Queued"


class TaskStatusValues:
    DRAFT = "draft"
    QUEUED = "queued"
    RUNNING = "running"
    WAITING_FOR_APPROVAL = "waiting_for_approval"
    WAITING_FOR_INPUT = "waiting_for_input"
    BLOCKED = "blocked"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


# Mapping from task status to English status text
TASK_STATUS_TEXT = {
    TaskStatusValues.DRAFT: "Draft",
    TaskStatusValues.QUEUED: "Queued",
    TaskStatusValues.RUNNING: "Working",
    TaskStatusValues.WAITING_FOR_APPROVAL: "Waiting for approval",
    TaskStatusValues.WAITING_FOR_INPUT: "Waiting for input",
    TaskStatusValues.BLOCKED: "Blocked",
    TaskStatusValues.COMPLETED: "Completed",
    TaskStatusValues.FAILED: "Failed",
    TaskStatusValues.CANCELLED: "Cancelled",
}

# Mapping from task status to office presence status
TASK_TO_PRESENCE = {
    TaskStatusValues.RUNNING: "working",
    TaskStatusValues.WAITING_FOR_APPROVAL: "waiting_approval",
    TaskStatusValues.WAITING_FOR_INPUT: "waiting_input",
    TaskStatusValues.BLOCKED: "blocked",
    TaskStatusValues.FAILED: "idle",
    TaskStatusValues.CANCELLED: "idle",
    TaskStatusValues.COMPLETED: "idle",
    TaskStatusValues.DRAFT: "idle",
    TaskStatusValues.QUEUED: "idle",
}


def get_presence_status_from_task(task_status: str, employee_status: str = "active") -> tuple[str, str]:
    """Get office presence status and Arabic text from task status.

    If employee is archived/inactive, always returns idle status.
    """
    if employee_status in ("archived", "inactive"):
        return "idle", "Archived" if employee_status == "archived" else "Inactive"

    presence_status = TASK_TO_PRESENCE.get(task_status, "idle")
    status_text = TASK_STATUS_TEXT.get(task_status, "Queued")
    return presence_status, status_text
