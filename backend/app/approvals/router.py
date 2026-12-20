"""Approval request API endpoints.

Provides endpoints for listing, approving, and rejecting approval requests.
"""

from datetime import datetime, timezone
from typing import List, Optional

import structlog
from fastapi import APIRouter, Depends, Query, status
from pydantic import BaseModel, ConfigDict, field_validator

from app import db
from app.db import User
from sqlalchemy import select
from app.auth import get_current_user
from app.errors import (
    ErrorCodes,
    NotFoundError,
    ValidationError,
    ConflictError,
    PermissionDeniedError,
    error_response,
)
from app.models.approval_request import (
    ApprovalRequest,
    ApprovalStatus,
    ApprovalType,
)
from app.models.task import Task, TaskStatus
from app.collab.permissions import (
    require_company_role,
    CompanyRole,
    accessible_company_ids,
)

logger = structlog.get_logger()

router = APIRouter(prefix="/approvals", tags=["approvals"])


class ApprovalRequestPublic(BaseModel):
    model_config = ConfigDict(protected_namespaces=(), from_attributes=True)

    id: str
    company_id: str
    task_id: Optional[str] = None
    approval_type: str
    status: str
    reason: Optional[str] = None
    requested_at: datetime
    reviewed_at: Optional[datetime] = None
    reviewer_user_id: Optional[str] = None
    requested_by: Optional[str] = None


class ApprovalAction(BaseModel):
    model_config = ConfigDict(protected_namespaces=())

    reason: Optional[str] = None
    reviewer_note: Optional[str] = None


async def get_approval_in_company(
    approval_id: str, company_id: str
) -> Optional[ApprovalRequest]:
    async with db.async_session_factory() as session:
        from sqlalchemy import select
        stmt = select(ApprovalRequest).where(
            ApprovalRequest.id == approval_id,
            ApprovalRequest.company_id == company_id,
        )
        result = await session.execute(stmt)
        return result.scalar_one_or_none()


@router.get("", response_model=List[ApprovalRequestPublic])
async def list_pending_approvals(
    company_id: Optional[str] = Query(None, description="Company ID (optional - lists across all accessible companies)"),
    status: Optional[str] = Query(None, description="Filter by status (pending, approved, rejected)"),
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
        approval.reviewed_at = datetime.now(timezone.utc)
        approval.reviewer_user_id = user.id
        approval.reviewer_note = action.reviewer_note
        session.add(approval)

        # Resume the task if it exists
        if approval.task_id:
            task_stmt = select(Task).where(Task.id == approval.task_id)
            task = (await session.execute(task_stmt)).scalar_one_or_none()

            if task and task.status == TaskStatus.WAITING_FOR_APPROVAL.value:
                task.status = TaskStatus.QUEUED.value
                task.approved_at = datetime.now(timezone.utc).replace(tzinfo=None)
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
        await run_task(resume_task_id, company_id, user)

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
        approval.reviewed_at = datetime.now(timezone.utc)
        approval.reviewer_user_id = user.id
        approval.reviewer_note = action.reviewer_note
        approval.reason = action.reason
        session.add(approval)

        # Cancel the task if it exists
        if approval.task_id:
            task_stmt = select(Task).where(Task.id == approval.task_id)
            task = (await session.execute(task_stmt)).scalar_one_or_none()

            if task and task.status == TaskStatus.WAITING_FOR_APPROVAL.value:
                task.status = TaskStatus.CANCELLED.value
                task.error = action.reason or "Task rejected by approver"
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