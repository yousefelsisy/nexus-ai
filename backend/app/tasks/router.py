"""Task API endpoints with lifecycle management, cost tracking, and budget enforcement.

Implements:
- Status validation with 409 Conflict on invalid transitions
- Cost tracking (prompt_tokens, completion_tokens, cost_usd)
- Approval gates (waiting_for_approval state)
- Budget enforcement (company monthly budget, employee per-task cap)
- Agent loop with tool calling and retry semantics
"""

import asyncio
import json
import re
from datetime import UTC, datetime

import structlog
from fastapi import APIRouter, Depends, Query, status
from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictInt, field_validator
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app import db
from app.adapters.openai import OpenAIAdapter, OpenAIConfig
from app.auth import get_current_user
from app.budgets.service import BudgetService
from app.collab.permissions import (
    CompanyRole,
    accessible_company_ids,
    require_company_role,
)
from app.costs.pricing import CostCalculator, get_pricing_for_model
from app.db import User
from app.errors import (
    ConflictError,
    NotFoundError,
)
from app.features7.router import create_notification
from app.memory.injection import inject_memory_into_task, store_injected_memory_ids
from app.memory.service import MemoryService, MemorySource
from app.models.approval_request import (
    ApprovalRequest,
    ApprovalType,
)
from app.models.company import Company
from app.models.employee import Employee
from app.models.provider_connection import ProviderConnection
from app.models.task import Task, TaskStatus
from app.models.tool_grant import ToolGrant
from app.number_validation import MoneyOrNone
from app.secret_store import retrieve_secret
from app.text_validation import MultilineText, OptionalMultilineText
from app.tools.execution import execute_tool
from app.tools.mcp_client import discover_tools as mcp_discover_tools
from app.tools.mcp_client import sanitize_discovered_tools

logger = structlog.get_logger()

router = APIRouter(prefix="/tasks", tags=["tasks"])

from app.config import settings as _settings

_task_semaphore = asyncio.Semaphore(max(1, _settings.TASK_CONCURRENCY))

MAX_AGENT_ITERATIONS = 5


def _now() -> datetime:
    """Naive UTC, matching every stored timestamp in this codebase.

    Aware datetimes in naive DateTime columns happen to round-trip on
    SQLite but shift by the server offset on Postgres, which would
    move tasks across daily-report/usage windows.
    """
    return datetime.now(UTC).replace(tzinfo=None)


async def _cancel_pending_approvals(session, task_id: str) -> None:
    """Resolve pending approvals for a task that will never run.

    Without this, cancelling/deleting a waiting task leaves a pending
    approval behind: work-status keeps reporting "waiting on you" for
    a task that no longer exists, and the approval can still be
    actioned. Status becomes "cancelled" (reviewed_at stamps the sync
    event); it is neither an approval nor a rejection.
    """
    from sqlalchemy import update as _update

    from app.models.approval_request import ApprovalStatus

    await session.execute(
        _update(ApprovalRequest)
        .where(
            ApprovalRequest.task_id == task_id,
            ApprovalRequest.status == ApprovalStatus.PENDING.value,
        )
        .values(status=ApprovalStatus.CANCELLED.value, reviewed_at=_now())
    )


async def _notify_task_failed(session, task, company_id: str, user_id: str) -> None:
    """Actionable failure notification, mirroring task_completed.

    Only terminal failures notify (never per-retry), so background runs
    (workday, approval resume) do not fail silently.
    """
    await create_notification(
        session, company_id=company_id, user_id=user_id, kind="task_failed",
        title="Task failed", body=f'Task "{task.title}" failed.',
        related_type="task", related_id=task.id,
        data={"task_title": task.title, "employee_id": task.employee_id,
              "status": TaskStatus.FAILED.value,
              "provider_model_id": task.provider_model_id,
              "error": (task.error or "")[:500]},
    )


async def _fail_task_at_gate(session, task, company_id: str, user_id: str, error: str):
    """Terminal pre-run failure: stamp, clear stale run provenance/
    usage (this attempt never reached a provider), notify, commit."""
    task.status = TaskStatus.FAILED.value
    task.error = error
    task.finished_at = _now()
    task.prompt_tokens = None
    task.completion_tokens = None
    task.cost_usd = None
    task.provider_connection_id = None
    task.provider_model_id = None
    session.add(task)
    await _notify_task_failed(session, task, company_id, user_id)
    await session.commit()
    return TaskPublic.model_validate(task)


class TaskCreate(BaseModel):
    # extra="forbid": a mistyped field name must 422, not be
    # silently ignored while a default takes its place
    # (cycle hunt 2026-12-30 23:33, backend).
    model_config = ConfigDict(protected_namespaces=(), extra="forbid")

    title: str = Field(min_length=1, max_length=255)
    prompt: MultilineText = Field(min_length=1, max_length=100_000)
    employee_id: str
    priority: StrictInt = Field(default=0, ge=-100, le=100)
    requires_approval: StrictBool = False
    estimated_cost_usd: MoneyOrNone
    max_retries: StrictInt = Field(default=2, ge=0, le=5)

    @field_validator("title")
    @classmethod
    def validate_title(cls, v: str) -> str:
        from app.text_validation import clean_display_name

        return clean_display_name(v, "Title")

    @field_validator("prompt")
    @classmethod
    def validate_prompt(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("Prompt cannot be empty")
        return v.strip()


class TaskUpdate(BaseModel):
    # extra="forbid": a mistyped field name must 422, not be
    # silently ignored while a default takes its place
    # (cycle hunt 2026-12-30 23:33, backend).
    model_config = ConfigDict(protected_namespaces=(), extra="forbid")

    title: str | None = Field(default=None, min_length=1, max_length=255)
    prompt: OptionalMultilineText = Field(default=None, min_length=1, max_length=100_000)
    status: str | None = Field(default=None, max_length=32)

    @field_validator("title")
    @classmethod
    def _title(cls, v: str | None) -> str | None:
        from app.text_validation import clean_optional_display_name

        return clean_optional_display_name(v, "Title")

    @field_validator("prompt")
    @classmethod
    def _not_blank(cls, v: str | None) -> str | None:
        if v is not None and not v.strip():
            raise ValueError("Cannot be empty")
        return v.strip() if v is not None else v


class TaskPublic(BaseModel):
    model_config = ConfigDict(protected_namespaces=(), from_attributes=True)

    id: str
    company_id: str
    employee_id: str
    title: str
    prompt: str
    status: str
    result_text: str | None = None
    error: str | None = None
    provider_connection_id: str | None = None
    provider_model_id: str | None = None
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    cost_usd: float | None = None
    estimated_cost_usd: float | None = None
    cost_estimated: bool = False
    requires_approval: bool = False
    priority: int = 0
    retry_count: int = 0
    max_retries: int = Field(default=2, ge=0, le=5)
    dead_letter: bool = False
    approval_request_id: str | None = None
    injected_memory_ids: str | None = None
    created_at: datetime
    updated_at: datetime
    started_at: datetime | None = None
    finished_at: datetime | None = None


async def get_task_in_company(task_id: str, company_id: str) -> Task | None:
    async with db.async_session_factory() as session:
        stmt = select(Task).where(Task.id == task_id, Task.company_id == company_id)
        result = await session.execute(stmt)
        return result.scalar_one_or_none()


async def get_employee_in_company(employee_id: str, company_id: str) -> Employee | None:
    async with db.async_session_factory() as session:
        stmt = select(Employee).where(Employee.id == employee_id, Employee.company_id == company_id)
        result = await session.execute(stmt)
        return result.scalar_one_or_none()


@router.post("", response_model=TaskPublic, status_code=status.HTTP_201_CREATED)
async def create_task(
    task_in: TaskCreate,
    company_id: str = Query(..., description="Company ID"),
    user: User = Depends(get_current_user),
):
    # Require member+ role to create tasks
    async with db.async_session_factory() as session:
        await require_company_role(session, company_id, user, CompanyRole.MEMBER)

        employee = await get_employee_in_company(task_in.employee_id, company_id)
        if not employee:
            raise NotFoundError("Employee not found")

        # Create task in draft status first, then move to queued
        task = Task(
            company_id=company_id,
            employee_id=task_in.employee_id,
            title=task_in.title,
            prompt=task_in.prompt,
            status=TaskStatus.DRAFT.value,
            priority=task_in.priority,
            requires_approval=task_in.requires_approval,
            estimated_cost_usd=task_in.estimated_cost_usd,
            max_retries=task_in.max_retries,
        )
        session.add(task)
        await session.commit()
        await session.refresh(task)

        # Validate transition to queued
        is_valid, error = validate_status_transition(TaskStatus.DRAFT.value, TaskStatus.QUEUED.value)
        if not is_valid:
            task.status = TaskStatus.CANCELLED.value
            task.finished_at = _now()
            session.add(task)
            await session.commit()
            raise ConflictError(error)

        task.status = TaskStatus.QUEUED.value
        session.add(task)
        await session.commit()
        await session.refresh(task)

    logger.info("task_created", task_id=task.id, company_id=company_id, user_id=user.id)
    return TaskPublic.model_validate(task)


@router.get("", response_model=list[TaskPublic])
async def list_tasks(
    company_id: str | None = Query(None, description="Company ID (optional - lists across all accessible companies)"),
    status_filter: str | None = Query(None, alias="status"),
    dead_letter: bool | None = Query(None),
    user: User = Depends(get_current_user),
):
    async with db.async_session_factory() as session:
        if company_id:
            # Verify viewer+ access
            await require_company_role(session, company_id, user, CompanyRole.VIEWER)
            stmt = select(Task).where(Task.company_id == company_id)
        else:
            # List across all accessible companies
            accessible = await accessible_company_ids(session, user.id)
            if not accessible:
                return []
            stmt = select(Task).where(Task.company_id.in_(accessible))

        if status_filter:
            stmt = stmt.where(Task.status == status_filter)
        if dead_letter is not None:
            stmt = stmt.where(Task.dead_letter == dead_letter)
        stmt = stmt.order_by(Task.priority.desc(), Task.created_at.asc())
        result = await session.execute(stmt)
        tasks = result.scalars().all()

    return [TaskPublic.model_validate(t) for t in tasks]


@router.get("/{task_id}", response_model=TaskPublic)
async def get_task(
    task_id: str,
    company_id: str = Query(..., description="Company ID"),
    user: User = Depends(get_current_user),
):
    async with db.async_session_factory() as session:
        await require_company_role(session, company_id, user, CompanyRole.VIEWER)

    task = await get_task_in_company(task_id, company_id)
    if not task:
        raise NotFoundError("Task not found")

    return TaskPublic.model_validate(task)


@router.patch("/{task_id}", response_model=TaskPublic)
async def update_task(
    task_id: str,
    task_in: TaskUpdate,
    company_id: str = Query(..., description="Company ID"),
    user: User = Depends(get_current_user),
):
    async with db.async_session_factory() as session:
        await require_company_role(session, company_id, user, CompanyRole.MEMBER)

        task = await get_task_in_company(task_id, company_id)
        if not task:
            raise NotFoundError("Task not found")

        # Clients may only cancel via PATCH. Other transitions are
        # owned by the runner/approvals: letting a member PATCH
        # waiting_for_approval->running or running->completed would
        # bypass approval gates and fake results.
        if task_in.status is not None and task_in.status != task.status:
            if task_in.status != TaskStatus.CANCELLED.value:
                raise ConflictError("Invalid transition: task status can only be changed to 'cancelled' via PATCH")
            is_valid, error = validate_status_transition(task.status, task_in.status)
            if not is_valid:
                raise ConflictError(error)

        if task.status == TaskStatus.RUNNING.value and (
            task_in.title is not None or task_in.prompt is not None
        ):
            raise ConflictError("Cannot edit a running task; cancel it first")
        if task_in.title is not None:
            task.title = task_in.title
        if task_in.prompt is not None:
            task.prompt = task_in.prompt
        if task_in.status is not None:
            if task_in.status == TaskStatus.CANCELLED.value and (
                task.status != TaskStatus.CANCELLED.value or task.finished_at is None
            ):
                # Terminal transition: stamp it, or daily-report/usage
                # (which window on finished_at) never see the cancel.
                task.finished_at = _now()
                await _cancel_pending_approvals(session, task.id)
            task.status = task_in.status

        session.add(task)
        await session.commit()
        await session.refresh(task)

    logger.info("task_updated", task_id=task.id, user_id=user.id)
    return TaskPublic.model_validate(task)


@router.delete("/{task_id}")
async def delete_task(
    task_id: str,
    company_id: str = Query(..., description="Company ID"),
    user: User = Depends(get_current_user),
):
    async with db.async_session_factory() as session:
        await require_company_role(session, company_id, user, CompanyRole.MEMBER)

        task = await get_task_in_company(task_id, company_id)
        if not task:
            raise NotFoundError("Task not found")
        if task.status == TaskStatus.RUNNING.value:
            raise ConflictError("Cannot delete a running task; cancel it first")

        # Derived board cards go with the task; history rows keep
        # existing with a nulled task reference (FK-safe delete).
        from sqlalchemy import update as _update

        from app.features7.models import VisualMemory
        from app.models.approval_request import ApprovalRequest
        from app.models.board_card import BoardCard
        from app.models.memory import Memory
        from app.models.skill import SkillUsage
        from app.models.tool_execution import ToolExecution

        await _cancel_pending_approvals(session, task_id)
        await session.execute(delete(BoardCard).where(BoardCard.task_id == task_id))
        for _model in (ApprovalRequest, Memory, ToolExecution, SkillUsage, VisualMemory):
            await session.execute(_update(_model).where(_model.task_id == task_id).values(task_id=None))
        stmt = delete(Task).where(Task.id == task_id)
        result = await session.execute(stmt)
        if result.rowcount != 1:
            # Concurrent delete already removed it after our check;
            # only the request that deletes the row reports success
            # (and writes the tombstone).
            await session.rollback()
            raise NotFoundError("Task not found")
        # Device-sync tombstone, same transaction: incremental clients
        # otherwise keep showing the deleted task forever. deleted_at
        # is strictly after the task's last update so the deletion
        # event sorts after (and is not cursor-filtered behind) the
        # task's final task.updated event.
        from datetime import timedelta as _timedelta

        from app.models.sync_tombstone import SyncTombstone

        deleted_at = _now()
        if task.updated_at is not None and deleted_at <= task.updated_at:
            deleted_at = task.updated_at + _timedelta(microseconds=1)
        session.add(
            SyncTombstone(
                company_id=company_id,
                entity_type="task",
                entity_id=task_id,
                deleted_at=deleted_at,
            )
        )
        await session.commit()

    logger.info("task_deleted", task_id=task_id, user_id=user.id)
    return {"message": "Task deleted"}


def validate_status_transition(from_status: str, to_status: str) -> tuple[bool, str | None]:
    """Validate status transition and return error message if invalid."""
    from app.tasks.lifecycle import validate_transition

    return validate_transition(from_status, to_status)


def build_tool_schema(name: str, description: str, parameters: dict, source: str = "builtin") -> dict:
    """Build an OpenAI tools schema from a tool manifest."""
    return {
        "type": "function",
        "function": {
            "name": name,
            "description": description,
            "parameters": parameters,
        },
    }


def parse_fenced_json_block(text: str) -> dict | None:
    """Parse a fenced JSON block from model output for fallback tool calling."""
    # Look for fenced JSON block: ```json ... ```
    pattern = r"```json\s*(\{.*?\})\s*```"
    match = re.search(pattern, text, re.DOTALL)
    if match:
        try:
            return json.loads(match.group(1))
        except json.JSONDecodeError:
            pass

    # Also try without fence markers
    pattern = r'\{["\']tool["\']\s*:\s*["\'](.+?)["\']\s*,\s*["\']args["\']\s*:\s*(\{.*?\})\s*\}'
    match = re.search(pattern, text, re.DOTALL)
    if match:
        try:
            return {"tool": match.group(1), "args": json.loads(match.group(2))}
        except json.JSONDecodeError:
            pass

    return None


async def load_employee_grants(session: AsyncSession, employee_id: str) -> list[ToolGrant]:
    stmt = select(ToolGrant).where(ToolGrant.employee_id == employee_id)
    return list((await session.execute(stmt)).scalars().all())


async def discover_enabled_mcp_tools(
    session: AsyncSession, company_id: str, employee_id: str | None = None
) -> dict[str, dict]:
    """Best-effort discovery from enabled MCP servers; unreachable servers skipped."""
    from sqlalchemy import or_ as _or

    from app.models.mcp_server import McpServer

    stmt = select(McpServer).where(
        McpServer.company_id == company_id,
        McpServer.enabled == True,
        _or(McpServer.employee_id.is_(None), McpServer.employee_id == employee_id),
    )
    servers = list((await session.execute(stmt)).scalars().all())
    # Only servers this employee actually has a grant for, and prefer the
    # cached discovery: running a task must not spawn every configured
    # stdio command.
    grants = await load_employee_grants(session, employee_id) if employee_id else []
    granted_servers = {
        g.tool_name.split(".")[1] for g in grants if g.tool_name.startswith("mcp.") and len(g.tool_name.split(".")) > 2
    }
    servers = [srv for srv in servers if srv.name in granted_servers]
    discovered: dict[str, dict] = {}
    for server in servers:
        try:
            cached = json.loads(server.discovered_tools) if getattr(server, "discovered_tools", None) else None
            tools = sanitize_discovered_tools(cached) if cached else await mcp_discover_tools(
                server.command or "",
                json.loads(server.args) if server.args else [],
                server.transport,
                server.url,
                None,
                timeout=5.0,
            )
            for tool in tools:
                tool_name = f"mcp.{server.name}.{tool.get('name', '')}"
                discovered[tool_name] = {
                    "name": tool_name,
                    "description": tool.get("description", ""),
                    "parameters": tool.get("inputSchema")
                    or tool.get("parameters")
                    or {"type": "object", "properties": {}},
                    "source": "mcp",
                }
        except Exception:
            pass
    return discovered


def build_tool_schemas(grants: list[ToolGrant], mcp_tools: dict[str, dict]) -> list[dict]:
    """Build OpenAI tool schemas from grants and discovered MCP tools."""
    schemas = []
    seen_names = set()

    for grant in grants:
        if grant.tool_name in seen_names:
            continue
        seen_names.add(grant.tool_name)

        # Check if it's an MCP tool
        if grant.tool_name.startswith("mcp."):
            tool_info = mcp_tools.get(
                grant.tool_name,
                {
                    "name": grant.tool_name,
                    "description": "MCP tool",
                    "parameters": {"type": "object", "properties": {}, "additionalProperties": True},
                },
            )
            schemas.append(
                build_tool_schema(
                    tool_info["name"],
                    tool_info["description"],
                    tool_info["parameters"],
                    "mcp",
                )
            )
        else:
            # Built-in tool - get manifest
            from app.tools.registry import get_manifest

            manifest = get_manifest(grant.tool_name)
            if manifest:
                schemas.append(
                    build_tool_schema(
                        manifest.name,
                        manifest.description,
                        manifest.parameters,
                        "builtin",
                    )
                )

    return schemas


@router.post("/{task_id}/run", response_model=TaskPublic)
async def run_task(
    task_id: str,
    company_id: str = Query(..., description="Company ID"),
    user: User = Depends(get_current_user),
):
    # Require member+ to run tasks
    async with db.async_session_factory() as session:
        await require_company_role(session, company_id, user, CompanyRole.MEMBER)

        from app.archived_guard import ARCHIVED_FROZEN_MESSAGE, company_is_archived

        if await company_is_archived(session, company_id):
            raise ConflictError(ARCHIVED_FROZEN_MESSAGE)

        task = await get_task_in_company(task_id, company_id)
        if not task:
            raise NotFoundError("Task not found")

        # Validate current status allows running
        if task.status not in [TaskStatus.QUEUED.value, TaskStatus.WAITING_FOR_INPUT.value]:
            raise ConflictError(
                f"Task must be in 'queued' or 'waiting_for_input' status to run, current: {task.status}",
            )


        # Get the employee
        employee = await get_employee_in_company(task.employee_id, company_id)
        if not employee:
            return await _fail_task_at_gate(session, task, company_id, user.id, "Employee not found")

        if employee.status in ("inactive", "archived"):
            return await _fail_task_at_gate(session, task, company_id, user.id, "Employee is inactive")

        if not employee.provider_connection_id or not employee.provider_model_id:
            return await _fail_task_at_gate(session, task, company_id, user.id, "Employee has no provider connection or model assigned")

        # Get the provider connection (execution uses employee's provider regardless of runner)
        prov_stmt = select(ProviderConnection).where(ProviderConnection.id == employee.provider_connection_id)
        provider = (await session.execute(prov_stmt)).scalar_one_or_none()
        if not provider:
            return await _fail_task_at_gate(session, task, company_id, user.id, "Provider connection not found")
        # A disabled/inactive provider must not spend: the status
        # was accepted by PATCH but never checked anywhere, so
        # disabling a provider changed nothing (real-use sweep
        # 2026-12-31 07:54 backend). "error" blocks too (sweep
        # 2026-12-31 08:36): it means the last probe failed, so
        # executing would only burn retries against a known-broken
        # endpoint and fail opaquely; the gate message names the
        # recovery (re-test/fix settings). "untested" still runs —
        # first use is how a new provider proves itself. The probe
        # endpoint now maintains active/error so the flag is truthful
        # instead of a stale manual label.
        if provider.status in ("inactive", "disabled", "error"):
            return await _fail_task_at_gate(
                session, task, company_id, user.id,
                "Provider connection is disabled" if provider.status != "error"
                else "Provider connection is in error state; test it (Explore models) or fix its settings, then retry",
            )

        # Call-time SSRF re-check (legacy row / DNS changed since create).
        from app.netenv import provider_call_blocked_reason

        _blocked = await provider_call_blocked_reason(provider.owner_user_id, provider.base_url)
        if _blocked:
            return await _fail_task_at_gate(session, task, company_id, user.id, _blocked)

        # Manual approval gate
        if task.requires_approval and task.approved_at is None:
            approval = ApprovalRequest(
                company_id=company_id,
                task_id=task.id,
                approval_type=ApprovalType.MANUAL.value,
                reason="Manual approval required",
            )
            session.add(approval)
            await session.flush()
            await create_notification(
                session, company_id=company_id, user_id=user.id, kind="approval_requested",
                title="Approval required", body=f"Task \"{task.title}\" is waiting for your approval.",
                related_type="approval", related_id=approval.id,
                data={"task_id": task.id, "task_title": task.title, "employee_id": employee.id,
                      "approval_type": "manual"},
            )
            task.status = TaskStatus.WAITING_FOR_APPROVAL.value
            task.approval_request_id = approval.id
            session.add(task)
            await session.commit()
            await session.refresh(task)
            return TaskPublic.model_validate(task)

        # Check budget before running
        model_id = employee.provider_model_id
        get_pricing_for_model(model_id)

        # Estimate cost (very rough estimate for token count)
        estimated_prompt_tokens = len(task.prompt) // 4  # Rough word count to token estimate
        estimated_completion_tokens = 2000  # Default estimate
        _, _, estimated_cost = CostCalculator.calculate_cost(
            estimated_prompt_tokens,
            estimated_completion_tokens,
            model_id,
        )
        if task.estimated_cost_usd is not None:
            # Client estimate may raise, never lower, the server estimate.
            estimated_cost = max(estimated_cost, task.estimated_cost_usd)

        # Check budgets
        budget_result = await BudgetService.check_task_can_run(
            session,
            company_id,
            employee.id,
            estimated_cost_usd=estimated_cost,
        )

        if not budget_result.allowed:
            return await _fail_task_at_gate(session, task, company_id, user.id, f"BudgetExceeded: {budget_result.reason}")

        # Handle budget auto-pause (company budget exceeded)
        if budget_result.should_pause and task.approved_at is None:
            # Create approval request for budget
            approval = ApprovalRequest(
                company_id=company_id,
                task_id=task.id,
                approval_type=ApprovalType.BUDGET.value,
                reason=budget_result.pause_reason,
            )
            session.add(approval)
            await session.flush()
            await create_notification(
                session, company_id=company_id, user_id=user.id, kind="approval_requested",
                title="Approval required (budget)", body=f"Task \"{task.title}\" paused for budget review.",
                related_type="approval", related_id=approval.id,
                data={"task_id": task.id, "task_title": task.title, "employee_id": employee.id,
                      "approval_type": "budget"},
            )
            task.status = TaskStatus.WAITING_FOR_APPROVAL.value
            task.approval_request_id = approval.id
            session.add(task)
            await session.commit()
            await session.refresh(task)
            await session.refresh(approval)

            logger.info("task_paused_for_budget", task_id=task.id, approval_id=approval.id)
            return TaskPublic.model_validate(task)

        # Check employee per-task cap
        if employee.per_task_cap_usd is not None and estimated_cost > employee.per_task_cap_usd:
            return await _fail_task_at_gate(session, task, company_id, user.id, f"BudgetExceeded: Estimated cost ${estimated_cost:.4f} exceeds employee cap ${employee.per_task_cap_usd:.4f}")

        # Extract all needed data before session closes
        provider_secret_ref = provider.secret_ref
        provider_base_url = provider.base_url
        employee_system_prompt = employee.system_prompt

        # Load grants for this employee
        grants = await load_employee_grants(session, employee.id)

        # Discover MCP tools for enabled servers
        mcp_tools = await discover_enabled_mcp_tools(session, company_id, employee.id)

        # Build tool schemas for the agent
        tool_schemas = build_tool_schemas(grants, mcp_tools)

        # Atomic claim after gates: two concurrent /run calls must not
        # both spend provider quota / execute tools.
        from sqlalchemy import update as _update

        _claim = await session.execute(
            _update(Task)
            .where(
                Task.id == task_id,
                Task.status.in_([TaskStatus.QUEUED.value, TaskStatus.WAITING_FOR_INPUT.value]),
            )
            .values(
                status=TaskStatus.RUNNING.value,
                started_at=_now(),
                # A re-run must not carry the previous run's tokens,
                # cost or finished_at: they would be re-attributed to
                # the new model stamp and re-counted in usage/daily
                # windows while this run is still going (or if it
                # fails). Provenance below describes THIS run only.
                finished_at=None,
                prompt_tokens=None,
                completion_tokens=None,
                cost_usd=None,
                provider_connection_id=employee.provider_connection_id,
                provider_model_id=model_id,
                # Only store a server estimate when pricing is actually
                # known; an unknown model must not read as a $0 estimate.
                estimated_cost_usd=(
                    estimated_cost
                    if CostCalculator.has_known_pricing(model_id)
                    else task.estimated_cost_usd
                ),
                cost_estimated=CostCalculator.has_known_pricing(model_id),
            )
        )
        await session.commit()
        if _claim.rowcount != 1:
            raise ConflictError("Task is already running")

    # Get the secret
    secret_value = retrieve_secret(provider_secret_ref) if provider_secret_ref else None

    # Inject memory into task prompt
    async with db.async_session_factory() as session:
        # Re-fetch task, employee, company for injection
        task_stmt = select(Task).where(Task.id == task_id)
        task = (await session.execute(task_stmt)).scalar_one()
        emp_stmt = select(Employee).where(Employee.id == task.employee_id)
        employee = (await session.execute(emp_stmt)).scalar_one()
        comp_stmt = select(Company).where(Company.id == company_id)
        company = (await session.execute(comp_stmt)).scalar_one()

        # Inject memories
        updated_prompt, injected_ids = await inject_memory_into_task(
            session, task, employee, company, user.id, task.prompt
        )

        # Store injected memory IDs on task
        await store_injected_memory_ids(session, task_id, injected_ids)
        await session.commit()

    # Make the adapter call with agent loop
    try:
        config = OpenAIConfig(
            base_url=provider_base_url,
            secret_ref=provider_secret_ref,
        )
        adapter = OpenAIAdapter(config)

        total_prompt_tokens = 0
        total_completion_tokens = 0

        # Build system prompt with tool notice
        system_prompt = employee_system_prompt or "You are a helpful AI assistant."
        try:
            from app.skills.service import build_skill_context as _bsc

            async with db.async_session_factory() as _ss:
                _ctx = await _bsc(_ss, employee.id, updated_prompt, context="task", task_id=task_id)
            if _ctx:
                system_prompt += "\n\n" + _ctx
        except Exception:
            pass
        if tool_schemas:
            system_prompt += f"\n\nAvailable tools: {len(tool_schemas)} tools are available. Use them when needed to complete the task."

        # Build messages starting with system prompt and user prompt (with injected memory)
        messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": updated_prompt},
        ]

        tools_unsupported = False
        async with _task_semaphore:
            for iteration in range(MAX_AGENT_ITERATIONS):
                # Archived mid-run: stop before any further provider
                # spend or tool execution.
                async with db.async_session_factory() as _freeze_session:
                    from app.archived_guard import company_is_archived as _is_archived

                    if await _is_archived(_freeze_session, company_id):
                        raise ConflictError(ARCHIVED_FROZEN_MESSAGE)
                try:
                    # Try with tools if we have any
                    if tool_schemas and not tools_unsupported:
                        try:
                            completion = await adapter.chat_completion_messages(
                                messages=messages,
                                tools=tool_schemas,
                                secret_value=secret_value,
                                model=model_id,
                            )
                        except Exception as e:
                            # Check if it's a 4xx error (tools param not supported)
                            error_msg = str(e).lower()
                            logger.info("agent_tools_call_failed", error=error_msg[:200], iteration=iteration)
                            if any(x in error_msg for x in ("400", "422", "request", "tool")):
                                # Fallback: retry without tools but suggest tool use in prompt
                                tools_unsupported = True
                                if iteration == 0:  # Only once
                                    tool_list = "\n".join(
                                        f"- {t['function']['name']}: {t['function'].get('description', '')} args schema: {json.dumps(t['function'].get('parameters', {}))}"
                                        for t in tool_schemas
                                    )
                                    messages[-1]["content"] = (
                                        updated_prompt
                                        + "\n\nAvailable tools:\n"
                                        + tool_list
                                        + "\n\nTo use a tool, respond with ONLY a JSON block like:\n"
                                        '```json {"tool": "tool_name", "args": {...}}\n```'
                                    )
                                    completion = await adapter.chat_completion_messages(
                                        messages=messages,
                                        tools=None,
                                        secret_value=secret_value,
                                        model=model_id,
                                    )
                                else:
                                    raise
                            else:
                                raise
                    elif tool_schemas:
                        # Tools granted but provider lacks tool-calling: fenced-JSON loop
                        completion = await adapter.chat_completion_messages(
                            messages=messages,
                            tools=None,
                            secret_value=secret_value,
                            model=model_id,
                        )
                    else:
                        # No tools granted: original single-turn path
                        completion = await adapter.chat_completion(
                            system_prompt=system_prompt,
                            user_prompt=updated_prompt,
                            secret_value=secret_value,
                            model=model_id,
                        )

                    # Extract usage tokens (provider payload is untrusted):
                    # accept integral floats (some providers emit 10.0),
                    # ignore bools/strings/negatives, and clamp absurd
                    # values so a hostile/buggy provider cannot overflow
                    # the token columns or fabricate a giant cost.
                    if isinstance(completion.usage, dict):
                        for _k in ("prompt_tokens", "completion_tokens"):
                            _v = completion.usage.get(_k, 0)
                            if isinstance(_v, bool) or not isinstance(_v, (int, float)):
                                continue
                            if _v != _v or _v in (float("inf"), float("-inf")):
                                continue
                            _v = int(_v)
                            if _v <= 0:
                                continue
                            _v = min(_v, 10_000_000)
                            if _k == "prompt_tokens":
                                total_prompt_tokens += _v
                            else:
                                total_completion_tokens += _v

                    # Get the assistant's response
                    if not completion.choices or not isinstance(completion.choices[0], dict):
                        raise RuntimeError("Provider returned no choices")
                    choice = completion.choices[0]
                    # Normalize untrusted provider payload: content may
                    # be parts/null/number/dict, message may be missing
                    # or non-dict. extract_text_* handles str/parts and
                    # returns "" for anything else.
                    message_content = adapter.extract_text_from_completion(completion)
                    tool_calls = []
                    _msg = choice.get("message")
                    if isinstance(_msg, dict):
                        _tc = _msg.get("tool_calls")
                        if isinstance(_tc, list):
                            tool_calls = _tc[:10]
                    if (
                        not message_content
                        and not tool_calls
                        and not any(m.get("role") == "tool" for m in messages)
                    ):
                        # Empty completion with nothing to show for it:
                        # fail loudly instead of "completed" with an
                        # empty result (silent wrong success).
                        raise RuntimeError("Provider returned empty content")

                    # Append assistant message to conversation
                    assistant_msg = {"role": "assistant", "content": message_content}
                    if tool_calls:
                        assistant_msg["tool_calls"] = tool_calls

                    # Handle tool calls if present
                    if tool_calls:
                        messages.append(assistant_msg)

                        for tool_call in tool_calls:
                            if not isinstance(tool_call, dict):
                                continue
                            _fn = tool_call.get("function") if isinstance(tool_call.get("function"), dict) else {}
                            tool_name = _fn.get("name") or tool_call.get("name")
                            if not isinstance(tool_name, str) or not tool_name:
                                continue
                            args = _fn.get("arguments", {}) or tool_call.get("arguments", {})

                            # Try to parse args if it's a string (JSON)
                            if isinstance(args, str):
                                try:
                                    args = json.loads(args)
                                except json.JSONDecodeError:
                                    args = {}
                            if not isinstance(args, dict):
                                args = {}

                            # Execute the tool
                            async with db.async_session_factory() as tool_session:
                                tool_result = await execute_tool(
                                    tool_session,
                                    company_id=company_id,
                                    employee_id=employee.id,
                                    task_id=task.id,
                                    tool_name=tool_name,
                                    args=args,
                                )

                            # Append tool result to messages
                            tool_result_msg = {
                                "role": "tool",
                                "tool_call_id": tool_call.get("id"),
                                "content": json.dumps(tool_result),
                            }
                            messages.append(tool_result_msg)
                    else:
                        # Fallback: model may request a tool via fenced JSON block
                        fenced_tool = parse_fenced_json_block(message_content or "") if tool_schemas else None
                        if fenced_tool and fenced_tool.get("tool") and iteration < MAX_AGENT_ITERATIONS - 1:
                            messages.append(assistant_msg)
                            async with db.async_session_factory() as tool_session:
                                tool_result = await execute_tool(
                                    tool_session,
                                    company_id=company_id,
                                    employee_id=employee.id,
                                    task_id=task.id,
                                    tool_name=fenced_tool["tool"],
                                    args=fenced_tool.get("args") if isinstance(fenced_tool.get("args"), dict) else {},
                                )
                            messages.append(
                                {
                                    "role": "user",
                                    "content": f"Tool result: {json.dumps(tool_result)}. Now give the final answer.",
                                }
                            )
                            continue
                        break

                except Exception as e:
                    # Check if it's a tool fallback case
                    if "tools" in str(e).lower() or "400" in str(e):
                        # Try to parse fenced JSON block from the last message
                        fenced_tool = parse_fenced_json_block(message_content) if "message_content" in dir() else None
                        if fenced_tool and "tool" in fenced_tool:
                            # Execute the requested tool
                            async with db.async_session_factory() as tool_session:
                                tool_result = await execute_tool(
                                    tool_session,
                                    company_id=company_id,
                                    employee_id=employee.id,
                                    task_id=task.id,
                                    tool_name=fenced_tool["tool"],
                                    args=fenced_tool.get("args", {}),
                                )

                            # Append tool result and continue
                            tool_result_msg = {
                                "role": "user",
                                "content": f"Tool result: {json.dumps(tool_result)}",
                            }
                            messages.append(tool_result_msg)
                            continue
                    raise

        # Get final result text
        result_text = adapter.extract_text_from_completion(completion) if completion.choices else ""

        # If no result text but we have tool call results, compile them
        if not result_text.strip():
            tool_results = [m for m in messages if m.get("role") == "tool"]
            if tool_results:
                result_text = "\n".join(
                    f"Tool {m.get('tool_call_id', 'unknown')}: {m.get('content', '')}" for m in tool_results
                )

        # Calculate actual cost
        _, _, cost_usd = CostCalculator.calculate_cost(total_prompt_tokens, total_completion_tokens, model_id)

        # Update task with result
        async with db.async_session_factory() as session:
            from app.archived_guard import company_is_archived as _is_archived_final

            if await _is_archived_final(session, company_id):
                raise ConflictError(ARCHIVED_FROZEN_MESSAGE)
            stmt = select(Task).where(Task.id == task_id)
            db_task = (await session.execute(stmt)).scalar_one_or_none()
            if db_task is None:
                raise ConflictError("Task was deleted while running")
            _cancelled_mid_run = db_task.status == TaskStatus.CANCELLED.value

            if not _cancelled_mid_run:
                db_task.status = TaskStatus.COMPLETED.value
            db_task.result_text = result_text
            db_task.provider_connection_id = employee.provider_connection_id
            db_task.provider_model_id = model_id
            db_task.prompt_tokens = total_prompt_tokens
            db_task.completion_tokens = total_completion_tokens
            db_task.cost_usd = cost_usd
            db_task.finished_at = _now()
            session.add(db_task)

            # Record costs in budget tracking
            await BudgetService.record_task_cost(
                session,
                company_id,
                employee.id,
                cost_usd,
            )

            # Auto-capture memory on task completion
            if _settings.MEMORY_AUTO_CAPTURE and result_text and not _cancelled_mid_run:
                # Check if result looks secret-bearing
                from app.memory.service import contains_secret

                if not contains_secret(result_text):
                    # Truncate content to 500 chars
                    captured_content = result_text[:500]
                    if len(result_text) > 500:
                        captured_content += "... [truncated]"

                    scope = _settings.MEMORY_AUTO_CAPTURE_SCOPE
                    try:
                        await MemoryService.create_memory(
                            session,
                            owner_user_id=user.id,
                            title=task.title,
                            content=captured_content,
                            scope=scope,
                            company_id=company_id if scope in ("company", "employee", "task") else None,
                            employee_id=employee.id if scope in ("employee", "task") else None,
                            task_id=task.id if scope == "task" else None,
                            source=MemorySource.AUTO.value,
                        )
                        logger.info("memory_auto_captured", task_id=task_id, scope=scope)
                    except Exception as e:
                        logger.warning("memory_auto_capture_failed", task_id=task_id, error=str(e))

            if not _cancelled_mid_run:
                await create_notification(
                session, company_id=company_id, user_id=user.id, kind="task_completed",
                title="Task completed", body=f"Task \"{db_task.title}\" completed.",
                related_type="task", related_id=db_task.id,
                data={"task_title": db_task.title, "employee_id": employee.id, "status": db_task.status,
                      "provider_model_id": model_id, "prompt_tokens": total_prompt_tokens,
                      "completion_tokens": total_completion_tokens, "cost_usd": cost_usd},
                )
            await session.commit()
            await session.refresh(db_task)

            logger.info(
                "task_completed",
                task_id=task_id,
                user_id=user.id,
                prompt_tokens=total_prompt_tokens,
                completion_tokens=total_completion_tokens,
                cost_usd=cost_usd,
            )
            return TaskPublic.model_validate(db_task)

    except Exception as e:
        logger.error("task_failed", task_id=task_id, error=str(e))

        async with db.async_session_factory() as session:
            stmt = select(Task).where(Task.id == task_id)
            db_task = (await session.execute(stmt)).scalar_one_or_none()
            if db_task is None:
                raise ConflictError("Task was deleted while running") from None
            from app.archived_guard import company_is_archived as _is_archived_err

            if await _is_archived_err(session, company_id):
                # Frozen mid-run: park as queued for after unarchive;
                # no retry burn, no failure notification, no spend.
                if db_task.status == TaskStatus.RUNNING.value:
                    db_task.status = TaskStatus.QUEUED.value
                    session.add(db_task)
                    await session.commit()
                    await session.refresh(db_task)
                return TaskPublic.model_validate(db_task)
            if db_task.status == TaskStatus.CANCELLED.value:
                # Cancelled mid-run: keep it cancelled, do not retry.
                if db_task.finished_at is None:
                    db_task.finished_at = _now()
                    session.add(db_task)
                    await session.commit()
                    await session.refresh(db_task)
                return TaskPublic.model_validate(db_task)

            if db_task.retry_count < db_task.max_retries:
                db_task.retry_count += 1
                db_task.status = TaskStatus.QUEUED.value
                db_task.error = str(e)
                session.add(db_task)
                await session.commit()
                should_retry = True
            else:
                db_task.status = TaskStatus.FAILED.value
                db_task.dead_letter = True
                db_task.error = str(e)
                db_task.finished_at = _now()
                session.add(db_task)
                await _notify_task_failed(session, db_task, company_id, user.id)
                await session.commit()
                await session.refresh(db_task)
                should_retry = False
                result = TaskPublic.model_validate(db_task)

        if should_retry:
            return await run_task(task_id, company_id, user)
        return result
