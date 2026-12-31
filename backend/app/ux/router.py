"""UX bundle API: live work status, last-day report, plan preview with
token/cost estimates, usage + remaining budget per model/employee, and
device sync (polling + SSE) for LAN clients.

Honesty rules baked into every contract here:
- Provider quota/remaining tokens are UNKNOWN (no provider exposes a
  balance through this app): always null + status "unknown", never a
  fabricated number. Only locally recorded usage and the locally
  configured budget are reported as numbers.
- Historical per-model usage groups by the model stamped on the task at
  run time (Task.provider_model_id). Tasks recorded before that stamp
  existed group under model_id=null ("unknown"), never under the
  employee's current model.
- Unknown model pricing => estimated/recorded cost is null or flagged
  incomplete, never silently $0. A known free model is $0 and says so.
- Usage scope is tasks only: chat/meeting token use is not recorded
  anywhere, so it is named as excluded instead of implied complete.

All endpoints are company-scoped and viewer+ (non-members get 404).
Sync endpoints work unchanged over the LAN server: same auth, the SSE
variant also accepts ?token= because EventSource cannot set headers.
"""

import asyncio
import base64
import binascii
import json
import math
import re
from collections import Counter, defaultdict
from datetime import UTC, date, datetime, time, timedelta

import structlog
from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictInt
from sqlalchemy import and_, func, or_, select

from app import db
from app.auth import get_current_user, get_current_user_from_token
from app.collab.permissions import CompanyRole, require_company_role
from app.costs.pricing import find_pricing_for_model
from app.db import User
from app.errors import NotFoundError, ValidationError
from app.features7.models import Notification
from app.features7.router import notification_public
from app.models.approval_request import ApprovalRequest
from app.models.company import Company
from app.models.employee import Employee
from app.models.provider_connection import ProviderConnection
from app.models.sync_tombstone import SyncTombstone
from app.models.task import Task, TaskStatus
from app.office.router import build_presence_snapshot
from app.text_validation import OptionalMultilineText

logger = structlog.get_logger()

router = APIRouter(tags=["ux"])

ALL_TASK_STATUSES = [s.value for s in TaskStatus]
ACTIVE_TASK_STATUSES = [
    TaskStatus.QUEUED.value,
    TaskStatus.RUNNING.value,
    TaskStatus.WAITING_FOR_APPROVAL.value,
    TaskStatus.WAITING_FOR_INPUT.value,
    TaskStatus.BLOCKED.value,
]
OPEN_TASK_STATUSES = [TaskStatus.DRAFT.value, *ACTIVE_TASK_STATUSES]
TERMINAL_TASK_STATUSES = [
    TaskStatus.COMPLETED.value,
    TaskStatus.FAILED.value,
    TaskStatus.CANCELLED.value,
]
# Default completion-token assumption, same as tasks/router.py run gate.
DEFAULT_COMPLETION_TOKENS = 2000


def _now() -> datetime:
    """Naive UTC, matching every stored timestamp in this codebase."""
    return datetime.now(UTC).replace(tzinfo=None)


def _iso(value: datetime | None) -> str | None:
    if value is None:
        return None
    return value.replace(tzinfo=None).isoformat() + "Z"


def _money(value: float | None) -> float | None:
    return None if value is None else round(float(value), 6)


def _provider_quota() -> dict:
    """Provider-side quota is not knowable from here; say so, with nulls."""
    return {
        "status": "unknown",
        "remaining_tokens": None,
        "remaining_requests": None,
        "note": (
            "Provider quota/balance is not exposed to NEXUS AI; only locally "
            "recorded usage and the locally configured budget are tracked."
        ),
    }


def _budget_public(company: Company) -> dict:
    budget = company.monthly_budget_usd
    spent = company.current_month_costs_usd or 0.0
    return {
        "monthly_budget_usd": _money(budget),
        "current_month_costs_usd": _money(spent),
        "total_costs_usd": _money(company.total_costs_usd or 0.0),
        # Null when no budget is configured: "unlimited" is a config
        # statement, not a remaining amount we can compute.
        "remaining_monthly_budget_usd": _money(budget - spent) if budget is not None else None,
        "budget_percent_used": round(spent / budget * 100, 2) if budget else None,
        "note": (
            "Remaining is the locally configured monthly budget minus locally "
            "recorded task costs; it is not a provider balance."
        ),
    }


def _employee_ref(employee: Employee | None) -> dict | None:
    if employee is None:
        return None
    return {
        "id": employee.id,
        "name": employee.name,
        "role": employee.role,
        "status": employee.status,
        "provider_connection_id": employee.provider_connection_id,
        "provider_model_id": employee.provider_model_id,
        "per_task_cap_usd": _money(employee.per_task_cap_usd),
    }


def _task_sync_public(task: Task) -> dict:
    return {
        "id": task.id,
        "company_id": task.company_id,
        "employee_id": task.employee_id,
        "title": task.title,
        "status": task.status,
        "provider_connection_id": task.provider_connection_id,
        "provider_model_id": task.provider_model_id,
        "prompt_tokens": task.prompt_tokens,
        "completion_tokens": task.completion_tokens,
        "cost_usd": _money(task.cost_usd),
        "approval_request_id": task.approval_request_id,
        "created_at": _iso(task.created_at),
        "updated_at": _iso(task.updated_at),
        "started_at": _iso(task.started_at),
        "finished_at": _iso(task.finished_at),
    }


def _approval_public(approval: ApprovalRequest) -> dict:
    return {
        "id": approval.id,
        "company_id": approval.company_id,
        "task_id": approval.task_id,
        "approval_type": approval.approval_type,
        "status": approval.status,
        "reason": approval.reason,
        "requested_at": _iso(approval.requested_at),
        "reviewed_at": _iso(approval.reviewed_at),
    }


async def _company_employees(session, company_id: str) -> list[Employee]:
    rows = (
        (await session.execute(select(Employee).where(Employee.company_id == company_id)))
        .scalars()
        .all()
    )
    return sorted(rows, key=lambda e: (e.name.lower(), e.id))


async def _provider_names(session, user: User, provider_ids: set[str]) -> dict[str, str]:
    """Provider display names, only for connections the caller owns.

    Provider connections are owner-scoped; a company viewer who is not
    the connection owner still sees model ids (already visible on
    employees) but not another user's connection name.
    """
    ids = {pid for pid in provider_ids if pid}
    if not ids:
        return {}
    rows = (
        (
            await session.execute(
                select(ProviderConnection).where(
                    ProviderConnection.id.in_(ids),
                    ProviderConnection.owner_user_id == user.id,
                )
            )
        )
        .scalars()
        .all()
    )
    return {row.id: row.name for row in rows}


def _usage_aggregation(
    finished_tasks: list[Task],
    employees: list[Employee],
    provider_names: dict[str, str],
    company: Company,
) -> dict:
    """Aggregate recorded task usage per employee and per model.

    `finished_tasks` is the caller's window (tasks with finished_at in
    it). Employees/models with no usage in the window are still listed
    (zeros), so the frontend can render a complete roster.
    """
    budget = _budget_public(company)
    remaining = budget["remaining_monthly_budget_usd"]

    def blank() -> dict:
        return {
            "tasks_finished": 0,
            "tasks_with_usage": 0,
            "prompt_tokens": 0,
            "completion_tokens": 0,
            "recorded_cost_usd": 0.0,
            "cost_complete": True,
        }

    def add(bucket: dict, task: Task) -> None:
        bucket["tasks_finished"] += 1
        has_usage = (
            task.prompt_tokens is not None
            or task.completion_tokens is not None
            or task.cost_usd is not None
        )
        if has_usage:
            bucket["tasks_with_usage"] += 1
        # Negative recorded values are corrupt (provider payloads are
        # clamped at record time now); never let them subtract from
        # totals, and flag the cost as incomplete.
        if (task.prompt_tokens or 0) < 0 or (task.completion_tokens or 0) < 0 or (
            task.cost_usd or 0.0
        ) < 0:
            bucket["cost_complete"] = False
        bucket["prompt_tokens"] += max(task.prompt_tokens or 0, 0)
        bucket["completion_tokens"] += max(task.completion_tokens or 0, 0)
        bucket["recorded_cost_usd"] += max(task.cost_usd or 0.0, 0.0)
        # Cost is incomplete when a usage-bearing task has no recorded
        # cost, or its model pricing is unknown (recorded $0 may just
        # mean "not priced", not "free"). It is also incomplete when a
        # completed/failed task has no usage record at all (legacy rows
        # and provider failures): that reads as $0 but is really
        # unknown. A cancelled task that never ran is genuinely $0.
        if has_usage and (
            task.cost_usd is None or find_pricing_for_model(task.provider_model_id) is None
        ):
            bucket["cost_complete"] = False
        if not has_usage and task.status in (
            TaskStatus.COMPLETED.value,
            TaskStatus.FAILED.value,
        ):
            bucket["cost_complete"] = False

    def finish(bucket: dict) -> dict:
        return {
            "tasks_finished": bucket["tasks_finished"],
            "tasks_with_usage": bucket["tasks_with_usage"],
            "tasks_without_recorded_usage": bucket["tasks_finished"] - bucket["tasks_with_usage"],
            "prompt_tokens": bucket["prompt_tokens"],
            "completion_tokens": bucket["completion_tokens"],
            "total_tokens": bucket["prompt_tokens"] + bucket["completion_tokens"],
            "recorded_cost_usd": _money(bucket["recorded_cost_usd"]),
            "cost_complete": bucket["cost_complete"],
        }

    totals = blank()
    per_employee: dict[str, dict] = {e.id: blank() for e in employees}
    # Model key: (provider_connection_id, model_id). Seed with models
    # currently configured on employees, then add historical task keys.
    per_model: dict[tuple[str | None, str | None], dict] = {}
    model_employees: dict[tuple[str | None, str | None], set[str]] = defaultdict(set)
    for employee in employees:
        if employee.provider_model_id:
            key = (employee.provider_connection_id, employee.provider_model_id)
            per_model.setdefault(key, blank())
            model_employees[key].add(employee.id)
    for task in finished_tasks:
        add(totals, task)
        add(per_employee.setdefault(task.employee_id, blank()), task)
        key = (task.provider_connection_id, task.provider_model_id)
        add(per_model.setdefault(key, blank()), task)
        model_employees[key].add(task.employee_id)

    by_employee = []
    for employee in employees:
        row = {
            "employee_id": employee.id,
            "name": employee.name,
            "role": employee.role,
            "status": employee.status,
            "current_provider_connection_id": employee.provider_connection_id,
            "current_model_id": employee.provider_model_id,
            "per_task_cap_usd": _money(employee.per_task_cap_usd),
            "total_costs_usd_recorded": _money(employee.total_costs_usd or 0.0),
            # Employees have a per-task cap, not a total budget, so there
            # is no employee-level "remaining" to report.
            "remaining_budget_usd": None,
            "remaining_budget_scope": "company",
            "company_remaining_monthly_budget_usd": remaining,
            "provider_quota": _provider_quota(),
        }
        row.update(finish(per_employee.get(employee.id, blank())))
        by_employee.append(row)

    by_model = []
    for (provider_id, model_id), bucket in per_model.items():
        pricing = find_pricing_for_model(model_id)
        row = {
            "provider_connection_id": provider_id,
            "provider_name": provider_names.get(provider_id) if provider_id else None,
            "model_id": model_id,
            "model_label": model_id or "Unknown (recorded before model tracking)",
            "pricing_known": pricing is not None,
            "employee_ids": sorted(model_employees[(provider_id, model_id)]),
            # No per-model budget exists locally; remaining is shared.
            "remaining_budget_usd": None,
            "remaining_budget_scope": "company",
            "company_remaining_monthly_budget_usd": remaining,
            "provider_quota": _provider_quota(),
        }
        row.update(finish(bucket))
        by_model.append(row)
    by_model.sort(key=lambda r: (-r["total_tokens"], r["model_label"]))

    return {
        "totals": finish(totals),
        "by_employee": by_employee,
        "by_model": by_model,
        "budget": budget,
        "provider_quota": _provider_quota(),
        "usage_scope": "tasks_only",
        "excluded_sources": ["chat", "meetings"],
        "note": (
            "Token/cost figures are locally recorded task usage only. Chat and "
            "meeting model calls are not token-tracked and are excluded."
        ),
    }


# ------------------------------------------------------------- work status


@router.get("/companies/{company_id}/work-status")
async def work_status(company_id: str, user: User = Depends(get_current_user)):
    """Live snapshot: who is working on what, what is waiting on the user.

    Presence reuses the office snapshot (same derivation as the 2D/3D
    office, incl. the stale waiting-for-approval guard) so every screen
    agrees. Poll this, or subscribe to the sync SSE stream for changes.
    """
    async with db.async_session_factory() as session:
        await require_company_role(session, company_id, user, CompanyRole.VIEWER)
        employees = await _company_employees(session, company_id)
        status_counts = Counter(
            {
                status: count
                for status, count in (
                    await session.execute(
                        select(Task.status, func.count())
                        .where(Task.company_id == company_id)
                        .group_by(Task.status)
                    )
                ).all()
            }
        )
        active_tasks = (
            (
                await session.execute(
                    select(Task)
                    .where(
                        Task.company_id == company_id,
                        Task.status.in_(ACTIVE_TASK_STATUSES),
                    )
                    .order_by(Task.updated_at.desc())
                    .limit(100)
                )
            )
            .scalars()
            .all()
        )
        pending_approvals = (
            (
                await session.execute(
                    select(ApprovalRequest)
                    .where(
                        ApprovalRequest.company_id == company_id,
                        ApprovalRequest.status == "pending",
                    )
                    .order_by(ApprovalRequest.requested_at.desc())
                    .limit(50)
                )
            )
            .scalars()
            .all()
        )
        unread = (
            await session.execute(
                select(func.count())
                .select_from(Notification)
                .where(
                    Notification.company_id == company_id,
                    Notification.user_id == user.id,
                    Notification.is_read == False,
                )
            )
        ).scalar() or 0
        pending_total = (
            await session.execute(
                select(func.count())
                .select_from(ApprovalRequest)
                .where(
                    ApprovalRequest.company_id == company_id,
                    ApprovalRequest.status == "pending",
                )
            )
        ).scalar() or 0

    presence = await build_presence_snapshot(company_id, user)
    employee_by_id = {e.id: e for e in employees}
    for item in presence:
        employee = employee_by_id.get(item["employee_id"])
        item["employee_status"] = employee.status if employee else None
        item["provider_connection_id"] = employee.provider_connection_id if employee else None
        item["per_task_cap_usd"] = _money(employee.per_task_cap_usd) if employee else None

    presence_counts = Counter(item["status"] for item in presence)
    return {
        "company_id": company_id,
        "generated_at": _iso(_now()),
        "employees": presence,
        "active_tasks": [_task_sync_public(t) for t in active_tasks],
        "pending_approvals": [_approval_public(a) for a in pending_approvals],
        "summary": {
            "employees_total": len(employees),
            "employees_active": sum(1 for e in employees if e.status == "active"),
            "working": presence_counts.get("working", 0),
            "waiting_approval": presence_counts.get("waiting_approval", 0),
            "waiting_input": presence_counts.get("waiting_input", 0),
            "blocked": presence_counts.get("blocked", 0),
            "idle": presence_counts.get("idle", 0),
            "tasks_by_status": {s: status_counts.get(s, 0) for s in ALL_TASK_STATUSES},
            "active_tasks": sum(status_counts.get(s, 0) for s in ACTIVE_TASK_STATUSES),
            "pending_approvals": pending_total,
            "unread_notifications": unread,
            # The lists above are capped; say so instead of letting a
            # client render the cap as the total.
            "active_tasks_truncated": sum(
                status_counts.get(s, 0) for s in ACTIVE_TASK_STATUSES
            )
            > len(active_tasks),
            "pending_approvals_truncated": pending_total > len(pending_approvals),
        },
        "live": {
            "poll_url": f"/companies/{company_id}/sync",
            "events_url": f"/companies/{company_id}/sync/events",
            "recommended_poll_seconds": 5,
        },
    }


# ------------------------------------------------------------ daily report


@router.get("/companies/{company_id}/daily-report")
async def daily_report(
    company_id: str,
    report_date: str | None = Query(
        None, alias="date", description="YYYY-MM-DD; defaults to yesterday"
    ),
    tz_offset_minutes: int = Query(
        0, ge=-720, le=840, description="Local offset from UTC, e.g. 120 for UTC+2"
    ),
    user: User = Depends(get_current_user),
):
    """Report for one calendar day (default: yesterday, last full day).

    The day is taken in the caller's offset; the window is returned in
    UTC. Task activity counts use created/started/finished stamps;
    usage aggregates tasks that finished inside the window.
    """
    # Membership first: a non-member gets the same 404 whether or not
    # their input is valid, so validation cannot probe company ids.
    async with db.async_session_factory() as session:
        await require_company_role(session, company_id, user, CompanyRole.VIEWER)

    offset = timedelta(minutes=tz_offset_minutes)
    if report_date:
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", report_date):
            raise ValidationError("date must be YYYY-MM-DD")
        try:
            day = date.fromisoformat(report_date)
        except ValueError:
            raise ValidationError("date must be YYYY-MM-DD") from None
    else:
        day = (_now() + offset).date() - timedelta(days=1)
    try:
        start = datetime.combine(day, time.min) - offset
        end = start + timedelta(days=1)
    except OverflowError:
        # e.g. 0001-01-01 at UTC+14 or 9999-12-31 at UTC-12: the UTC
        # window falls outside representable datetimes.
        raise ValidationError("date is out of range for that timezone offset") from None
    now = _now()

    async with db.async_session_factory() as session:
        await require_company_role(session, company_id, user, CompanyRole.VIEWER)
        company = await session.get(Company, company_id)
        if company is None:
            raise NotFoundError("Company not found")
        employees = await _company_employees(session, company_id)
        tasks = (
            (
                await session.execute(
                    select(Task).where(
                        Task.company_id == company_id,
                        or_(
                            (Task.created_at >= start) & (Task.created_at < end),
                            (Task.started_at >= start) & (Task.started_at < end),
                            (Task.finished_at >= start) & (Task.finished_at < end),
                        ),
                    )
                )
            )
            .scalars()
            .all()
        )
        open_counts = Counter(
            {
                status: count
                for status, count in (
                    await session.execute(
                        select(Task.status, func.count())
                        .where(
                            Task.company_id == company_id,
                            Task.status.in_(OPEN_TASK_STATUSES),
                        )
                        .group_by(Task.status)
                    )
                ).all()
            }
        )
        approvals = (
            (
                await session.execute(
                    select(ApprovalRequest).where(
                        ApprovalRequest.company_id == company_id,
                        or_(
                            (ApprovalRequest.requested_at >= start)
                            & (ApprovalRequest.requested_at < end),
                            (ApprovalRequest.reviewed_at >= start)
                            & (ApprovalRequest.reviewed_at < end),
                        ),
                    )
                )
            )
            .scalars()
            .all()
        )
        pending_now = (
            await session.execute(
                select(func.count())
                .select_from(ApprovalRequest)
                .where(
                    ApprovalRequest.company_id == company_id,
                    ApprovalRequest.status == "pending",
                )
            )
        ).scalar() or 0
        notifications_received = (
            await session.execute(
                select(func.count())
                .select_from(Notification)
                .where(
                    Notification.company_id == company_id,
                    Notification.user_id == user.id,
                    Notification.created_at >= start,
                    Notification.created_at < end,
                )
            )
        ).scalar() or 0
        unread_now = (
            await session.execute(
                select(func.count())
                .select_from(Notification)
                .where(
                    Notification.company_id == company_id,
                    Notification.user_id == user.id,
                    Notification.is_read == False,
                )
            )
        ).scalar() or 0
        provider_ids = {
            t.provider_connection_id for t in tasks if t.provider_connection_id
        } | {e.provider_connection_id for e in employees if e.provider_connection_id}
        provider_names = await _provider_names(session, user, provider_ids)

    def in_window(value: datetime | None) -> bool:
        return value is not None and start <= value < end

    created = [t for t in tasks if in_window(t.created_at)]
    started = [t for t in tasks if in_window(t.started_at)]
    finished = [
        t
        for t in tasks
        if in_window(t.finished_at) and t.status in TERMINAL_TASK_STATUSES
    ]
    finished_by_status = Counter(t.status for t in finished)
    usage = _usage_aggregation(finished, employees, provider_names, company)

    activity: dict[str, Counter] = defaultdict(Counter)
    for task in created:
        activity[task.employee_id]["created"] += 1
    for task in finished:
        activity[task.employee_id][task.status] += 1
    usage_by_employee = {row["employee_id"]: row for row in usage["by_employee"]}
    employee_activity = []
    for employee in employees:
        counts = activity.get(employee.id, Counter())
        row = usage_by_employee.get(employee.id, {})
        employee_activity.append(
            {
                "employee_id": employee.id,
                "name": employee.name,
                "role": employee.role,
                "tasks_created": counts.get("created", 0),
                "tasks_completed": counts.get(TaskStatus.COMPLETED.value, 0),
                "tasks_failed": counts.get(TaskStatus.FAILED.value, 0),
                "tasks_cancelled": counts.get(TaskStatus.CANCELLED.value, 0),
                "total_tokens": row.get("total_tokens", 0),
                "recorded_cost_usd": row.get("recorded_cost_usd", 0.0),
            }
        )

    approvals_requested = [a for a in approvals if in_window(a.requested_at)]
    approvals_reviewed = [a for a in approvals if in_window(a.reviewed_at)]
    sign = "+" if tz_offset_minutes >= 0 else "-"
    abs_offset = abs(tz_offset_minutes)
    summary = (
        f"{day.isoformat()}: {finished_by_status.get(TaskStatus.COMPLETED.value, 0)} tasks completed, "
        f"{finished_by_status.get(TaskStatus.FAILED.value, 0)} failed, "
        f"{len(created)} created, {pending_now} approvals pending now, "
        f"{usage['totals']['total_tokens']} recorded tokens, "
        f"recorded cost ${usage['totals']['recorded_cost_usd']:.4f}."
    )
    return {
        "company_id": company_id,
        "date": day.isoformat(),
        "timezone_offset_minutes": tz_offset_minutes,
        "timezone_label": f"UTC{sign}{abs_offset // 60:02d}:{abs_offset % 60:02d}",
        "window": {"start_at": _iso(start), "end_at": _iso(end)},
        "generated_at": _iso(now),
        "is_complete_day": end <= now,
        "summary": summary,
        "tasks": {
            "created": len(created),
            "started": len(started),
            "finished": len(finished),
            "completed": finished_by_status.get(TaskStatus.COMPLETED.value, 0),
            "failed": finished_by_status.get(TaskStatus.FAILED.value, 0),
            "cancelled": finished_by_status.get(TaskStatus.CANCELLED.value, 0),
            "by_status_finished": {
                s: finished_by_status.get(s, 0) for s in TERMINAL_TASK_STATUSES
            },
            "open_now": sum(open_counts.values()),
            "by_status_open_now": {s: open_counts.get(s, 0) for s in OPEN_TASK_STATUSES},
        },
        "approvals": {
            "requested": len(approvals_requested),
            "approved": sum(1 for a in approvals_reviewed if a.status == "approved"),
            "rejected": sum(1 for a in approvals_reviewed if a.status == "rejected"),
            "cancelled": sum(1 for a in approvals_reviewed if a.status == "cancelled"),
            "pending_now": pending_now,
        },
        "notifications": {
            "received": notifications_received,
            "unread_now": unread_now,
        },
        "employees": employee_activity,
        "usage": usage,
    }


# ------------------------------------------------------------ plan preview


class PlanStepIn(BaseModel):
    # extra="forbid": a mistyped field name must 422, not be
    # silently ignored while a default takes its place
    # (cycle hunt 2026-12-30 23:33, backend).
    model_config = ConfigDict(protected_namespaces=(), extra="forbid")

    title: str | None = Field(default=None, max_length=255)
    prompt: OptionalMultilineText = Field(default=None, max_length=100_000)
    employee_id: str | None = None
    expected_completion_tokens: StrictInt | None = Field(default=None, ge=0, le=200_000)
    context_chars: StrictInt | None = Field(default=None, ge=0, le=1_000_000)


class PlanPreviewIn(BaseModel):
    # extra="forbid": a mistyped field name must 422, not be
    # silently ignored while a default takes its place
    # (cycle hunt 2026-12-30 23:33, backend).
    model_config = ConfigDict(protected_namespaces=(), extra="forbid")

    title: str | None = Field(default=None, max_length=255)
    goal: OptionalMultilineText = Field(default=None, max_length=100_000)
    prompt: OptionalMultilineText = Field(default=None, max_length=100_000)
    employee_ids: list[str] = Field(default_factory=list, max_length=50)
    steps: list[PlanStepIn] = Field(default_factory=list, max_length=50)
    expected_completion_tokens_per_step: StrictInt = Field(
        default=DEFAULT_COMPLETION_TOKENS, ge=0, le=200_000
    )
    context_chars_per_step: StrictInt = Field(default=0, ge=0, le=1_000_000)
    include_system_prompt: StrictBool = True


def _estimate_prompt_tokens(chars: int) -> int:
    """Same chars/4 heuristic the task run gate uses, rounded up."""
    return math.ceil(chars / 4) if chars else 0


@router.post("/companies/{company_id}/plan-preview")
async def plan_preview(
    company_id: str, body: PlanPreviewIn, user: User = Depends(get_current_user)
):
    """Preview a plan and its token/cost estimate. Creates and runs
    nothing, calls no provider.

    Steps come from `steps` when given; otherwise one step per
    `employee_ids` entry (same goal), or a single unassigned step.
    Prompt tokens are estimated as ceil(chars/4) over prompt + system
    prompt + caller-supplied context_chars (memory/tool context the
    backend cannot know in advance). Completion tokens are the
    caller's assumption (default 2000/step, same as the run gate).
    Cost is null for models with unknown pricing.
    """
    goal = (body.goal or body.prompt or "").strip()

    async with db.async_session_factory() as session:
        # Membership before semantic validation (non-members always 404).
        await require_company_role(session, company_id, user, CompanyRole.VIEWER)
        if not goal and not any((s.prompt or "").strip() for s in body.steps):
            raise ValidationError("Provide a goal/prompt or steps with prompts")
        company = await session.get(Company, company_id)
        if company is None:
            raise NotFoundError("Company not found")
        employees = await _company_employees(session, company_id)
        employee_by_id = {e.id: e for e in employees}

        def resolve(employee_id: str | None) -> Employee | None:
            # Empty/blank id means "unassigned" (form clients send ""),
            # not a foreign employee.
            if employee_id is None or not employee_id.strip():
                return None
            employee = employee_by_id.get(employee_id.strip())
            if employee is None:
                raise NotFoundError("Employee not found")
            return employee

        chosen = [resolve(eid) for eid in body.employee_ids]
        provider_names = await _provider_names(
            session,
            user,
            {e.provider_connection_id for e in employees if e.provider_connection_id},
        )

    # Normalise to (step_in, employee) pairs.
    pairs: list[tuple[PlanStepIn, Employee | None]] = []
    if body.steps:
        for index, step in enumerate(body.steps):
            employee = resolve(step.employee_id)
            if employee is None and chosen:
                employee = chosen[index % len(chosen)]
            pairs.append((step, employee))
    elif chosen:
        for employee in chosen:
            pairs.append((PlanStepIn(), employee))
    else:
        pairs.append((PlanStepIn(), None))

    steps_out = []
    total_prompt = total_completion = 0
    known_cost = 0.0
    pricing_complete = True
    approval_reasons: list[str] = []
    blockers: list[str] = []
    for index, (step, employee) in enumerate(pairs):
        # A whitespace-only step prompt falls back to the goal, like a
        # missing one; same for whitespace-only titles.
        prompt = (step.prompt or "").strip() or goal
        if not prompt:
            raise ValidationError(f"Step {index + 1} has no prompt and no goal was given")
        title = (step.title or "").strip() or (body.title or "").strip() or f"Step {index + 1}"
        context_chars = (
            step.context_chars if step.context_chars is not None else body.context_chars_per_step
        )
        system_chars = (
            len(employee.system_prompt or "")
            if employee is not None and body.include_system_prompt
            else 0
        )
        prompt_chars = len(prompt) + system_chars + context_chars
        prompt_tokens = _estimate_prompt_tokens(prompt_chars)
        completion_tokens = (
            step.expected_completion_tokens
            if step.expected_completion_tokens is not None
            else body.expected_completion_tokens_per_step
        )
        model_id = employee.provider_model_id if employee else None
        pricing = find_pricing_for_model(model_id)
        estimated_cost = None
        if pricing is not None:
            estimated_cost = (
                prompt_tokens / 1000 * pricing.prompt_price_per_1k
                + completion_tokens / 1000 * pricing.completion_price_per_1k
            )
            known_cost += estimated_cost
        else:
            pricing_complete = False

        warnings: list[str] = []
        if employee is None:
            warnings.append("No employee assigned; model and cost are unknown.")
            blockers.append(f"Step {index + 1}: no employee assigned.")
        else:
            if employee.status in ("inactive", "archived"):
                warnings.append(f"Employee is {employee.status} and cannot run tasks.")
                blockers.append(f"Step {index + 1}: employee is {employee.status}.")
            if not employee.provider_connection_id or not model_id:
                warnings.append("Employee has no provider connection/model assigned.")
                blockers.append(f"Step {index + 1}: employee has no model assigned.")
            elif pricing is None:
                warnings.append(
                    "Model pricing is unknown locally; cost cannot be estimated (not $0)."
                )
        cap = employee.per_task_cap_usd if employee else None
        within_cap: bool | None = None
        if cap is not None and estimated_cost is not None:
            within_cap = estimated_cost <= cap
            if not within_cap:
                approval_reasons.append(
                    f"Step {index + 1}: estimated ${estimated_cost:.4f} exceeds "
                    f"the employee per-task cap ${cap:.4f}."
                )
        elif cap is not None:
            warnings.append("Per-task cap cannot be checked while cost is unknown.")

        total_prompt += prompt_tokens
        total_completion += completion_tokens
        steps_out.append(
            {
                "index": index,
                "title": title,
                "prompt": prompt,
                "employee": _employee_ref(employee),
                "provider_name": (
                    provider_names.get(employee.provider_connection_id)
                    if employee and employee.provider_connection_id
                    else None
                ),
                "model_id": model_id,
                "estimate": {
                    "prompt_tokens": prompt_tokens,
                    "completion_tokens": completion_tokens,
                    "total_tokens": prompt_tokens + completion_tokens,
                    "estimated_cost_usd": _money(estimated_cost),
                    "pricing_known": pricing is not None,
                    "is_estimate": True,
                    "method": "ceil(chars/4) for prompt; caller-assumed completion tokens",
                    "prompt_chars_counted": prompt_chars,
                    "system_prompt_chars_counted": system_chars,
                    "context_chars_counted": context_chars,
                },
                "budget_check": {
                    "employee_per_task_cap_usd": _money(cap),
                    "within_employee_cap": within_cap,
                },
                "provider_quota": _provider_quota(),
                "warnings": warnings,
            }
        )

    budget = _budget_public(company)
    remaining_before = budget["remaining_monthly_budget_usd"]
    projected_remaining = None
    within_company_budget: bool | None = None
    if remaining_before is not None and pricing_complete:
        projected_remaining = _money(remaining_before - known_cost)
        # The run gate pauses when projected spend reaches the budget.
        within_company_budget = projected_remaining > 0
        if not within_company_budget:
            approval_reasons.append(
                "Estimated cost would reach/exceed the company monthly budget; "
                "tasks would pause for budget approval."
            )
    elif remaining_before is not None:
        approval_reasons.append(
            "Company budget impact cannot be fully checked while some model "
            "pricing is unknown."
        )

    return {
        "company_id": company_id,
        "title": body.title,
        "goal": goal or None,
        "generated_at": _iso(_now()),
        "creates_nothing": True,
        "executed": False,
        "steps": steps_out,
        "totals": {
            "steps": len(steps_out),
            "prompt_tokens": total_prompt,
            "completion_tokens": total_completion,
            "total_tokens": total_prompt + total_completion,
            "estimated_cost_usd": _money(known_cost) if pricing_complete else None,
            "known_cost_subtotal_usd": _money(known_cost),
            "pricing_complete": pricing_complete,
            "is_estimate": True,
        },
        "budget": {
            **budget,
            "projected_remaining_monthly_budget_usd": projected_remaining,
            "within_company_budget": within_company_budget,
        },
        "approval_required": bool(approval_reasons),
        "approval_reasons": approval_reasons,
        "can_run": not blockers,
        "blockers": blockers,
        "provider_quota": _provider_quota(),
        "assumptions": [
            "Prompt tokens estimated as ceil(chars/4); real tokenizers differ, "
            "especially for Arabic text and code.",
            "Memory injection and tool results add prompt tokens at run time; "
            "pass context_chars to account for expected context.",
            f"Completion tokens default to {DEFAULT_COMPLETION_TOKENS} per step "
            "unless expected_completion_tokens is supplied.",
        ],
    }


# ------------------------------------------------------------------- usage


@router.get("/companies/{company_id}/usage")
async def usage_summary(
    company_id: str,
    period: str = Query(
        "last_30_days",
        pattern="^(last_day|last_7_days|last_30_days|current_month|all_time)$",
    ),
    user: User = Depends(get_current_user),
):
    """Recorded usage + remaining budget, per model and per employee.

    Remaining is only ever the locally configured company budget minus
    locally recorded costs. Provider quota stays null/unknown.
    """
    now = _now()
    if period == "last_day":
        start: datetime | None = now - timedelta(days=1)
    elif period == "last_7_days":
        start = now - timedelta(days=7)
    elif period == "current_month":
        start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    elif period == "all_time":
        start = None
    else:
        start = now - timedelta(days=30)

    async with db.async_session_factory() as session:
        await require_company_role(session, company_id, user, CompanyRole.VIEWER)
        company = await session.get(Company, company_id)
        if company is None:
            raise NotFoundError("Company not found")
        employees = await _company_employees(session, company_id)
        stmt = select(Task).where(
            Task.company_id == company_id,
            Task.finished_at.is_not(None),
            Task.status.in_(TERMINAL_TASK_STATUSES),
        )
        if start is not None:
            stmt = stmt.where(Task.finished_at >= start, Task.finished_at <= now)
        finished = (await session.execute(stmt)).scalars().all()
        provider_ids = {
            t.provider_connection_id for t in finished if t.provider_connection_id
        } | {e.provider_connection_id for e in employees if e.provider_connection_id}
        provider_names = await _provider_names(session, user, provider_ids)

    result = _usage_aggregation(list(finished), employees, provider_names, company)
    return {
        "company_id": company_id,
        "generated_at": _iso(now),
        "period": {
            "kind": period,
            "start_at": _iso(start),
            "end_at": _iso(now),
            "timezone": "UTC",
        },
        **result,
    }


# -------------------------------------------------------------- device sync
#
# One change feed per company for phones/other devices on the LAN:
# task updates, the caller's notifications (incl. read-state changes),
# and approval updates. Polling: GET .../sync?cursor=<next_cursor>.
# Streaming: GET .../sync/events (SSE, ?token= allowed). The cursor is
# opaque; clients must only store and return it. Events are ordered by
# (occurred_at, event_id) and the cursor is exclusive, so no event is
# delivered twice or skipped at timestamp ties.


def _encode_cursor(occurred_at: datetime, event_id: str) -> str:
    raw = json.dumps({"v": 1, "t": _iso(occurred_at), "id": event_id}).encode()
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def _decode_cursor(cursor: str) -> tuple[datetime, str]:
    try:
        if len(cursor) > 1024:
            raise ValueError("cursor too long")
        padded = cursor + "=" * (-len(cursor) % 4)
        payload = json.loads(base64.urlsafe_b64decode(padded.encode()))
        if not isinstance(payload, dict) or payload.get("v") != 1:
            raise ValueError("unknown cursor version")
        raw_t, raw_id = payload["t"], payload["id"]
        if not isinstance(raw_t, str) or not isinstance(raw_id, str) or len(raw_id) > 200:
            raise ValueError("bad cursor fields")
        occurred = datetime.fromisoformat(raw_t.replace("Z", "+00:00"))
        if occurred.tzinfo is not None:
            # Normalise to naive UTC; dropping an offset without
            # converting would silently shift the cursor instant.
            occurred = occurred.astimezone(UTC).replace(tzinfo=None)
        return occurred, raw_id
    except (ValueError, KeyError, TypeError, OverflowError, binascii.Error) as exc:
        raise ValidationError("Invalid sync cursor") from exc


def _parse_since(since: str) -> datetime:
    if len(since) > 64:
        raise ValidationError("since must be an ISO-8601 timestamp")
    try:
        return datetime.fromisoformat(since.replace("Z", "+00:00")).astimezone(UTC).replace(
            tzinfo=None
        ) if since.endswith("Z") or "+" in since[10:] or since.count("-") > 2 else (
            datetime.fromisoformat(since).replace(tzinfo=None)
        )
    except (ValueError, OverflowError) as exc:
        raise ValidationError("since must be an ISO-8601 timestamp") from exc


def _sync_event(
    kind: str,
    entity_id: str,
    occurred_at: datetime,
    data: dict,
    event_type: str | None = None,
) -> dict:
    return {
        "event_id": f"{kind}:{entity_id}:{_iso(occurred_at)}",
        "type": event_type or data.pop("_event_type", f"{kind}.updated"),
        "entity_type": kind,
        "entity_id": entity_id,
        "occurred_at": _iso(occurred_at),
        "data": data,
        "_sort": (occurred_at, f"{kind}:{entity_id}:{_iso(occurred_at)}"),
    }


def _after_cursor(occurred_column, id_column, kind: str, cursor: tuple[datetime, str]):
    """SQL condition for events strictly after the cursor, for one entity
    kind. Event ids sort as "<kind>:<entity_id>:<iso>", so at a timestamp
    tie the kind prefix decides first, then the entity id. Filtering in
    SQL (not after a capped fetch) keeps same-timestamp pages from
    getting stuck behind already-delivered events."""
    occurred_at, event_id = cursor
    parts = event_id.split(":", 2)
    cursor_kind = parts[0] if parts else ""
    cursor_entity = parts[1] if len(parts) > 1 else ""
    if cursor_kind < kind:
        tie = occurred_column == occurred_at
    elif cursor_kind > kind:
        tie = and_(occurred_column == occurred_at, id_column.is_(None))  # never
    else:
        tie = and_(occurred_column == occurred_at, id_column > cursor_entity)
    return or_(occurred_column > occurred_at, tie)


async def _fetch_sync(
    company_id: str,
    user: User,
    *,
    cursor: tuple[datetime, str] | None,
    since: datetime | None,
    limit: int,
) -> dict:
    """Fetch one sync page. Caller must have verified membership, except
    the SSE loop re-verifies via _fetch_sync_authorized."""
    snapshot = cursor is None and since is None
    threshold = cursor[0] if cursor else since
    # Empty pages cursor at the fetch start, not at response time, so
    # a change landing mid-fetch is delivered by the next poll instead
    # of being skipped behind a later cursor.
    fetch_start = _now()
    events: list[dict] = []

    async with db.async_session_factory() as session:
        # Tasks (company-wide).
        task_stmt = select(Task).where(Task.company_id == company_id)
        # Notifications (caller's own only).
        note_occurred = func.coalesce(Notification.updated_at, Notification.created_at)
        note_stmt = select(Notification).where(
            Notification.company_id == company_id, Notification.user_id == user.id
        )
        # Approvals (company-wide).
        approval_occurred = func.coalesce(
            ApprovalRequest.reviewed_at, ApprovalRequest.requested_at
        )
        approval_stmt = select(ApprovalRequest).where(
            ApprovalRequest.company_id == company_id
        )
        # Task deletions (tombstones): the only synced entity with a
        # hard-delete endpoint. Without these, incremental clients
        # would keep showing deleted tasks forever.
        tombstone_stmt = select(SyncTombstone).where(
            SyncTombstone.company_id == company_id,
            SyncTombstone.entity_type == "task",
        )
        if snapshot:
            task_stmt = task_stmt.order_by(Task.updated_at.desc()).limit(limit + 1)
            note_stmt = note_stmt.order_by(note_occurred.desc()).limit(limit + 1)
            approval_stmt = approval_stmt.order_by(approval_occurred.desc()).limit(limit + 1)
            tombstone_stmt = tombstone_stmt.order_by(
                SyncTombstone.deleted_at.desc()
            ).limit(limit + 1)
        else:
            if cursor is not None:
                task_stmt = task_stmt.where(
                    _after_cursor(Task.updated_at, Task.id, "task", cursor)
                )
                note_stmt = note_stmt.where(
                    _after_cursor(note_occurred, Notification.id, "notification", cursor)
                )
                approval_stmt = approval_stmt.where(
                    _after_cursor(approval_occurred, ApprovalRequest.id, "approval", cursor)
                )
                tombstone_stmt = tombstone_stmt.where(
                    _after_cursor(
                        SyncTombstone.deleted_at, SyncTombstone.entity_id, "task", cursor
                    )
                )
            else:
                task_stmt = task_stmt.where(Task.updated_at >= threshold)
                note_stmt = note_stmt.where(note_occurred >= threshold)
                approval_stmt = approval_stmt.where(approval_occurred >= threshold)
                tombstone_stmt = tombstone_stmt.where(
                    SyncTombstone.deleted_at >= threshold
                )
            task_stmt = task_stmt.order_by(Task.updated_at.asc(), Task.id.asc()).limit(limit + 1)
            note_stmt = note_stmt.order_by(note_occurred.asc(), Notification.id.asc()).limit(limit + 1)
            approval_stmt = approval_stmt.order_by(
                approval_occurred.asc(), ApprovalRequest.id.asc()
            ).limit(limit + 1)
            tombstone_stmt = tombstone_stmt.order_by(
                SyncTombstone.deleted_at.asc(), SyncTombstone.entity_id.asc()
            ).limit(limit + 1)
        tasks = (await session.execute(task_stmt)).scalars().all()
        notes = (await session.execute(note_stmt)).scalars().all()
        approvals = (await session.execute(approval_stmt)).scalars().all()
        tombstones = (await session.execute(tombstone_stmt)).scalars().all()

        unread = (
            await session.execute(
                select(func.count())
                .select_from(Notification)
                .where(
                    Notification.company_id == company_id,
                    Notification.user_id == user.id,
                    Notification.is_read == False,
                )
            )
        ).scalar() or 0
        pending_approvals = (
            await session.execute(
                select(func.count())
                .select_from(ApprovalRequest)
                .where(
                    ApprovalRequest.company_id == company_id,
                    ApprovalRequest.status == "pending",
                )
            )
        ).scalar() or 0
        active_tasks = []
        latest_notifications = []
        if snapshot:
            active_tasks = (
                (
                    await session.execute(
                        select(Task)
                        .where(
                            Task.company_id == company_id,
                            Task.status.in_(ACTIVE_TASK_STATUSES),
                        )
                        .order_by(Task.updated_at.desc())
                        .limit(50)
                    )
                )
                .scalars()
                .all()
            )
            latest_notifications = sorted(
                notes, key=lambda n: n.updated_at or n.created_at, reverse=True
            )[:20]

    for task in tasks:
        events.append(_sync_event("task", task.id, task.updated_at, _task_sync_public(task)))
    for note in notes:
        occurred = note.updated_at or note.created_at
        data = notification_public(note)
        # JSON-safe timestamps for the embedded notification.
        data["created_at"] = _iso(note.created_at)
        data["updated_at"] = _iso(occurred)
        data["_event_type"] = (
            "notification.updated"
            if note.updated_at and note.updated_at > note.created_at
            else "notification.created"
        )
        events.append(_sync_event("notification", note.id, occurred, data))
    for approval in approvals:
        occurred = approval.reviewed_at or approval.requested_at
        events.append(
            _sync_event("approval", approval.id, occurred, _approval_public(approval))
        )
    for tombstone in tombstones:
        events.append(
            _sync_event(
                "task",
                tombstone.entity_id,
                tombstone.deleted_at,
                {
                    "id": tombstone.entity_id,
                    "company_id": company_id,
                    "deleted": True,
                },
                event_type="task.deleted",
            )
        )

    if cursor is not None:
        events = [e for e in events if e["_sort"] > cursor]
    events.sort(key=lambda e: e["_sort"], reverse=snapshot)
    has_more = len(events) > limit
    page = events[:limit]
    if snapshot:
        page = list(reversed(page))
    next_cursor = None
    if page:
        last = page[-1]
        next_cursor = _encode_cursor(last["_sort"][0], last["event_id"])
    elif cursor is not None:
        next_cursor = _encode_cursor(cursor[0], cursor[1])
    elif since is not None:
        # Never move the cursor backwards: a future `since` stays the
        # floor, so polling from next_cursor cannot replay the window
        # the caller asked to skip.
        next_cursor = _encode_cursor(max(fetch_start, since), "")
    else:
        next_cursor = _encode_cursor(fetch_start, "")
    for event in page:
        event.pop("_sort", None)

    result = {
        "company_id": company_id,
        "generated_at": _iso(_now()),
        "events": page,
        "next_cursor": next_cursor,
        "has_more": has_more,
        # Snapshot pages are the latest events (has_more = older events
        # exist beyond the snapshot); cursor pages move forward
        # (has_more = another forward page is waiting).
        "page_direction": "latest" if snapshot else "forward",
        "unread_notifications": unread,
        "pending_approvals": pending_approvals,
        "snapshot": None,
    }
    if snapshot:
        result["snapshot"] = {
            "active_tasks": [_task_sync_public(t) for t in active_tasks],
            "latest_notifications": [
                {
                    **notification_public(n),
                    "created_at": _iso(n.created_at),
                    "updated_at": _iso(n.updated_at or n.created_at),
                }
                for n in latest_notifications
            ],
            "unread_notifications": unread,
            "pending_approvals": pending_approvals,
        }
    return result


async def _authorize_company(company_id: str, user: User) -> None:
    async with db.async_session_factory() as session:
        await require_company_role(session, company_id, user, CompanyRole.VIEWER)


async def _fetch_sync_authorized(
    company_id: str,
    user: User,
    *,
    cursor: tuple[datetime, str] | None,
    since: datetime | None,
    limit: int,
) -> dict:
    await _authorize_company(company_id, user)
    return await _fetch_sync(company_id, user, cursor=cursor, since=since, limit=limit)


def _raw_bearer_token(request: Request) -> str | None:
    """The access token this request authenticated with (header wins,
    matching get_current_user_from_token)."""
    header = request.headers.get("authorization") or ""
    if header.lower().startswith("bearer "):
        return header[7:].strip() or None
    return request.query_params.get("token") or None


async def _revalidate_stream_user(request: Request) -> User:
    """Re-run full token validation for a long-lived SSE stream.

    Membership re-checks alone would let a stream outlive its access
    token, a device disconnect, or account deactivation; the token is
    therefore revalidated (expiry, session disconnect, is_active) on
    every poll and any failure ends the stream.
    """
    raw = _raw_bearer_token(request)
    if not raw:
        raise ValidationError("Missing stream token")
    return await get_current_user(raw)


@router.get("/companies/{company_id}/sync")
async def sync_poll(
    company_id: str,
    cursor: str | None = Query(None, description="Opaque cursor from a previous sync response"),
    since: str | None = Query(
        None, description="ISO-8601 start time (ignored when cursor is given)"
    ),
    limit: int = Query(100, ge=1, le=500),
    user: User = Depends(get_current_user),
):
    """Device sync polling. No cursor/since => snapshot + latest events;
    afterwards pass next_cursor to receive only newer changes."""
    # Membership before cursor/since validation: non-members always 404.
    await _authorize_company(company_id, user)
    decoded = _decode_cursor(cursor) if cursor else None
    parsed_since = _parse_since(since) if since and not cursor else None
    return await _fetch_sync(
        company_id, user, cursor=decoded, since=parsed_since, limit=limit
    )


@router.get("/companies/{company_id}/sync/events")
async def sync_events(
    company_id: str,
    request: Request,
    cursor: str | None = Query(None),
    since: str | None = Query(None),
    limit: int = Query(100, ge=1, le=500),
    once: bool = Query(False, description="Send the first page and close (testing/polling)"),
    user: User = Depends(get_current_user_from_token),
):
    """Device sync SSE stream (`event: sync`, data = sync page JSON).

    Sends a snapshot page first (or the page after `cursor`), then a
    new page whenever tasks/notifications/approvals change. Membership
    and the access token itself are re-checked on every poll, so
    revoking access, disconnecting the device, or token expiry ends
    the stream.
    """
    # Membership before cursor/since validation: non-members always 404.
    await _authorize_company(company_id, user)
    decoded = _decode_cursor(cursor) if cursor else None
    parsed_since = _parse_since(since) if since and not cursor else None
    # Fail fast with a normal HTTP error before switching to SSE.
    first_page = await _fetch_sync(
        company_id, user, cursor=decoded, since=parsed_since, limit=limit
    )

    async def generator():
        page = first_page
        current_cursor = _decode_cursor(page["next_cursor"])
        yield f"event: sync\ndata: {json.dumps(page)}\n\n"
        if once:
            return
        heartbeat = 0
        while True:
            await asyncio.sleep(2)
            heartbeat += 1
            if await request.is_disconnected():
                break
            try:
                stream_user = await _revalidate_stream_user(request)
                page = await _fetch_sync_authorized(
                    company_id, stream_user, cursor=current_cursor, since=None, limit=limit
                )
            except Exception:
                logger.info("sync_stream_ended", company_id=company_id)
                break
            if page["events"]:
                current_cursor = _decode_cursor(page["next_cursor"])
                heartbeat = 0
                yield f"event: sync\ndata: {json.dumps(page)}\n\n"
            elif heartbeat >= 8:  # ~16s
                heartbeat = 0
                yield ": heartbeat\n\n"

    return StreamingResponse(
        generator(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "Connection": "keep-alive"},
    )
