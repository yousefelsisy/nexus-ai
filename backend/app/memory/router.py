"""Memory API endpoints with access control."""

from datetime import UTC, datetime

import structlog
from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictInt, field_validator
from sqlalchemy import select

from app import db
from app.auth import get_current_user
from app.collab.permissions import (
    CompanyRole,
    require_company_role,
)
from app.db import User
from app.memory.service import MemoryService
from app.models.employee import Employee
from app.models.memory import MemoryScope, MemorySource
from app.models.task import Task
from app.text_validation import MultilineText, OptionalMultilineText, clean_display_name, clean_optional_display_name

logger = structlog.get_logger()

router = APIRouter(prefix="/memory", tags=["memory"])

def _reject_past_expiry(v: datetime | None) -> datetime | None:
    # A past expiry (typo'd year) used to create a memory that was
    # immediately invisible in every list/search — silent data loss
    # (cycle hunt 2026-12-30 23:33, backend).
    if v is not None:
        aware = v if v.tzinfo is not None else v.replace(tzinfo=UTC)
        if aware <= datetime.now(UTC):
            raise ValueError("expires_at must be in the future")
    return v



class MemoryCreate(BaseModel):
    # extra="forbid": a mistyped field name must 422, not be
    # silently ignored while a default takes its place
    # (cycle hunt 2026-12-30 23:33, backend).
    model_config = ConfigDict(protected_namespaces=(), extra="forbid")

    title: str = Field(min_length=1, max_length=255)
    content: MultilineText = Field(min_length=1, max_length=100_000)
    scope: str = Field(max_length=32)
    company_id: str | None = None
    employee_id: str | None = None
    task_id: str | None = None
    pinned: StrictBool = False
    expires_at: datetime | None = None

    @field_validator("expires_at")
    @classmethod
    def _expires_in_future(cls, v: datetime | None) -> datetime | None:
        return _reject_past_expiry(v)
    source: str = MemorySource.MANUAL.value

    @field_validator("title")
    @classmethod
    def validate_title(cls, v: str) -> str:
        return clean_display_name(v, "Title")

    @field_validator("content")
    @classmethod
    def validate_content(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("Content cannot be empty")
        return v.strip()

    @field_validator("source")
    @classmethod
    def validate_source(cls, v: str) -> str:
        try:
            MemorySource(v)
        except ValueError:
            raise ValueError(f"Invalid source: {v}") from None
        return v

    @field_validator("scope")
    @classmethod
    def validate_scope(cls, v: str) -> str:
        try:
            MemoryScope(v)
        except ValueError:
            raise ValueError(f"Invalid scope: {v}. Must be one of: {[s.value for s in MemoryScope]}") from None
        return v


class MemoryUpdate(BaseModel):
    # extra="forbid": a mistyped field name must 422, not be
    # silently ignored while a default takes its place
    # (cycle hunt 2026-12-30 23:33, backend).
    model_config = ConfigDict(protected_namespaces=(), extra="forbid")

    title: str | None = Field(default=None, max_length=255)
    content: OptionalMultilineText = Field(default=None, max_length=100_000)
    pinned: StrictBool | None = None
    archived: StrictBool | None = None
    expires_at: datetime | None = None

    @field_validator("expires_at")
    @classmethod
    def _expires_in_future(cls, v: datetime | None) -> datetime | None:
        return _reject_past_expiry(v)

    @field_validator("title")
    @classmethod
    def _title(cls, v: str | None) -> str | None:
        return clean_optional_display_name(v, "Title")

    @field_validator("content")
    @classmethod
    def _not_blank(cls, v: str | None) -> str | None:
        if v is not None and not v.strip():
            raise ValueError("Cannot be empty")
        return v.strip() if v is not None else v


class MemoryPublic(BaseModel):
    model_config = ConfigDict(protected_namespaces=(), from_attributes=True)

    id: str
    owner_user_id: str
    company_id: str | None = None
    employee_id: str | None = None
    task_id: str | None = None
    scope: str
    title: str
    content: str
    pinned: bool
    archived: bool
    expires_at: datetime | None = None
    source: str
    created_at: datetime
    updated_at: datetime


class MemorySearchRequest(BaseModel):
    # extra="forbid": a mistyped field name must 422, not be
    # silently ignored while a default takes its place
    # (cycle hunt 2026-12-30 23:33, backend).
    model_config = ConfigDict(protected_namespaces=(), extra="forbid")

    q: str = Field(min_length=1, max_length=500)
    scope: str | None = None
    company_id: str | None = None
    employee_id: str | None = None
    limit: StrictInt = Field(default=20, ge=1, le=100)


class MemorySearchResponse(BaseModel):
    model_config = ConfigDict(protected_namespaces=())

    results: list[MemoryPublic]
    total: int


class RetentionRunRequest(BaseModel):
    # extra="forbid": a mistyped field name must 422, not be
    # silently ignored while a default takes its place
    # (cycle hunt 2026-12-30 23:33, backend).
    model_config = ConfigDict(protected_namespaces=(), extra="forbid")

    company_id: str | None = None
    policy: str = "archive"  # "archive" or "delete"


class RetentionRunResponse(BaseModel):
    model_config = ConfigDict(protected_namespaces=())

    processed: int


@router.post("", response_model=MemoryPublic, status_code=status.HTTP_201_CREATED)
async def create_memory(
    memory_in: MemoryCreate,
    user: User = Depends(get_current_user),
):
    """Create a new memory with access validation.

    References are normalized to the scope: user-scope memories carry no
    company/employee/task links, and employee/task-scope memories inherit
    (and must match) their owner's company. Previously a caller could
    plant cross-company links (e.g. employee scope in company A with
    company_id of B), which later read/update checks keyed off.
    """
    async with db.async_session_factory() as session:
        company_id = employee_id = task_id = None
        if memory_in.scope == MemoryScope.USER.value:
            pass  # private to the owner; drop any supplied links
        elif memory_in.scope == MemoryScope.COMPANY.value:
            if not memory_in.company_id:
                raise HTTPException(400, "company_id required for company scope")
            await require_company_role(session, memory_in.company_id, user, CompanyRole.MEMBER)
            company_id = memory_in.company_id
            employee_id, task_id = memory_in.employee_id, memory_in.task_id
        elif memory_in.scope == MemoryScope.EMPLOYEE.value:
            if not memory_in.employee_id:
                raise HTTPException(400, "employee_id required for employee scope")
            employee = await session.get(Employee, memory_in.employee_id)
            if not employee:
                raise HTTPException(404, "Employee not found")
            try:
                await require_company_role(session, employee.company_id, user, CompanyRole.MEMBER)
            except Exception:
                raise HTTPException(404, "Employee not found") from None
            if memory_in.company_id and memory_in.company_id != employee.company_id:
                # Caller named a different company than the employee's:
                # reject like other cross-company refs instead of silently
                # filing the memory under the employee's company.
                raise HTTPException(404, "Employee not found in this company")
            company_id, employee_id, task_id = employee.company_id, employee.id, memory_in.task_id
        elif memory_in.scope == MemoryScope.TASK.value:
            if not memory_in.task_id:
                raise HTTPException(400, "task_id required for task scope")
            task = await session.get(Task, memory_in.task_id)
            if not task:
                raise HTTPException(404, "Task not found")
            try:
                await require_company_role(session, task.company_id, user, CompanyRole.MEMBER)
            except Exception:
                raise HTTPException(404, "Task not found") from None
            if memory_in.company_id and memory_in.company_id != task.company_id:
                raise HTTPException(404, "Task not found in this company")
            company_id, employee_id, task_id = task.company_id, memory_in.employee_id, task.id
        # Any secondary link must belong to the same company.
        if employee_id and memory_in.scope != MemoryScope.EMPLOYEE.value:
            emp = await session.get(Employee, employee_id)
            if not emp or emp.company_id != company_id:
                raise HTTPException(404, "Employee not found in this company")
        if task_id and memory_in.scope != MemoryScope.TASK.value:
            t = await session.get(Task, task_id)
            if not t or t.company_id != company_id:
                raise HTTPException(404, "Task not found in this company")
        memory = await MemoryService.create_memory(
            session,
            owner_user_id=user.id,
            title=memory_in.title,
            content=memory_in.content,
            scope=memory_in.scope,
            company_id=company_id,
            employee_id=employee_id,
            task_id=task_id,
            pinned=memory_in.pinned,
            expires_at=memory_in.expires_at,
            source=memory_in.source,
        )
        await session.commit()
        await session.refresh(memory)
    logger.info("memory_created", memory_id=memory.id, user_id=user.id, scope=memory_in.scope)
    return MemoryPublic.model_validate(memory)


@router.get("", response_model=list[MemoryPublic])
async def list_memories(
    scope: str | None = Query(None, description="Filter by scope"),
    company_id: str | None = Query(None, description="Filter by company ID"),
    employee_id: str | None = Query(None, description="Filter by employee ID"),
    task_id: str | None = Query(None, description="Filter by task ID"),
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
    q: str = Query(..., description="Search query", min_length=1, max_length=500),
    scope: str | None = Query(None, description="Filter by scope"),
    company_id: str | None = Query(None, description="Filter by company ID"),
    employee_id: str | None = Query(None, description="Filter by employee ID"),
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
            clear_expires_at="expires_at" in memory_in.model_fields_set
            and memory_in.expires_at is None,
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
