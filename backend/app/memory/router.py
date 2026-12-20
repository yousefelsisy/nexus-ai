"""Memory API endpoints with access control."""

import structlog
from datetime import datetime, timezone
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, ConfigDict, field_validator
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import User
from app.auth import get_current_user
from app import db
from app.models.memory import Memory, MemoryScope, MemorySource
from app.models.company import Company
from app.models.employee import Employee
from app.models.task import Task
from app.memory.service import MemoryService
from app.collab.permissions import (
    require_company_role,
    can_write_memory,
    CompanyRole,
)

logger = structlog.get_logger()

router = APIRouter(prefix="/memory", tags=["memory"])


class MemoryCreate(BaseModel):
    model_config = ConfigDict(protected_namespaces=())

    title: str
    content: str
    scope: str
    company_id: Optional[str] = None
    employee_id: Optional[str] = None
    task_id: Optional[str] = None
    pinned: bool = False
    expires_at: Optional[datetime] = None
    source: str = MemorySource.MANUAL.value

    @field_validator("title")
    @classmethod
    def validate_title(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("Title cannot be empty")
        return v.strip()

    @field_validator("content")
    @classmethod
    def validate_content(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("Content cannot be empty")
        return v.strip()

    @field_validator("scope")
    @classmethod
    def validate_scope(cls, v: str) -> str:
        try:
            MemoryScope(v)
        except ValueError:
            raise ValueError(f"Invalid scope: {v}. Must be one of: {[s.value for s in MemoryScope]}")
        return v


class MemoryUpdate(BaseModel):
    model_config = ConfigDict(protected_namespaces=())

    title: Optional[str] = None
    content: Optional[str] = None
    pinned: Optional[bool] = None
    archived: Optional[bool] = None
    expires_at: Optional[datetime] = None


class MemoryPublic(BaseModel):
    model_config = ConfigDict(protected_namespaces=(), from_attributes=True)

    id: str
    owner_user_id: str
    company_id: Optional[str] = None
    employee_id: Optional[str] = None
    task_id: Optional[str] = None
    scope: str
    title: str
    content: str
    pinned: bool
    archived: bool
    expires_at: Optional[datetime] = None
    source: str
    created_at: datetime
    updated_at: datetime


class MemorySearchRequest(BaseModel):
    model_config = ConfigDict(protected_namespaces=())

    q: str
    scope: Optional[str] = None
    company_id: Optional[str] = None
    employee_id: Optional[str] = None
    limit: int = 20


class MemorySearchResponse(BaseModel):
    model_config = ConfigDict(protected_namespaces=())

    results: List[MemoryPublic]
    total: int


class RetentionRunRequest(BaseModel):
    model_config = ConfigDict(protected_namespaces=())

    company_id: Optional[str] = None
    policy: str = "archive"  # "archive" or "delete"


class RetentionRunResponse(BaseModel):
    model_config = ConfigDict(protected_namespaces=())

    processed: int


@router.post("", response_model=MemoryPublic, status_code=status.HTTP_201_CREATED)
async def create_memory(
    memory_in: MemoryCreate,
    user: User = Depends(get_current_user),
):
    """Create a new memory with access validation."""
    # Validate scope-specific requirements and permissions
    if memory_in.scope == MemoryScope.COMPANY.value:
        if not memory_in.company_id:
            raise HTTPException(400, "company_id required for company scope")
        async with db.async_session_factory() as session:
            await require_company_role(session, memory_in.company_id, user, CompanyRole.MEMBER)
            memory = await MemoryService.create_memory(
                session,
                owner_user_id=user.id,
                title=memory_in.title,
                content=memory_in.content,
                scope=memory_in.scope,
                company_id=memory_in.company_id,
                employee_id=memory_in.employee_id,
                task_id=memory_in.task_id,
                pinned=memory_in.pinned,
                expires_at=memory_in.expires_at,
                source=memory_in.source,
            )
            await session.commit()
            await session.refresh(memory)
    elif memory_in.scope == MemoryScope.EMPLOYEE.value:
        if not memory_in.employee_id:
            raise HTTPException(400, "employee_id required for employee scope")
        async with db.async_session_factory() as session:
            # Get employee's company
            stmt = select(Employee).where(Employee.id == memory_in.employee_id)
            employee = (await session.execute(stmt)).scalar_one_or_none()
            if not employee:
                raise HTTPException(404, "Employee not found")
            await require_company_role(session, employee.company_id, user, CompanyRole.MEMBER)
            memory = await MemoryService.create_memory(
                session,
                owner_user_id=user.id,
                title=memory_in.title,
                content=memory_in.content,
                scope=memory_in.scope,
                company_id=memory_in.company_id,
                employee_id=memory_in.employee_id,
                task_id=memory_in.task_id,
                pinned=memory_in.pinned,
                expires_at=memory_in.expires_at,
                source=memory_in.source,
            )
            await session.commit()
            await session.refresh(memory)
    elif memory_in.scope == MemoryScope.TASK.value:
        if not memory_in.task_id:
            raise HTTPException(400, "task_id required for task scope")
        async with db.async_session_factory() as session:
            # Get task's company
            stmt = select(Task).where(Task.id == memory_in.task_id)
            task = (await session.execute(stmt)).scalar_one_or_none()
            if not task:
                raise HTTPException(404, "Task not found")
            await require_company_role(session, task.company_id, user, CompanyRole.MEMBER)
            memory = await MemoryService.create_memory(
                session,
                owner_user_id=user.id,
                title=memory_in.title,
                content=memory_in.content,
                scope=memory_in.scope,
                company_id=memory_in.company_id,
                employee_id=memory_in.employee_id,
                task_id=memory_in.task_id,
                pinned=memory_in.pinned,
                expires_at=memory_in.expires_at,
                source=memory_in.source,
            )
            await session.commit()
            await session.refresh(memory)
    else:
        # USER scope - no company membership required
        async with db.async_session_factory() as session:
            memory = await MemoryService.create_memory(
                session,
                owner_user_id=user.id,
                title=memory_in.title,
                content=memory_in.content,
                scope=memory_in.scope,
                company_id=memory_in.company_id,
                employee_id=memory_in.employee_id,
                task_id=memory_in.task_id,
                pinned=memory_in.pinned,
                expires_at=memory_in.expires_at,
                source=memory_in.source,
            )
            await session.commit()
            await session.refresh(memory)

    logger.info("memory_created", memory_id=memory.id, user_id=user.id, scope=memory_in.scope)
    return MemoryPublic.model_validate(memory)


@router.get("", response_model=List[MemoryPublic])
async def list_memories(
    scope: Optional[str] = Query(None, description="Filter by scope"),
    company_id: Optional[str] = Query(None, description="Filter by company ID"),
    employee_id: Optional[str] = Query(None, description="Filter by employee ID"),
    task_id: Optional[str] = Query(None, description="Filter by task ID"),
    include_archived: bool = Query(False, description="Include archived memories"),
    pinned_only: bool = Query(False, description="Show only pinned memories"),
    user: User = Depends(get_current_user),
):
    """List memories accessible to the user with optional filters.

    For company/employee/task scoped memories, requires viewer+ membership in the company.
    User scope memories are private to the owning user.
    """
    async with db.async_session_factory() as session:
        # If company_id provided, check viewer+ access
        if company_id:
            await require_company_role(session, company_id, user, CompanyRole.VIEWER)

        memories = await MemoryService.list_memories(
            session,
            user_id=user.id,
            scope=scope,
            company_id=company_id,
            employee_id=employee_id,
            task_id=task_id,
            include_archived=include_archived,
            pinned_only=pinned_only,
        )

    logger.info("memories_listed", user_id=user.id, count=len(memories))
    return [MemoryPublic.model_validate(m) for m in memories]


@router.get("/search", response_model=MemorySearchResponse)
async def search_memories(
    q: str = Query(..., description="Search query", min_length=1),
    scope: Optional[str] = Query(None, description="Filter by scope"),
    company_id: Optional[str] = Query(None, description="Filter by company ID"),
    employee_id: Optional[str] = Query(None, description="Filter by employee ID"),
    limit: int = Query(20, ge=1, le=100, description="Max results"),
    user: User = Depends(get_current_user),
):
    """Search memories using FTS5/keyword search."""
    async with db.async_session_factory() as session:
        if company_id:
            await require_company_role(session, company_id, user, CompanyRole.VIEWER)

        memories = await MemoryService.search_memories(
            session,
            user_id=user.id,
            query=q,
            scope=scope,
            company_id=company_id,
            employee_id=employee_id,
            limit=limit,
        )

    logger.info("memory_search", user_id=user.id, query=q, results=len(memories))
    return MemorySearchResponse(
        results=[MemoryPublic.model_validate(m) for m in memories],
        total=len(memories),
    )


@router.get("/{memory_id}", response_model=MemoryPublic)
async def get_memory(
    memory_id: str,
    user: User = Depends(get_current_user),
):
    """Get a single memory by ID."""
    async with db.async_session_factory() as session:
        memory = await MemoryService.get_memory(session, memory_id, user.id)
        if not memory:
            raise HTTPException(status_code=404, detail="Memory not found")

    return MemoryPublic.model_validate(memory)


@router.patch("/{memory_id}", response_model=MemoryPublic)
async def update_memory(
    memory_id: str,
    memory_in: MemoryUpdate,
    user: User = Depends(get_current_user),
):
    """Update a memory."""
    async with db.async_session_factory() as session:
        memory = await MemoryService.get_memory(session, memory_id, user.id)
        if not memory:
            raise HTTPException(status_code=404, detail="Memory not found")

        # Check write access based on scope
        if memory.scope == MemoryScope.COMPANY.value and memory.company_id:
            await require_company_role(session, memory.company_id, user, CompanyRole.MEMBER)
        elif memory.scope == MemoryScope.EMPLOYEE.value and memory.employee_id:
            stmt = select(Employee).where(Employee.id == memory.employee_id)
            employee = (await session.execute(stmt)).scalar_one_or_none()
            if employee:
                await require_company_role(session, employee.company_id, user, CompanyRole.MEMBER)
        elif memory.scope == MemoryScope.TASK.value and memory.task_id:
            stmt = select(Task).where(Task.id == memory.task_id)
            task = (await session.execute(stmt)).scalar_one_or_none()
            if task:
                await require_company_role(session, task.company_id, user, CompanyRole.MEMBER)
        elif memory.scope == MemoryScope.USER.value:
            # Only owner can update user scope
            if memory.owner_user_id != user.id:
                raise HTTPException(403, "Not authorized to update this memory")
        else:
            # Owner can always update
            if memory.owner_user_id != user.id:
                raise HTTPException(403, "Not authorized to update this memory")

        memory = await MemoryService.update_memory(
            session,
            memory_id=memory_id,
            user_id=user.id,
            title=memory_in.title,
            content=memory_in.content,
            pinned=memory_in.pinned,
            archived=memory_in.archived,
            expires_at=memory_in.expires_at,
        )
        await session.commit()
        await session.refresh(memory)

    logger.info("memory_updated", memory_id=memory_id, user_id=user.id)
    return MemoryPublic.model_validate(memory)


@router.delete("/{memory_id}")
async def delete_memory(
    memory_id: str,
    user: User = Depends(get_current_user),
):
    """Delete a memory."""
    async with db.async_session_factory() as session:
        memory = await MemoryService.get_memory(session, memory_id, user.id)
        if not memory:
            raise HTTPException(status_code=404, detail="Memory not found")

        # Check write access based on scope
        if memory.scope == MemoryScope.COMPANY.value and memory.company_id:
            await require_company_role(session, memory.company_id, user, CompanyRole.MEMBER)
        elif memory.scope == MemoryScope.EMPLOYEE.value and memory.employee_id:
            stmt = select(Employee).where(Employee.id == memory.employee_id)
            employee = (await session.execute(stmt)).scalar_one_or_none()
            if employee:
                await require_company_role(session, employee.company_id, user, CompanyRole.MEMBER)
        elif memory.scope == MemoryScope.TASK.value and memory.task_id:
            stmt = select(Task).where(Task.id == memory.task_id)
            task = (await session.execute(stmt)).scalar_one_or_none()
            if task:
                await require_company_role(session, task.company_id, user, CompanyRole.MEMBER)
        elif memory.scope == MemoryScope.USER.value:
            # Only owner can delete user scope
            if memory.owner_user_id != user.id:
                raise HTTPException(403, "Not authorized to delete this memory")
        else:
            # Owner can always delete
            if memory.owner_user_id != user.id:
                raise HTTPException(403, "Not authorized to delete this memory")

        await MemoryService.delete_memory(session, memory_id, user.id)
        await session.commit()

    logger.info("memory_deleted", memory_id=memory_id, user_id=user.id)
    return {"message": "Memory deleted"}


@router.post("/{memory_id}/pin", response_model=MemoryPublic)
async def pin_memory(
    memory_id: str,
    pinned: bool = Query(True, description="Pin state"),
    user: User = Depends(get_current_user),
):
    """Pin or unpin a memory."""
    async with db.async_session_factory() as session:
        memory = await MemoryService.get_memory(session, memory_id, user.id)
        if not memory:
            raise HTTPException(status_code=404, detail="Memory not found")

        # Check write access based on scope
        if memory.scope == MemoryScope.COMPANY.value and memory.company_id:
            await require_company_role(session, memory.company_id, user, CompanyRole.MEMBER)
        elif memory.scope == MemoryScope.EMPLOYEE.value and memory.employee_id:
            stmt = select(Employee).where(Employee.id == memory.employee_id)
            employee = (await session.execute(stmt)).scalar_one_or_none()
            if employee:
                await require_company_role(session, employee.company_id, user, CompanyRole.MEMBER)
        elif memory.scope == MemoryScope.TASK.value and memory.task_id:
            stmt = select(Task).where(Task.id == memory.task_id)
            task = (await session.execute(stmt)).scalar_one_or_none()
            if task:
                await require_company_role(session, task.company_id, user, CompanyRole.MEMBER)
        elif memory.scope == MemoryScope.USER.value:
            if memory.owner_user_id != user.id:
                raise HTTPException(403, "Not authorized to pin this memory")
        else:
            if memory.owner_user_id != user.id:
                raise HTTPException(403, "Not authorized to pin this memory")

        memory = await MemoryService.pin_memory(session, memory_id, user.id, pinned)
        await session.commit()
        await session.refresh(memory)

    logger.info("memory_pinned", memory_id=memory_id, user_id=user.id, pinned=pinned)
    return MemoryPublic.model_validate(memory)


@router.post("/retention/run", response_model=RetentionRunResponse)
async def run_retention(
    request: RetentionRunRequest,
    user: User = Depends(get_current_user),
):
    """Run retention purge: archive or delete expired memories. Requires admin+ if company_id specified."""
    if request.policy not in ("archive", "delete"):
        raise HTTPException(status_code=400, detail="Policy must be 'archive' or 'delete'")

    async with db.async_session_factory() as session:
        if request.company_id:
            await require_company_role(session, request.company_id, user, CompanyRole.ADMIN)
        count = await MemoryService.run_retention(
            session,
            user_id=user.id,
            company_id=request.company_id,
            policy=request.policy,
        )
        await session.commit()

    logger.info("retention_run", user_id=user.id, company_id=request.company_id, policy=request.policy, processed=count)
    return RetentionRunResponse(processed=count)