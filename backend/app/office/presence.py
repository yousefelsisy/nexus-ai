"""Presence: Derive employee presence from real task state."""

from typing import List, Optional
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
    current_task: Optional[CurrentTaskInfo] = None
    model_name: Optional[str] = None


def derive_task_status_to_office_status(task_status: str, employee_status: str) -> tuple[str, str]:
    """Map task status to office presence status.
    Returns (status_code, status_text_arabic).

    Task statuses: draft, queued, running, waiting_for_approval, waiting_for_input,
                   blocked, completed, failed, cancelled

    Office presence statuses: working, waiting_approval, waiting_input, blocked, idle
    """
    if employee_status == "archived":
        return "idle", "مؤرشف"
    if employee_status == "inactive":
        return "idle", "غير نشط"

    if task_status == TaskStatusValues.RUNNING:
        return "working", "يعمل"
    if task_status == TaskStatusValues.WAITING_FOR_APPROVAL:
        return "waiting_approval", "ينتظر الموافقة"
    if task_status == TaskStatusValues.WAITING_FOR_INPUT:
        return "waiting_input", "ينتظر المدخلات"
    if task_status == TaskStatusValues.BLOCKED:
        return "blocked", "ممنوع"
    if task_status == TaskStatusValues.FAILED:
        return "idle", "فشل"
    if task_status == TaskStatusValues.CANCELLED:
        return "idle", "ملغى"
    if task_status == TaskStatusValues.COMPLETED:
        return "idle", "مكتمل"

    # For draft, queued - task not yet started
    return "idle", "في الانتظار"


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


# Mapping from task status to Arabic status text
TASK_STATUS_ARABIC = {
    TaskStatusValues.DRAFT: "مسودة",
    TaskStatusValues.QUEUED: "في الانتظار",
    TaskStatusValues.RUNNING: "يعمل",
    TaskStatusValues.WAITING_FOR_APPROVAL: "ينتظر الموافقة",
    TaskStatusValues.WAITING_FOR_INPUT: "ينتظر المدخلات",
    TaskStatusValues.BLOCKED: "ممنوع",
    TaskStatusValues.COMPLETED: "مكتمل",
    TaskStatusValues.FAILED: "فشل",
    TaskStatusValues.CANCELLED: "ملغى",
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
        return "idle", "مؤرشف" if employee_status == "archived" else "غير نشط"

    presence_status = TASK_TO_PRESENCE.get(task_status, "idle")
    status_text = TASK_STATUS_ARABIC.get(task_status, "محاولة")
    return presence_status, status_text