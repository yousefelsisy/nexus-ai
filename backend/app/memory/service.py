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
_KEYWORD = (
    r"(api[._-]?key|apikey|secret|pass\s*word|passwd|passphrase|pwd|token|"
    r"auth[_-]?token|access[_-]?token|bearer|account[_-]?key|"
    r"shared[_-]?access[_-]?key)"
)
SECRET_PATTERNS = [
    re.compile(_KEYWORD + r"[\s=:]+[\"']?[\w\-]{12,}", re.IGNORECASE),
    # "my password is <long value>" prose form (long value avoids
    # matching "password is required ..." documentation text)
    re.compile(_KEYWORD + r"\s+is\s+[\"']?[\w\-]{12,}", re.IGNORECASE),
    # Any PEM private-key header: RSA/EC/DSA/OPENSSH/PGP/ENCRYPTED/...
    re.compile(r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY( BLOCK)?-----", re.IGNORECASE),
    # OpenAI-style keys. 20+ (not 32+) after the prefix: shorter
    # legacy/project keys slipped under both this rule and the
    # generic 32-char long-token rule (2026-12-30 19:54 sweep).
    # The word boundary keeps words ending in "sk-" (e.g. "task-…")
    # from matching.
    re.compile(r"\bsk-[a-zA-Z0-9]{20,}"),
    re.compile(r"\b(?:sk|rk)_(?:live|test)_[a-zA-Z0-9]{16,}"),  # Stripe-style
    re.compile(r"xox[baprs]-[a-zA-Z0-9\-]{10,}"),  # Slack tokens
    re.compile(r"gh[pousr]_[a-zA-Z0-9]{36,}"),  # GitHub tokens
    re.compile(r"github_pat_[a-zA-Z0-9_]{20,}"),  # GitHub fine-grained PAT
    re.compile(r"\bglpat-[a-zA-Z0-9_\-]{16,}"),  # GitLab PAT
    re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b"),  # AWS access key id
    re.compile(r"\bAIza[0-9A-Za-z_\-]{35}\b"),  # Google API key
    re.compile(r"\beyJ[a-zA-Z0-9_\-]{10,}\.[a-zA-Z0-9_\-]{10,}\."),  # JWT
    # Password embedded in a URL: scheme://user:password@host, and
    # the empty-user form scheme://:password@host (Redis style).
    # The lookbehind + bounded scheme/userinfo keep this linear: the
    # unbounded form rescanned the scheme at every offset of a long
    # word-character run, so a 2 MB provider reply froze the whole
    # server for ~60 s in the auto-capture secret scan (2026-12-30
    # 10:54 sweep).
    re.compile(
        r"(?<![A-Za-z0-9+.\-])[a-zA-Z][a-zA-Z0-9+.\-]{0,31}://"
        r"[^\s/:@]{0,128}:[^\s/@]{6,512}@"
    ),
    # Sentry DSN: the key in the userinfo slot allows submitting
    # events against the project's quota.
    re.compile(r"https://[0-9a-f]{32}@[^\s/]*sentry\.io/", re.IGNORECASE),
    # HTTP Basic credentials header
    re.compile(r"authorization\s*:\s*basic\s+[a-zA-Z0-9+/=]{12,}", re.IGNORECASE),
    re.compile(r"\bpypi-[a-zA-Z0-9_\-]{16,}"),  # PyPI API token
    # Square access token (sq0atp- + 22 chars; too short for the
    # generic long-token rule) and OAuth secret.
    re.compile(r"\bsq0(?:atp|csp)-[a-zA-Z0-9_\-]{16,}"),
    # Slack incoming-webhook URL (the path itself is the credential)
    re.compile(r"hooks\.slack\.com/services/T[A-Z0-9]+/B[A-Z0-9]+/[a-zA-Z0-9]{16,}"),
    # Password as a URL query parameter (JDBC/connection strings):
    # "...?user=root&password=<value>" — shorter values count here
    # because the parameter name is unambiguous.
    re.compile(r"[?&;](?:password|passwd|pwd)=[^\s&;]{6,}", re.IGNORECASE),
    # Session cookie in a Set-Cookie header. The bounded lazy span
    # keeps many "set-cookie:" mentions on one long line linear
    # (unbounded it rescanned to end-of-line per mention).
    re.compile(
        r"set-cookie\s*:[^\n]{0,1024}?(?:session|token|auth)[\w\-]*=[\w\-]{12,}",
        re.IGNORECASE,
    ),
    # private_key / private_key_id assignment (e.g. a GCP service
    # account JSON fragment). The bare 40-hex value would otherwise
    # pass as a git-SHA-shaped reference; the label makes it a
    # credential identifier. Prose like "private key is in the
    # vault" has no [:=] assignment and still passes.
    re.compile(
        r"private[\s_-]?key(?:[\s_-]?id)?\s*[\"']?\s*[:=]\s*[\"']?[\w\-]{8,}",
        re.IGNORECASE,
    ),
    # Other GitLab token families beside glpat-: runner auth (glrt-),
    # deploy token (gldt-), SCIM (glsoat-), CI job (glcbt-), agent
    # (glagent-). The runner token found in the 2026-12-30 08:54
    # sweep was short enough to slip under the generic long-token
    # rule.
    re.compile(r"\bgl(?:rt|dt|soat|cbt|agent)-[a-zA-Z0-9_\-]{16,}"),
    # Labeled crypto recovery phrase: the label plus a run of 8+
    # short lowercase words. Prose ("the seed phrase is in the
    # vault") has no [:=] assignment and still passes.
    re.compile(
        r"(?:seed\s*phrase|mnemonic(?:\s*phrase)?|recovery\s*phrase)"
        r"\s*[:=]\s*(?:[a-z]{3,8}\s+){7,}[a-z]{3,8}",
        re.IGNORECASE,
    ),
]

_IBAN = re.compile(r"\b[A-Z]{2}\d{2}(?:[ ]?[A-Z0-9]{4}){2,7}(?:[ ]?[A-Z0-9]{1,3})?\b")
# AWS secret access key shape: exactly 40 base64-ish chars including a
# "/" or "+", mixed case. The lookarounds keep it from
# matching a slice of a longer token or a URL path segment.
_AWS_SECRET = re.compile(r"(?<![A-Za-z0-9/+=])[A-Za-z0-9/+=]{40}(?![A-Za-z0-9/+=])")


def _iban_ok(candidate: str) -> bool:
    compact = candidate.replace(" ", "")
    if not (15 <= len(compact) <= 34):
        return False
    rearranged = compact[4:] + compact[:4]
    numeric = "".join(
        ch if ch.isdigit() else str(ord(ch) - 55) for ch in rearranged
    )
    return int(numeric) % 97 == 1

_GENERIC_LONG = re.compile(r"[a-zA-Z0-9_\-]{32,}")
_UUID = re.compile(
    r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$"
)
# Lowercase hyphenated slug / filename stem, e.g.
# "quarterly-business-review-presentation-final-v2" — words, not a token.
_SLUG = re.compile(r"^[a-z]+(?:-[a-z]+)+(?:-[a-z]?\d{1,3})?$")
_CARD = re.compile(r"\b(?:\d[ -]?){12,18}\d\b")


def _luhn_ok(digits: str) -> bool:
    total = 0
    for i, ch in enumerate(reversed(digits)):
        d = int(ch)
        if i % 2 == 1:
            d = d * 2 - 9 if d * 2 > 9 else d * 2
        total += d
    return total % 10 == 0


def contains_secret(text: str) -> bool:
    """Check if text contains potential secrets."""
    if any(pattern.search(text) for pattern in SECRET_PATTERNS):
        return True
    # Payment-card numbers (Luhn-valid, so order/phone numbers pass).
    for match in _CARD.finditer(text):
        digits = re.sub(r"\D", "", match.group())
        if 13 <= len(digits) <= 19 and _luhn_ok(digits):
            return True
    # IBANs (mod-97 valid, so lookalike references pass).
    if any(_iban_ok(m.group()) for m in _IBAN.finditer(text)):
        return True
    # AWS-secret-shaped standalone tokens.
    for match in _AWS_SECRET.finditer(text):
        candidate = match.group()
        if (
            ("/" in candidate or "+" in candidate)
            and any(ch.isupper() for ch in candidate)
            and any(ch.islower() for ch in candidate)
        ):
            return True
    # Generic long token-like strings, minus UUIDs, word slugs and
    # 40-char hex digests (git commit SHAs are references, not
    # credentials; longer hex such as 64-char private keys still
    # counts).
    for match in _GENERIC_LONG.finditer(text):
        candidate = match.group()
        if _UUID.match(candidate) or _SLUG.match(candidate):
            continue
        if len(candidate) == 40 and all(
            ch in "0123456789abcdefABCDEF" for ch in candidate
        ):
            continue
        # A hex digest explicitly labeled as a checksum (release
        # SHA256SUMS, file md5) is a reference, not a credential;
        # the same 64-hex unlabeled still counts (private keys).
        if len(candidate) in (32, 64) and all(
            ch in "0123456789abcdefABCDEF" for ch in candidate
        ):
            prefix = text[max(0, match.start() - 24) : match.start()].lower()
            if re.search(
                r"(sha-?256|sha-?1|md5|checksum|digest)[\s:=]{0,4}$", prefix
            ):
                continue
        return True
    return False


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
