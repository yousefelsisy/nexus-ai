"""Chat API endpoints with memory injection and provider reply.

Implements:
- GET /chat/threads?company_id= - list threads for employees in company
- GET /chat/threads/{employee_id}/messages - get messages for a thread
- POST directive - post a message to a thread, employee replies via provider
- Memory injection respects employee.memory_scopes
- Arabic text direction support for RTL messages
"""

import json
from datetime import datetime

import structlog
from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import select

from app import db
from app.auth import get_current_user
from app.collab.permissions import (
    CompanyRole,
    require_company_role,
)
from app.db import User
from app.errors import (
    ConflictError,
    NotFoundError,
    ValidationError,
)
from app.models.chat import ChatMessage, ChatThread
from app.models.company import Company
from app.models.employee import Employee

logger = structlog.get_logger()

router = APIRouter(prefix="/chat", tags=["chat"])


# --- Pydantic Models ---


class ChatMessageCreate(BaseModel):
    # extra="forbid": a mistyped field name must 422, not be
    # silently ignored while a default takes its place
    # (cycle hunt 2026-12-30 23:33, backend).
    model_config = ConfigDict(protected_namespaces=(), extra="forbid")

    content: str
    # Only "user": the stored message is always the caller's, and
    # accepting role="system"/"employee" silently stored it as a
    # user message anyway — a silent-success lie (mega sweep
    # 2026-12-31, cycle B). Employee/system rows are created by
    # the server, never by the client.
    role: str = "user"

    @field_validator("content", mode="before")
    @classmethod
    def _content_len(cls, v):
        if isinstance(v, str) and len(v) > 20000:
            raise ValueError("Message too long (max 20000 characters)")
        return v

    @field_validator("content")
    @classmethod
    def validate_content(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("Message content cannot be empty")
        # NUL/ESC/bidi-override content was stored verbatim while
        # every name/title field rejects it (sweep 2026-12-31
        # 03:54 backend). Multiline text keeps \n and \t.
        from app.text_validation import clean_multiline_text

        return clean_multiline_text(v, "Message").strip()

    @field_validator("role")
    @classmethod
    def validate_role(cls, v: str) -> str:
        if v != "user":
            raise ValueError("Invalid role. Chat messages from clients must have role 'user'")
        return v


class ChatMessagePublic(BaseModel):
    model_config = ConfigDict(protected_namespaces=(), from_attributes=True)

    id: str
    thread_id: str
    role: str
    content: str
    is_visible: bool
    created_at: datetime


class ChatThreadPublic(BaseModel):
    model_config = ConfigDict(protected_namespaces=(), from_attributes=True)

    id: str
    company_id: str
    employee_id: str
    user_id: str | None = None
    title: str | None = None
    is_active: bool
    last_message_at: datetime | None = None
    messages: list[ChatMessagePublic] = []
    created_at: datetime
    updated_at: datetime


# --- Helper Functions ---


def is_arabic_text(text: str) -> bool:
    """Check if text contains Arabic characters (RTL detection)."""
    arabic_range = range(0x0600, 0x06FF)
    return any(ord(char) in arabic_range for char in text)


def inject_context_metadata(employee: Employee, company: Company) -> str:
    """Generate context string for memory injection."""
    import json

    scopes = json.loads(employee.memory_scopes) if employee.memory_scopes else ["company", "employee", "task"]
    context_parts = []

    if "company" in scopes:
        context_parts.append(f"Company: {company.name}")

    if "department" in scopes and employee.department_id:
        context_parts.append(f"Department: {employee.department_id}")

    if "role" in scopes:
        context_parts.append(f"Role: {employee.role}")

    if "rank" in scopes:
        context_parts.append(f"Rank: {employee.rank}")

    return "\n".join(context_parts)


def detect_language(text: str) -> str:
    """Detect if content is primarily Arabic, English, or mixed."""
    arabic_chars = sum(1 for c in text if 0x0600 <= ord(c) <= 0x06FF)
    latin_chars = sum(1 for c in text if ord(c) < 128 and c.isalpha())

    if arabic_chars > latin_chars:
        return "ar"
    elif latin_chars > arabic_chars:
        return "en"
    return "mixed"


# --- Endpoints ---


@router.get("/threads", response_model=list[ChatThreadPublic])
async def list_chat_threads(
    company_id: str = Query(..., description="Company ID"),
    employee_id: str | None = Query(None, description="Filter by employee ID"),
    user: User = Depends(get_current_user),
):
    """List chat threads for employees in a company."""
    async with db.async_session_factory() as session:
        await require_company_role(session, company_id, user, CompanyRole.VIEWER)

        stmt = select(ChatThread).where(ChatThread.company_id == company_id)

        if employee_id:
            stmt = stmt.where(ChatThread.employee_id == employee_id)

        stmt = stmt.order_by(ChatThread.updated_at.desc())

        result = await session.execute(stmt)
        threads = result.scalars().all()
        out = []

        # Load messages for each thread
        for thread in threads:
            msg_stmt = (
                select(ChatMessage)
                .where(ChatMessage.thread_id == thread.id, ChatMessage.is_visible == True)
                .order_by(ChatMessage.created_at.asc())
            )
            messages = (await session.execute(msg_stmt)).scalars().all()
            data = {c.name: getattr(thread, c.name) for c in thread.__table__.columns}
            data["messages"] = [ChatMessagePublic.model_validate(m) for m in messages]
            out.append(ChatThreadPublic(**data))

    return out


@router.get("/threads/{employee_id}", response_model=ChatThreadPublic)
async def get_employee_chat_thread(
    employee_id: str,
    company_id: str = Query(..., description="Company ID"),
    user: User = Depends(get_current_user),
):
    """Get or create chat thread for a specific employee."""
    async with db.async_session_factory() as session:
        await require_company_role(session, company_id, user, CompanyRole.VIEWER)

        # Find the employee
        emp_stmt = select(Employee).where(Employee.id == employee_id, Employee.company_id == company_id)
        employee = (await session.execute(emp_stmt)).scalar_one_or_none()

        if not employee:
            # allow passing thread id directly
            th = (
                await session.execute(
                    select(ChatThread).where(ChatThread.id == employee_id, ChatThread.company_id == company_id)
                )
            ).scalar_one_or_none()
            if not th:
                raise NotFoundError("Employee not found")
            employee_id = th.employee_id
            employee = (await session.execute(select(Employee).where(Employee.id == employee_id))).scalar_one_or_none()

        # Find existing thread
        thread_stmt = (
            select(ChatThread)
            .where(
                ChatThread.employee_id == employee_id,
                ChatThread.company_id == company_id,
                ChatThread.is_active == True,
            )
            .order_by(ChatThread.created_at.asc())
        )
        # .first(): concurrent first-opens can create duplicates; that
        # must not turn every later open into a 500.
        thread = (await session.execute(thread_stmt)).scalars().first()

        if not thread:
            # A GET must not write into a frozen company: creating
            # the thread here bypassed the archived freeze (and a
            # viewer could do it) (mega sweep 2026-12-31, cycle D).
            from app.archived_guard import ARCHIVED_FROZEN_MESSAGE, company_is_archived

            if await company_is_archived(session, company_id):
                raise ConflictError(ARCHIVED_FROZEN_MESSAGE)
            # Create new thread
            thread = ChatThread(
                company_id=company_id,
                employee_id=employee_id,
                is_active=True,
            )
            session.add(thread)
            await session.commit()
            await session.refresh(thread)

        # Load messages within the same session
        msg_stmt = (
            select(ChatMessage)
            .where(ChatMessage.thread_id == thread.id, ChatMessage.is_visible == True)
            .order_by(ChatMessage.created_at.asc())
        )
        messages = (await session.execute(msg_stmt)).scalars().all()
        data = {c.name: getattr(thread, c.name) for c in thread.__table__.columns}
        data["messages"] = [ChatMessagePublic.model_validate(m) for m in messages]
        return ChatThreadPublic(**data)


@router.get("/threads/{thread_id}/messages", response_model=list[ChatMessagePublic])
async def get_thread_messages(
    thread_id: str,
    company_id: str = Query(..., description="Company ID"),
    user: User = Depends(get_current_user),
):
    """Get all messages in a thread."""
    async with db.async_session_factory() as session:
        await require_company_role(session, company_id, user, CompanyRole.VIEWER)

        thread_stmt = select(ChatThread).where(ChatThread.id == thread_id, ChatThread.company_id == company_id)
        thread = (await session.execute(thread_stmt)).scalar_one_or_none()

        if not thread:
            raise NotFoundError("Thread not found")

        msg_stmt = (
            select(ChatMessage)
            .where(ChatMessage.thread_id == thread_id, ChatMessage.is_visible == True)
            .order_by(ChatMessage.created_at.asc())
        )
        messages = (await session.execute(msg_stmt)).scalars().all()

    return [ChatMessagePublic.model_validate(m) for m in messages]


@router.post("/threads/{thread_id}/messages", response_model=ChatMessagePublic)
async def post_message(
    thread_id: str,
    msg_in: ChatMessageCreate,
    company_id: str = Query(..., description="Company ID"),
    user: User = Depends(get_current_user),
):
    """Post a message to a thread and get employee reply."""
    async with db.async_session_factory() as session:
        await require_company_role(session, company_id, user, CompanyRole.MEMBER)

        # Find thread and employee
        thread_stmt = select(ChatThread).where(ChatThread.id == thread_id, ChatThread.company_id == company_id)
        thread = (await session.execute(thread_stmt)).scalar_one_or_none()

        if not thread:
            raise NotFoundError("Thread not found")

        emp_stmt = select(Employee).where(Employee.id == thread.employee_id)
        employee = (await session.execute(emp_stmt)).scalar_one_or_none()

        if not employee:
            raise NotFoundError("Employee not found")

        # An inactive/archived employee cannot run tasks (the task
        # gate fails them) — chat must not keep spending provider
        # quota on replies from them either. Reject before storing
        # the user message so the thread stays truthful.
        if employee.status in ("inactive", "archived"):
            raise ConflictError(
                f"Employee is {employee.status}; reactivate them before chatting"
            )

        # Get company
        comp_stmt = select(Company).where(Company.id == company_id)
        company = (await session.execute(comp_stmt)).scalar_one_or_none()

        # Monthly budget gate: tasks pause at the cap, chat must
        # not keep spending past it (mega sweep 2026-12-31,
        # cycle C). Only when a provider would actually be called.
        if employee.provider_connection_id and employee.provider_model_id:
            from app.budgets.service import BudgetService

            if await BudgetService.company_budget_reached(session, company_id):
                raise ConflictError(
                    "Company monthly budget reached; raise the budget "
                    "in Budgets to keep chatting with this employee"
                )

        # Create user message
        user_msg = ChatMessage(
            thread_id=thread_id,
            role="user",
            content=msg_in.content,
            is_visible=True,
        )
        session.add(user_msg)
        await session.flush()
        emp_provider_id = employee.provider_connection_id
        emp_model_id = employee.provider_model_id
        emp_id = employee.id
        await session.commit()

    # Get provider connection for employee reply
    provider_secret_value = None
    provider_base_url = None
    provider_owner_id = None
    model_id = emp_model_id

    if emp_provider_id and emp_model_id:
        from app.adapters.openai import OpenAIAdapter, OpenAIConfig
        from app.models.provider_connection import ProviderConnection
        from app.secret_store import retrieve_secret

        async with db.async_session_factory() as session:
            prov_stmt = select(ProviderConnection).where(ProviderConnection.id == emp_provider_id)
            provider = (await session.execute(prov_stmt)).scalar_one_or_none()
            if provider and provider.status not in ("inactive", "disabled", "error"):
                provider_base_url = provider.base_url
                provider_owner_id = provider.owner_user_id
                provider_secret_value = retrieve_secret(provider.secret_ref) if provider.secret_ref else None

    # Prepare the prompt with memory injection
    # Re-fetch in new session for memory injection
    async with db.async_session_factory() as session:
        emp_stmt = select(Employee).where(Employee.id == emp_id)
        employee = (await session.execute(emp_stmt)).scalar_one_or_none()

        comp_stmt = select(Company).where(Company.id == company_id)
        company = (await session.execute(comp_stmt)).scalar_one_or_none()

        from app.memory.injection import inject_memory_into_task

        # Inject memory for chat context
        updated_prompt, injected_ids = await inject_memory_into_task(
            session, None, employee, company, user.id, msg_in.content
        )

        # Get system prompt
        system_prompt = employee.system_prompt or "You are a helpful AI assistant."
        try:
            from app.skills.service import build_skill_context as _bsc

            _ctx = await _bsc(session, employee.id, msg_in.content, context="chat")
            if _ctx:
                system_prompt += "\n\n" + _ctx
        except Exception:
            pass

        # Build context-aware system prompt
        if injected_ids or employee.memory_scopes:
            context_meta = inject_context_metadata(employee, company)
            system_prompt += f"\n\nContext:\n{context_meta}"

        # Check if provider is available
        # Secret is optional: keyless local providers (e.g. Ollama) are
        # valid, matching the task runner and the adapter (secret=None).
        if (
            employee.provider_connection_id
            and employee.provider_model_id
            and provider_base_url
        ):
            if True:
                adapter = OpenAIAdapter(
                    OpenAIConfig(
                        base_url=provider_base_url,
                        secret_ref=None,
                    )
                )

                messages = [{"role": "system", "content": system_prompt}, {"role": "user", "content": updated_prompt}]

                try:
                    # Call-time SSRF re-check (legacy row / DNS changed).
                    from app.netenv import provider_call_blocked_reason

                    _blocked = await provider_call_blocked_reason(provider_owner_id, provider_base_url)
                    if _blocked:
                        raise ValueError(_blocked)
                    from app.archived_guard import (
                        ARCHIVED_FROZEN_MESSAGE,
                        company_is_archived,
                    )

                    if await company_is_archived(session, company_id):
                        raise ConflictError(ARCHIVED_FROZEN_MESSAGE)
                    completion = await adapter.chat_completion_messages(
                        messages=messages,
                        tools=[],
                        secret_value=provider_secret_value,
                        model=model_id,
                    )

                    # Get response (provider payload is untrusted:
                    # content may be parts/null/number; extract_text_*
                    # normalizes str/parts, "" for anything else, and
                    # caps length).
                    reply_content = getattr(completion, "content", "") or ""
                    if not isinstance(reply_content, str):
                        reply_content = ""
                    if not reply_content and getattr(completion, "choices", None):
                        reply_content = adapter.extract_text_from_completion(completion)
                    if not reply_content.strip():
                        # Empty/malformed completion: surface the same
                        # failure apology as a connection error instead
                        # of storing a blank employee message.
                        raise ValueError("Provider returned empty content")

                    from app.archived_guard import (
                        ARCHIVED_FROZEN_MESSAGE,
                        company_is_archived,
                    )

                    if await company_is_archived(session, company_id):
                        raise ConflictError(ARCHIVED_FROZEN_MESSAGE)
                    # Count chat spend toward the monthly budget
                    # (it was invisible to the cap before, cycle C).
                    from app.budgets.service import BudgetService

                    await BudgetService.record_provider_cost(
                        session, company_id, emp_id,
                        getattr(completion, "usage", None), model_id,
                    )
                    # Create employee message
                    emp_msg = ChatMessage(
                        thread_id=thread_id,
                        role="employee",
                        content=reply_content,
                        is_visible=True,
                    )
                    session.add(emp_msg)
                    await session.commit()
                    await session.refresh(emp_msg)

                    logger.info("chat_message_posted", thread_id=thread_id, employee_id=emp_id, user_id=user.id)
                    return ChatMessagePublic.model_validate(emp_msg)

                except ConflictError:
                    raise
                except Exception:
                    system_msg = "Sorry, the provider connection failed. Please try again later."
                    emp_msg = ChatMessage(
                        thread_id=thread_id,
                        role="system",
                        content=system_msg,
                        is_visible=True,
                    )
                    session.add(emp_msg)
                    await session.commit()
                    await session.refresh(emp_msg)

                    return ChatMessagePublic.model_validate(emp_msg)
        else:
            apology = "Sorry, no provider is connected to this employee. Please connect a provider for responses."
            emp_msg = ChatMessage(
                thread_id=thread_id,
                role="system",
                content=apology,
                is_visible=True,
            )
            session.add(emp_msg)
            await session.commit()
            await session.refresh(emp_msg)

            return ChatMessagePublic.model_validate(emp_msg)


class DirectiveCreate(BaseModel):
    # extra="forbid": a mistyped field name must 422, not be
    # silently ignored while a default takes its place
    # (cycle hunt 2026-12-30 23:33, backend).
    model_config = ConfigDict(protected_namespaces=(), extra="forbid")

    kind: str = Field(max_length=32)  # hiring | department
    title: str = Field(min_length=1, max_length=255)
    department_id: str | None = None

    @field_validator("title")
    @classmethod
    def _title_not_blank(cls, v: str) -> str:
        from app.text_validation import clean_display_name

        return clean_display_name(v, "Title")

    @field_validator("department_id", mode="before")
    @classmethod
    def _blank_dept(cls, v):
        return None if isinstance(v, str) and not v.strip() else v


@router.post("/threads/{employee_id}/directive")
async def post_directive(
    employee_id: str, body: DirectiveCreate, company_id: str = Query(...), user: User = Depends(get_current_user)
):
    """CEO/manager directive from chat -> hiring request or department proposal."""
    from app.models.hiring_request import HiringRequest

    async with db.async_session_factory() as session:
        await require_company_role(session, company_id, user, CompanyRole.MEMBER)
        emp = (
            await session.execute(select(Employee).where(Employee.id == employee_id, Employee.company_id == company_id))
        ).scalar_one_or_none()
        if not emp:
            raise NotFoundError("Employee not found")
        if body.kind == "hiring":
            if body.department_id:
                from app.models.department import Department

                _dept = await session.get(Department, body.department_id)
                if not _dept or _dept.company_id != company_id:
                    raise NotFoundError("Department not found")
            hr = HiringRequest(
                company_id=company_id,
                requested_by_employee_id=employee_id,
                title=body.title,
                role_needed=body.title,
                department_id=body.department_id,
                justification="Requested from manager chat",
                status="open",
                created_by_user_id=user.id,
            )
            session.add(hr)
            await session.commit()
            await session.refresh(hr)
            return {"kind": "hiring", "id": hr.id, "status": hr.status}
        elif body.kind == "department":
            from app.models.proposal import Proposal

            prop = Proposal(
                company_id=company_id,
                from_employee_id=employee_id,
                current_reviewer_employee_id=None,
                action="create_department",
                payload=json.dumps({"dept_data": {"name": body.title}}),
                status="pending",
                history="[]",
            )
            session.add(prop)
            await session.commit()
            await session.refresh(prop)
            return {"kind": "department", "id": prop.id, "status": prop.status}
        raise ValidationError("kind must be hiring or department")
