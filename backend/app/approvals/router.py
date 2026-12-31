"""Approval request API endpoints.

Provides endpoints for listing, approving, and rejecting approval requests.
"""

from datetime import UTC, datetime

import structlog
from fastapi import APIRouter, BackgroundTasks, Depends, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select, update

from app import db
from app.auth import get_current_user
from app.collab.permissions import (
    CompanyRole,
    accessible_company_ids,
    require_company_role,
)
from app.db import User
from app.errors import (
    NotFoundError,
)
from app.models.approval_request import (
    ApprovalRequest,
    ApprovalStatus,
)
from app.models.task import Task, TaskStatus
from app.text_validation import OptionalMultilineText

logger = structlog.get_logger()

router = APIRouter(prefix="/approvals", tags=["approvals"])


def _now() -> datetime:
    """Naive UTC, matching every stored timestamp in this codebase."""
    return datetime.now(UTC).replace(tzinfo=None)


class ApprovalRequestPublic(BaseModel):
    model_config = ConfigDict(protected_namespaces=(), from_attributes=True)

    id: str
    company_id: str
    task_id: str | None = None
    approval_type: str
    status: str
    reason: str | None = None
    requested_at: datetime
    reviewed_at: datetime | None = None
    reviewer_user_id: str | None = None
    requested_by: str | None = None


class ApprovalAction(BaseModel):
    # extra="forbid": a mistyped field name must 422, not be
    # silently ignored while a default takes its place
    # (cycle hunt 2026-12-30 23:33, backend).
    model_config = ConfigDict(protected_namespaces=(), extra="forbid")

    # OptionalMultilineText: a reject reason lands in task.error and
    # the reviewer note in sync events; NUL/bidi must not be stored
    # (real-use sweep 2026-12-31 05:54 backend).
    reason: OptionalMultilineText = Field(default=None, max_length=2000)
    reviewer_note: OptionalMultilineText = Field(default=None, max_length=2000)


async def get_approval_in_company(approval_id: str, company_id: str) -> ApprovalRequest | None:
    async with db.async_session_factory() as session:
        from sqlalchemy import select

        stmt = select(ApprovalRequest).where(
            ApprovalRequest.id == approval_id,
            ApprovalRequest.company_id == company_id,
        )
        result = await session.execute(stmt)
        return result.scalar_one_or_none()


async def _resume_task(task_id: str, company_id: str, user: User, approval_id: str) -> None:
    from app.tasks.router import run_task

    try:
        await run_task(task_id, company_id, user)
    except Exception:
        # The approval is already committed; a resume race (task
        # cancelled/deleted meanwhile) must not report failure.
        logger.warning("approval_resume_failed", approval_id=approval_id, task_id=task_id)


@router.get("", response_model=list[ApprovalRequestPublic])
async def list_pending_approvals(
    company_id: str | None = Query(None, description="Company ID (optional - lists across all accessible companies)"),
    status: str | None = Query(None, description="Filter by status (pending, approved, rejected)"),
    user: User = Depends(get_current_user),
):
    """List approval requests for the company. Filters to pending by default."""
    async with db.async_session_factory() as session:
        if company_id:
            # Verify viewer+ access
            await require_company_role(session, company_id, user, CompanyRole.VIEWER)
            stmt = select(ApprovalRequest).where(
                ApprovalRequest.company_id == company_id,
            )
        else:
            # List across all accessible companies
            accessible = await accessible_company_ids(session, user.id)
            if not accessible:
                return []
            stmt = select(ApprovalRequest).where(
                ApprovalRequest.company_id.in_(accessible),
            )

        if status:
            stmt = stmt.where(ApprovalRequest.status == status)
        else:
            # Default to pending
            stmt = stmt.where(ApprovalRequest.status == ApprovalStatus.PENDING.value)

        result = await session.execute(stmt)
        requests = result.scalars().all()

    return [ApprovalRequestPublic.model_validate(r) for r in requests]


@router.post("/{approval_id}/approve", response_model=ApprovalRequestPublic)
async def approve_request(
    approval_id: str,
    action: ApprovalAction,
    background_tasks: BackgroundTasks,
    company_id: str = Query(..., description="Company ID"),
    user: User = Depends(get_current_user),
):
    """Approve an approval request and resume the associated task."""
    async with db.async_session_factory() as session:
        # Require admin+ to approve (separation of duties)
        await require_company_role(session, company_id, user, CompanyRole.ADMIN)

        # Atomically claim pending -> approved: read-check-then-write
        # let concurrent approve+reject both win (a rejected approval
        # whose task still ran, duplicated provider calls). Exactly
        # one decision may claim the row; losers get the same 404 as
        # a sequential second decision.
        approval = (
            await session.execute(
                select(ApprovalRequest).where(
                    ApprovalRequest.id == approval_id,
                    ApprovalRequest.company_id == company_id,
                    ApprovalRequest.status == ApprovalStatus.PENDING.value,
                )
            )
        ).scalar_one_or_none()
        if not approval:
            raise NotFoundError("Approval request not found or not pending")
        task_id = approval.task_id
        claim = await session.execute(
            update(ApprovalRequest)
            .where(
                ApprovalRequest.id == approval_id,
                ApprovalRequest.company_id == company_id,
                ApprovalRequest.status == ApprovalStatus.PENDING.value,
            )
            .values(
                status=ApprovalStatus.APPROVED.value,
                reviewed_at=_now(),
                reviewer_user_id=user.id,
                reviewer_note=action.reviewer_note,
            )
        )
        if claim.rowcount != 1:
            await session.rollback()
            raise NotFoundError("Approval request not found or not pending")

        # Resume the task if it exists (conditional transition, so a
        # task cancelled meanwhile is not resurrected).
        resume_task_id = None
        if task_id:
            moved = await session.execute(
                update(Task)
                .where(
                    Task.id == task_id,
                    Task.company_id == company_id,
                    Task.status == TaskStatus.WAITING_FOR_APPROVAL.value,
                )
                .values(status=TaskStatus.QUEUED.value, approved_at=_now())
            )
            if moved.rowcount == 1:
                resume_task_id = task_id

        await session.commit()
        await session.refresh(approval)
        result = ApprovalRequestPublic.model_validate(approval)

    if resume_task_id:
        # Resume after the response is sent: awaiting run_task here
        # froze the approve response for the whole task run (up to
        # the provider timeout, ~120s for an unreachable provider).
        # The approval is already committed and the task is queued;
        # its outcome lands on the task row + notifications. If the
        # process dies before the background run, the startup resume
        # in app.main re-queues and runs it.
        background_tasks.add_task(
            _resume_task, resume_task_id, company_id, user, approval_id
        )

    logger.info("approval_approved", approval_id=approval_id, user_id=user.id)
    return result


@router.post("/{approval_id}/reject", response_model=ApprovalRequestPublic)
async def reject_request(
    approval_id: str,
    action: ApprovalAction,
    company_id: str = Query(..., description="Company ID"),
    user: User = Depends(get_current_user),
):
    """Reject an approval request and cancel the associated task."""
    async with db.async_session_factory() as session:
        # Require member+ to reject
        await require_company_role(session, company_id, user, CompanyRole.ADMIN)

        # Atomically claim pending -> rejected (see approve: a
        # concurrent approve must not also win and run the task).
        approval = (
            await session.execute(
                select(ApprovalRequest).where(
                    ApprovalRequest.id == approval_id,
                    ApprovalRequest.company_id == company_id,
                    ApprovalRequest.status == ApprovalStatus.PENDING.value,
                )
            )
        ).scalar_one_or_none()
        if not approval:
            raise NotFoundError("Approval request not found or not pending")
        task_id = approval.task_id
        values = {
            "status": ApprovalStatus.REJECTED.value,
            "reviewed_at": _now(),
            "reviewer_user_id": user.id,
            "reviewer_note": action.reviewer_note,
        }
        if action.reason:
            # Keep the original request reason when the reviewer gave
            # none; overwriting with None erases why approval was
            # needed (and sync then propagates a null reason).
            values["reason"] = action.reason
        claim = await session.execute(
            update(ApprovalRequest)
            .where(
                ApprovalRequest.id == approval_id,
                ApprovalRequest.company_id == company_id,
                ApprovalRequest.status == ApprovalStatus.PENDING.value,
            )
            .values(**values)
        )
        if claim.rowcount != 1:
            await session.rollback()
            raise NotFoundError("Approval request not found or not pending")

        # Cancel the task if it is still waiting (conditional, so a
        # task already queued/running is not clobbered).
        if task_id:
            await session.execute(
                update(Task)
                .where(
                    Task.id == task_id,
                    Task.company_id == company_id,
                    Task.status == TaskStatus.WAITING_FOR_APPROVAL.value,
                )
                .values(
                    status=TaskStatus.CANCELLED.value,
                    error=action.reason or "Task rejected by approver",
                    finished_at=_now(),
                )
            )

        await session.commit()
        await session.refresh(approval)
        result = ApprovalRequestPublic.model_validate(approval)

    logger.info("approval_rejected", approval_id=approval_id, user_id=user.id)
    return result


@router.get("/{approval_id}", response_model=ApprovalRequestPublic)
async def get_approval(
    approval_id: str,
    company_id: str = Query(..., description="Company ID"),
    user: User = Depends(get_current_user),
):
    """Get a specific approval request."""
    async with db.async_session_factory() as session:
        await require_company_role(session, company_id, user, CompanyRole.VIEWER)

    approval = await get_approval_in_company(approval_id, company_id)
    if not approval:
        raise NotFoundError("Approval request not found")

    return ApprovalRequestPublic.model_validate(approval)
