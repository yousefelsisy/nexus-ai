"""Approval request API endpoints.

Provides endpoints for listing, approving, and rejecting approval requests.
"""

from datetime import UTC, datetime

import structlog
from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select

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
    model_config = ConfigDict(protected_namespaces=())

    reason: str | None = Field(default=None, max_length=2000)
    reviewer_note: str | None = Field(default=None, max_length=2000)


async def get_approval_in_company(approval_id: str, company_id: str) -> ApprovalRequest | None:
    async with db.async_session_factory() as session:
        from sqlalchemy import select

        stmt = select(ApprovalRequest).where(
            ApprovalRequest.id == approval_id,
            ApprovalRequest.company_id == company_id,
        )
        result = await session.execute(stmt)
        return result.scalar_one_or_none()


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
    company_id: str = Query(..., description="Company ID"),
    user: User = Depends(get_current_user),
):
    """Approve an approval request and resume the associated task."""
    async with db.async_session_factory() as session:
        # Require admin+ to approve (separation of duties)
        await require_company_role(session, company_id, user, CompanyRole.ADMIN)

        # Get the approval request
        stmt = select(ApprovalRequest).where(
            ApprovalRequest.id == approval_id,
            ApprovalRequest.company_id == company_id,
            ApprovalRequest.status == ApprovalStatus.PENDING.value,
        )
        approval = (await session.execute(stmt)).scalar_one_or_none()

        if not approval:
            raise NotFoundError("Approval request not found or not pending")

        # Update approval status
        approval.status = ApprovalStatus.APPROVED.value
        approval.reviewed_at = _now()
        approval.reviewer_user_id = user.id
        approval.reviewer_note = action.reviewer_note
        session.add(approval)

        # Resume the task if it exists
        if approval.task_id:
            task_stmt = select(Task).where(Task.id == approval.task_id, Task.company_id == company_id)
            task = (await session.execute(task_stmt)).scalar_one_or_none()

            if task and task.status == TaskStatus.WAITING_FOR_APPROVAL.value:
                task.status = TaskStatus.QUEUED.value
                task.approved_at = _now()
                session.add(task)
                resume_task_id = task.id
            else:
                resume_task_id = None
        else:
            resume_task_id = None

        await session.commit()
        result = ApprovalRequestPublic.model_validate(approval)

    if resume_task_id:
        from app.tasks.router import run_task

        try:
            await run_task(resume_task_id, company_id, user)
        except Exception:
            # The approval is already committed; a resume race (task
            # cancelled/deleted meanwhile) must not report failure.
            logger.warning("approval_resume_failed", approval_id=approval_id, task_id=resume_task_id)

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

        # Get the approval request
        stmt = select(ApprovalRequest).where(
            ApprovalRequest.id == approval_id,
            ApprovalRequest.company_id == company_id,
            ApprovalRequest.status == ApprovalStatus.PENDING.value,
        )
        approval = (await session.execute(stmt)).scalar_one_or_none()

        if not approval:
            raise NotFoundError("Approval request not found or not pending")

        # Update approval status
        approval.status = ApprovalStatus.REJECTED.value
        approval.reviewed_at = _now()
        approval.reviewer_user_id = user.id
        approval.reviewer_note = action.reviewer_note
        if action.reason:
            # Keep the original request reason when the reviewer gave
            # none; overwriting with None erases why approval was
            # needed (and sync then propagates a null reason).
            approval.reason = action.reason
        session.add(approval)

        # Cancel the task if it exists
        if approval.task_id:
            task_stmt = select(Task).where(Task.id == approval.task_id, Task.company_id == company_id)
            task = (await session.execute(task_stmt)).scalar_one_or_none()

            if task and task.status == TaskStatus.WAITING_FOR_APPROVAL.value:
                task.status = TaskStatus.CANCELLED.value
                task.error = action.reason or "Task rejected by approver"
                task.finished_at = _now()
                session.add(task)

        await session.commit()

    logger.info("approval_rejected", approval_id=approval_id, user_id=user.id)
    return ApprovalRequestPublic.model_validate(approval)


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
