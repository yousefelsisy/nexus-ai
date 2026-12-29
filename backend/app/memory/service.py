"""Memory Service: CRUD, access control, search, retention, and secret detection."""

import re
from datetime import UTC, datetime
from uuid import uuid4

import structlog
from fastapi import HTTPException
from sqlalchemy import delete as sql_delete
from sqlalchemy import or_, select, text
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.employee import Employee
from app.models.memory import Memory, MemoryScope, MemorySource
from app.models.task import Task

logger = structlog.get_logger()

# Secret patterns to reject on write
SECRET_PATTERNS = [
    re.compile(
        r"(api[_-]?key|apikey|secret|password|token|auth[_-]?token|access[_-]?token|bearer)[\s=:]+[\w\-]{16,}",
        re.IGNORECASE,
    ),
    re.compile(r"[a-zA-Z0-9_\-]{32,}", re.IGNORECASE),  # Generic long strings
    re.compile(r"-----BEGIN (RSA |EC |DSA )?PRIVATE KEY-----", re.IGNORECASE),
    re.compile(r"sk-[a-zA-Z0-9]{32,}"),  # OpenAI-style keys
    re.compile(r"xox[baprs]-[a-zA-Z0-9\-]{10,}"),  # Slack tokens
    re.compile(r"ghp_[a-zA-Z0-9]{36,}"),  # GitHub PAT
]


def contains_secret(text: str) -> bool:
    """Check if text contains potential secrets."""
    return any(pattern.search(text) for pattern in SECRET_PATTERNS)


class MemoryService:
    """Service for memory operations with access control."""

    @staticmethod
    async def create_memory(
        session: AsyncSession,
        owner_user_id: str,
        title: str,
        content: str,
        scope: str,
        company_id: str | None = None,
        employee_id: str | None = None,
        task_id: str | None = None,
        pinned: bool = False,
        expires_at: datetime | None = None,
        source: str = MemorySource.MANUAL.value,
    ) -> Memory:
        """Create a new memory with access validation."""
        # Validate scope
        try:
            memory_scope = MemoryScope(scope)
        except ValueError:
            raise HTTPException(400, f"Invalid scope: {scope}") from None

        # Secret detection
        if contains_secret(title) or contains_secret(content):
            raise HTTPException(400, "Content appears to contain secrets. Memory creation rejected.")

        # Validate scope-specific requirements FIRST (before access validation)
        if memory_scope == MemoryScope.COMPANY and not company_id:
            raise HTTPException(400, "company_id required for company scope")
        if memory_scope == MemoryScope.EMPLOYEE and not employee_id:
            raise HTTPException(400, "employee_id required for employee scope")
        if memory_scope == MemoryScope.TASK and not task_id:
            raise HTTPException(400, "task_id required for task scope")
        if memory_scope == MemoryScope.USER:
            # User scope: no company/employee/task required
            pass

        memory = Memory(
            id=str(uuid4()),
            owner_user_id=owner_user_id,
            company_id=company_id,
            employee_id=employee_id,
            task_id=task_id,
            scope=scope,
            title=title,
            content=content,
            pinned=pinned,
            archived=False,
            expires_at=(
                expires_at.astimezone(UTC).replace(tzinfo=None)
                if expires_at is not None and expires_at.tzinfo is not None
                else expires_at
            ),
            source=source,
        )
        session.add(memory)
        await session.flush()
        await session.refresh(memory)
        return memory

    @staticmethod
    async def get_memory(
        session: AsyncSession,
        memory_id: str,
        user_id: str,
    ) -> Memory | None:
        """Get a memory by ID with access check."""
        stmt = select(Memory).where(Memory.id == memory_id)
        result = await session.execute(stmt)
        memory = result.scalar_one_or_none()

        if not memory:
            return None

        # Access check
        if not await MemoryService._can_read_memory(session, memory, user_id):
            raise HTTPException(403, "Not authorized to read this memory")

        return memory

    @staticmethod
    async def _can_read_memory(session: AsyncSession, memory: Memory, user_id: str) -> bool:
        """Check if user can read a memory.

        - Company scope: any member (viewer+) of the company
        - Employee scope: any member (viewer+) of the employee's company
        - Task scope: any member (viewer+) of the task's company
        - User scope: only the owning user
        """
        # Owner can always read
        if memory.owner_user_id == user_id:
            return True

        if memory.scope == MemoryScope.COMPANY:
            # Company members (viewer+) can read
            if memory.company_id:
                from app.collab.permissions import CompanyRole, get_user_role_in_company

                role = await get_user_role_in_company(session, memory.company_id, user_id)
                return role is not None and role in (
                    CompanyRole.VIEWER,
                    CompanyRole.MEMBER,
                    CompanyRole.ADMIN,
                    CompanyRole.OWNER,
                )

        elif memory.scope == MemoryScope.EMPLOYEE:
            # Employee's company members (viewer+) can read
            if memory.employee_id:
                stmt = select(Employee).options(selectinload(Employee.company)).where(Employee.id == memory.employee_id)
                result = await session.execute(stmt)
                employee = result.scalar_one_or_none()
                if employee and employee.company:
                    from app.collab.permissions import CompanyRole, get_user_role_in_company

                    role = await get_user_role_in_company(session, employee.company.id, user_id)
                    return role is not None and role in (
                        CompanyRole.VIEWER,
                        CompanyRole.MEMBER,
                        CompanyRole.ADMIN,
                        CompanyRole.OWNER,
                    )

        elif memory.scope == MemoryScope.TASK:
            # Task's company members (viewer+) can read
            if memory.task_id:
                stmt = select(Task).options(selectinload(Task.company)).where(Task.id == memory.task_id)
                result = await session.execute(stmt)
                task = result.scalar_one_or_none()
                if task and task.company:
                    from app.collab.permissions import CompanyRole, get_user_role_in_company

                    role = await get_user_role_in_company(session, task.company.id, user_id)
                    return role is not None and role in (
                        CompanyRole.VIEWER,
                        CompanyRole.MEMBER,
                        CompanyRole.ADMIN,
                        CompanyRole.OWNER,
                    )

        elif memory.scope == MemoryScope.USER:
            # User scope: only the owning user
            return memory.owner_user_id == user_id

        return False

    @staticmethod
    async def list_memories(
        session: AsyncSession,
        user_id: str,
        scope: str | None = None,
        company_id: str | None = None,
        employee_id: str | None = None,
        task_id: str | None = None,
        include_archived: bool = False,
        pinned_only: bool = False,
    ) -> list[Memory]:
        """List memories accessible to user with filters."""
        # Build query based on filters
        stmt = select(Memory)

        if company_id:
            stmt = stmt.where(Memory.company_id == company_id)
        elif not employee_id and not task_id:
            # Scoped employee/task memories belong to the company, not
            # to whoever created them: filtering by owner here hid
            # them from injection when another member ran the task.
            # _can_read_memory below still enforces access.
            stmt = stmt.where(Memory.owner_user_id == user_id)

        if employee_id:
            stmt = stmt.where(Memory.employee_id == employee_id)

        if task_id:
            stmt = stmt.where(Memory.task_id == task_id)

        if scope:
            stmt = stmt.where(Memory.scope == scope)

        if not include_archived:
            stmt = stmt.where(Memory.archived == False)
            # Expired memories are dead even before retention runs.
            stmt = stmt.where(
                or_(Memory.expires_at.is_(None), Memory.expires_at >= datetime.now(UTC).replace(tzinfo=None))
            )

        if pinned_only:
            stmt = stmt.where(Memory.pinned == True)

        stmt = stmt.order_by(Memory.pinned.desc(), Memory.updated_at.desc())
        result = await session.execute(stmt)
        memories = result.scalars().all()

        # Filter by access (read check)
        accessible = []
        for mem in memories:
            if await MemoryService._can_read_memory(session, mem, user_id):
                accessible.append(mem)

        return accessible

    @staticmethod
    async def update_memory(
        session: AsyncSession,
        memory_id: str,
        user_id: str,
        title: str | None = None,
        content: str | None = None,
        pinned: bool | None = None,
        archived: bool | None = None,
        expires_at: datetime | None = None,
        clear_expires_at: bool = False,
    ) -> Memory:
        """Update a memory with access check."""
        memory = await MemoryService.get_memory(session, memory_id, user_id)
        if not memory:
            raise HTTPException(404, "Memory not found")

        # Write access check:
        # - Company/Employee/Task scope: member+ of the company
        # - User scope: only the owner
        can_update = False
        if memory.scope == MemoryScope.USER.value:
            can_update = memory.owner_user_id == user_id
        else:
            # For company-scoped memories, need member+ role in the company
            if memory.company_id:
                from app.collab.permissions import CompanyRole, get_user_role_in_company

                role = await get_user_role_in_company(session, memory.company_id, user_id)
                can_update = role in (CompanyRole.MEMBER, CompanyRole.ADMIN, CompanyRole.OWNER)
            elif memory.employee_id:
                stmt = select(Employee).options(selectinload(Employee.company)).where(Employee.id == memory.employee_id)
                result = await session.execute(stmt)
                employee = result.scalar_one_or_none()
                if employee and employee.company:
                    from app.collab.permissions import CompanyRole, get_user_role_in_company

                    role = await get_user_role_in_company(session, employee.company.id, user_id)
                    can_update = role in (CompanyRole.MEMBER, CompanyRole.ADMIN, CompanyRole.OWNER)
            elif memory.task_id:
                stmt = select(Task).options(selectinload(Task.company)).where(Task.id == memory.task_id)
                result = await session.execute(stmt)
                task = result.scalar_one_or_none()
                if task and task.company:
                    from app.collab.permissions import CompanyRole, get_user_role_in_company

                    role = await get_user_role_in_company(session, task.company.id, user_id)
                    can_update = role in (CompanyRole.MEMBER, CompanyRole.ADMIN, CompanyRole.OWNER)

        if not can_update:
            raise HTTPException(403, "Not authorized to update this memory")

        # Secret detection on update
        if title and contains_secret(title):
            raise HTTPException(400, "Title appears to contain secrets")
        if content and contains_secret(content):
            raise HTTPException(400, "Content appears to contain secrets")

        if title is not None:
            memory.title = title
        if content is not None:
            memory.content = content
        if pinned is not None:
            memory.pinned = pinned
        if archived is not None:
            memory.archived = archived
        if clear_expires_at:
            memory.expires_at = None
        elif expires_at is not None:
            memory.expires_at = (
                expires_at.astimezone(UTC).replace(tzinfo=None)
                if expires_at.tzinfo is not None
                else expires_at
            )

        memory.updated_at = datetime.now(UTC).replace(tzinfo=None)
        session.add(memory)
        await session.flush()
        await session.refresh(memory)
        return memory

    @staticmethod
    async def delete_memory(
        session: AsyncSession,
        memory_id: str,
        user_id: str,
    ) -> bool:
        """Delete a memory with access check."""
        memory = await MemoryService.get_memory(session, memory_id, user_id)
        if not memory:
            raise HTTPException(404, "Memory not found")

        # Write access check (same as update)
        can_delete = False
        if memory.scope == MemoryScope.USER.value:
            can_delete = memory.owner_user_id == user_id
        else:
            if memory.company_id:
                from app.collab.permissions import CompanyRole, get_user_role_in_company

                role = await get_user_role_in_company(session, memory.company_id, user_id)
                can_delete = role in (CompanyRole.MEMBER, CompanyRole.ADMIN, CompanyRole.OWNER)
            elif memory.employee_id:
                stmt = select(Employee).options(selectinload(Employee.company)).where(Employee.id == memory.employee_id)
                result = await session.execute(stmt)
                employee = result.scalar_one_or_none()
                if employee and employee.company:
                    from app.collab.permissions import CompanyRole, get_user_role_in_company

                    role = await get_user_role_in_company(session, employee.company.id, user_id)
                    can_delete = role in (CompanyRole.MEMBER, CompanyRole.ADMIN, CompanyRole.OWNER)
            elif memory.task_id:
                stmt = select(Task).options(selectinload(Task.company)).where(Task.id == memory.task_id)
                result = await session.execute(stmt)
                task = result.scalar_one_or_none()
                if task and task.company:
                    from app.collab.permissions import CompanyRole, get_user_role_in_company

                    role = await get_user_role_in_company(session, task.company.id, user_id)
                    can_delete = role in (CompanyRole.MEMBER, CompanyRole.ADMIN, CompanyRole.OWNER)

        if not can_delete:
            raise HTTPException(403, "Not authorized to delete this memory")

        result = await session.execute(sql_delete(Memory).where(Memory.id == memory.id))
        if result.rowcount != 1:
            raise HTTPException(404, "Memory not found")
        await session.flush()
        return True

    @staticmethod
    async def pin_memory(
        session: AsyncSession,
        memory_id: str,
        user_id: str,
        pinned: bool = True,
    ) -> Memory:
        """Pin or unpin a memory."""
        return await MemoryService.update_memory(session, memory_id, user_id, pinned=pinned)

    @staticmethod
    async def search_memories(
        session: AsyncSession,
        user_id: str,
        query: str,
        scope: str | None = None,
        company_id: str | None = None,
        employee_id: str | None = None,
        limit: int = 20,
    ) -> list[Memory]:
        """Search memories using FTS5 (bm25 ranked), then verify access."""
        # Quote each term so user input cannot break FTS5 syntax.
        terms = [t.replace('"', '""') for t in query.split() if t.strip()]
        if terms:
            fts_match = " ".join(f'"{t}"' for t in terms)
            try:
                rows = await session.execute(
                    text(
                        """
                        SELECT memory_id FROM memories_fts
                        WHERE memories_fts MATCH :q
                        ORDER BY bm25(memories_fts)
                        LIMIT :limit
                        """
                    ),
                    {"q": fts_match, "limit": limit * 4},
                )
                ids = [r[0] for r in rows]
            except Exception:
                ids = []
            if ids:
                stmt = select(Memory).where(
                    Memory.id.in_(ids),
                    Memory.archived == False,
                    or_(
                        Memory.expires_at.is_(None),
                        Memory.expires_at >= datetime.now(UTC).replace(tzinfo=None),
                    ),
                )
                if scope:
                    stmt = stmt.where(Memory.scope == scope)
                if company_id:
                    stmt = stmt.where(Memory.company_id == company_id)
                if employee_id:
                    stmt = stmt.where(Memory.employee_id == employee_id)
                result = await session.execute(stmt)
                by_id = {m.id: m for m in result.scalars().all()}
                accessible = []
                for mid in ids:  # preserve bm25 ranking
                    mem = by_id.get(mid)
                    if mem and await MemoryService._can_read_memory(session, mem, user_id):
                        accessible.append(mem)
                    if len(accessible) >= limit:
                        break
                return accessible

        # Fallback: LIKE-based search
        _like = "%" + query.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        stmt = select(Memory).where(
            or_(
                Memory.title.ilike(_like, escape="\\"),
                Memory.content.ilike(_like, escape="\\"),
            )
        )

        if scope:
            stmt = stmt.where(Memory.scope == scope)
        if company_id:
            stmt = stmt.where(Memory.company_id == company_id)
        if employee_id:
            stmt = stmt.where(Memory.employee_id == employee_id)

        stmt = (
            stmt.where(
                Memory.archived == False,
                or_(
                    Memory.expires_at.is_(None),
                    Memory.expires_at >= datetime.now(UTC).replace(tzinfo=None),
                ),
            )
            .order_by(Memory.pinned.desc(), Memory.updated_at.desc())
            .limit(limit * 4)
        )

        result = await session.execute(stmt)
        memories = result.scalars().all()

        # Filter by access
        accessible = []
        for mem in memories:
            if await MemoryService._can_read_memory(session, mem, user_id):
                accessible.append(mem)
            if len(accessible) >= limit:
                break

        return accessible

    @staticmethod
    async def run_retention(
        session: AsyncSession,
        user_id: str,
        company_id: str | None = None,
        policy: str = "archive",  # "archive" or "delete"
    ) -> int:
        """Run retention purge: archive or delete expired memories."""
        stmt = select(Memory).where(
            Memory.expires_at.is_not(None),
            Memory.expires_at < datetime.now(UTC).replace(tzinfo=None),
            Memory.archived == False,
        )

        if company_id:
            # Verify user has admin+ access to the company
            from app.collab.permissions import CompanyRole, get_user_role_in_company

            role = await get_user_role_in_company(session, company_id, user_id)
            if role not in (CompanyRole.ADMIN, CompanyRole.OWNER):
                raise HTTPException(403, "Not authorized for this company")
            stmt = stmt.where(Memory.company_id == company_id)
        else:
            stmt = stmt.where(Memory.owner_user_id == user_id)

        result = await session.execute(stmt)
        expired_memories = result.scalars().all()

        count = 0
        for mem in expired_memories:
            if policy == "delete":
                await session.delete(mem)
            else:
                mem.archived = True
                mem.updated_at = datetime.now(UTC).replace(tzinfo=None)
                session.add(mem)
            count += 1

        await session.flush()
        return count


# Import for fallback search
