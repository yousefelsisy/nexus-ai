"""features7 batch: meetings, workday, marketplace, visual memory,
retail COD template, notifications, simulations.

All company-scoped endpoints enforce membership via require_company_role
(non-members get 404, IDOR-safe, same as the rest of the API). Nothing here
hires, spends or sends externally on its own: meeting action items become
tasks only on approve-actions, marketplace employees only on the explicit
template call, notifications are in-app only (push subscriptions are stored,
never sent to), simulations never execute.
"""

import asyncio
import base64
import binascii
import hashlib
import json
import os
import re
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
import structlog
from fastapi import APIRouter, Depends, Query, Request, status
from fastapi.responses import Response
from pydantic import BaseModel, ConfigDict, Field, StrictBool, field_validator
from sqlalchemy import delete as sql_delete
from sqlalchemy import func, select
from sqlalchemy import update as sql_update
from sqlalchemy.exc import IntegrityError

from app import db
from app.auth import get_current_user
from app.collab.permissions import CompanyRole, require_company_role
from app.db import User
from app.errors import ConflictError, NotFoundError, PermissionDeniedError, ValidationError
from app.features7.models import (
    Meeting,
    Notification,
    PushSubscription,
    Simulation,
    VisualMemory,
    WorkSchedule,
)
from app.memory.service import contains_secret
from app.models.approval_request import ApprovalRequest, ApprovalStatus
from app.models.company import Company
from app.models.department import Department
from app.models.employee import Employee
from app.models.membership import CompanyMembership
from app.models.skill import Skill
from app.models.task import Task, TaskStatus
from app.netenv import proxy_kwargs
from app.skills.service import (
    MAX_SKILL_DESCRIPTION,
    MAX_SKILL_INSTRUCTIONS,
    github_raw_candidates,
    parse_skill_md,
    slugify,
)
from app.skills.store import search_skills_store
from app.skills.vetting import vet_skill
from app.text_validation import (
    MultilineText,
    clean_display_name,
    clean_multiline_text,
    clean_optional_display_name,
)

logger = structlog.get_logger()

router = APIRouter(tags=["features7"])

MAX_IMAGE_BYTES = 5 * 1024 * 1024


def _loads(raw: str | None, default: Any) -> Any:
    try:
        value = json.loads(raw) if raw else default
    except (json.JSONDecodeError, TypeError):
        return default
    return value if isinstance(value, type(default)) else default


def _now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


async def _employees_in_company(session, company_id: str, employee_ids: list[str]) -> list[Employee]:
    """Resolve ids, preserving order; any foreign/missing id is a 404."""
    employees = []
    for employee_id in employee_ids:
        employee = await session.get(Employee, employee_id)
        if not employee or employee.company_id != company_id:
            raise NotFoundError("Employee not found")
        employees.append(employee)
    return employees


def notification_action(
    company_id: str,
    kind: str,
    related_type: str | None = None,
    related_id: str | None = None,
    data: dict | None = None,
) -> dict | None:
    """Primary in-app action for a notification, as a semantic route.

    The backend deliberately returns {type,label,route,params} rather than
    an SPA href: the frontend owns its URL layout and maps `route` to a
    screen. Returns None when there is nothing meaningful to open.
    """
    data = data or {}
    if related_type == "approval" and related_id:
        return {
            "type": "open_approval",
            "label": "Review approval",
            "route": "approvals",
            "params": {
                "company_id": company_id,
                "approval_id": related_id,
                "task_id": data.get("task_id"),
            },
        }
    if related_type == "task" and related_id:
        return {
            "type": "open_task",
            "label": "Open task",
            "route": "tasks",
            "params": {"company_id": company_id, "task_id": related_id},
        }
    if related_type == "refresh_token" or kind == "new_device":
        return {
            "type": "open_devices",
            "label": "Review devices",
            "route": "lan_devices",
            "params": {"company_id": company_id, "device_id": related_id},
        }
    if kind == "test":
        return {
            "type": "open_notifications",
            "label": "Open notifications",
            "route": "notifications",
            "params": {"company_id": company_id},
        }
    return None


async def create_notification(
    session,
    *,
    company_id: str,
    user_id: str,
    kind: str,
    title: str,
    body: str = "",
    related_type: str | None = None,
    related_id: str | None = None,
    data: dict | None = None,
    action: dict | None = None,
) -> Notification:
    """Add an in-app notification to the caller's session (no commit, no
    external send). Hooks in tasks/router.py call this inside their own
    transaction so the notification lands atomically with the event.

    `data` is the structured payload clients need to render/act without
    parsing `body`; `action` defaults to the semantic route implied by
    related_type/kind (see notification_action).
    """
    payload = dict(data or {})
    if related_type and related_id:
        payload.setdefault(f"{related_type}_id", related_id)
    resolved_action = action if action is not None else notification_action(
        company_id, kind, related_type, related_id, payload
    )
    note = Notification(
        company_id=company_id,
        user_id=user_id,
        kind=kind,
        title=title[:255],
        body=body,
        related_type=related_type,
        related_id=related_id,
        data=json.dumps(payload, default=str),
        action=json.dumps(resolved_action, default=str) if resolved_action else None,
    )
    session.add(note)
    return note


# ---------------------------------------------------------------- meetings


class MeetingCreate(BaseModel):
    # extra="forbid": a mistyped field name must 422, not be
    # silently ignored while a default takes its place
    # (cycle hunt 2026-12-30 23:33, backend).
    model_config = ConfigDict(protected_namespaces=(), extra="forbid")
    title: str = Field(min_length=1, max_length=255)
    agenda: MultilineText = Field(default="", max_length=10_000)
    participant_ids: list[str] = Field(min_length=1, max_length=20)

    @field_validator("title")
    @classmethod
    def _title_not_blank(cls, v: str) -> str:
        return clean_display_name(v, "Title")


class InterveneIn(BaseModel):
    # extra="forbid": a mistyped field name must 422, not be
    # silently ignored while a default takes its place
    # (cycle hunt 2026-12-30 23:33, backend).
    model_config = ConfigDict(protected_namespaces=(), extra="forbid")

    message: str = Field(min_length=1, max_length=4000)

    @field_validator("message")
    @classmethod
    def _message_not_blank(cls, v: str) -> str:
        # A whitespace-only intervention appended an empty user
        # turn and still triggered a responder reply (provider
        # spend for "Got your note: .") (mega sweep 2026-12-31,
        # cycle F).
        if not v.strip():
            raise ValueError("Message cannot be empty")
        # Same control/bidi guard as chat content: the turn is
        # stored verbatim in the transcript (sweep 2026-12-31
        # 03:54 backend).
        return clean_multiline_text(v, "Message").strip()


def _meeting_public(m: Meeting) -> dict:
    return {
        "id": m.id,
        "company_id": m.company_id,
        "created_by": m.created_by,
        "title": m.title,
        "agenda": m.agenda,
        "participant_ids": _loads(m.participant_ids, []),
        "transcript": _loads(m.transcript, []),
        "decisions": _loads(m.decisions, []),
        "action_items": _loads(m.action_items, []),
        "status": m.status,
        "created_at": m.created_at,
        "updated_at": m.updated_at,
    }


async def _get_meeting(session, company_id: str, meeting_id: str) -> Meeting:
    meeting = await session.get(Meeting, meeting_id)
    if not meeting or meeting.company_id != company_id:
        raise NotFoundError("Meeting not found")
    return meeting


def _deterministic_turn(employee: Employee, meeting: Meeting) -> str:
    """Role-based substantive fallback when no working provider exists."""
    role = (employee.role or "").lower()
    agenda = (meeting.agenda or meeting.title).strip()
    if any(k in role for k in ("market", "تسويق", "content", "محتوى")):
        angle = (
            "From a marketing view: the priority is one clear customer message with price, shipping and cash on delivery stated, "
            "and we measure results by messages and confirmed orders, not views alone"
        )
    elif any(k in role for k in ("sales", "مبيعات", "support", "دعم", "customer", "عملاء")):
        angle = (
            "From a sales and support view: collect the customer name, address, phone and size before confirming any order, "
            "reply quickly and politely even to difficult customers, and never promise an unapproved discount"
        )
    elif any(k in role for k in ("financ", "budget", "مال", "حساب")):
        angle = (
            "From a cost view: every step needs a clear spending cap, we review the return before repeating it, "
            "and free alternatives get tried first"
        )
    elif any(k in role for k in ("ceo", "manager", "lead", "مدير", "رئيس")):
        angle = (
            "As the decision owner: we pick one measurable step this week, "
            "every task gets an owner and a review date, and any spending or hiring needs explicit approval"
        )
    else:
        angle = (
            "From an execution view: split the work into small verifiable steps, "
            "document what actually happened instead of assumptions, and raise blockers immediately"
        )
    return f"On {agenda}: {angle}. I suggest starting with the smallest step that proves the result, then scaling based on the numbers."


async def _provider_turn(session, employee: Employee, meeting: Meeting, prior: list[dict]) -> str | None:
    """One short provider call if the employee has a working provider.

    Returns None on any failure so the caller falls back deterministically.
    Only reached from the explicit user-triggered run/intervene endpoints.
    """
    from app.archived_guard import ARCHIVED_FROZEN_MESSAGE, company_is_archived

    if await company_is_archived(session, meeting.company_id):
        raise ConflictError(ARCHIVED_FROZEN_MESSAGE)
    if not employee.provider_connection_id or not employee.provider_model_id:
        return None
    try:
        from app.adapters.openai import OpenAIAdapter, OpenAIConfig
        from app.models.provider_connection import ProviderConnection
        from app.secret_store import retrieve_secret

        provider = await session.get(ProviderConnection, employee.provider_connection_id)
        if not provider or provider.status in ("inactive", "disabled", "error"):
            return None
        # Call-time SSRF re-check (legacy row / DNS changed since create).
        from app.netenv import provider_call_blocked_reason

        if await provider_call_blocked_reason(provider.owner_user_id, provider.base_url):
            return None
        secret = retrieve_secret(provider.secret_ref) if provider.secret_ref else None
        adapter = OpenAIAdapter(OpenAIConfig(base_url=provider.base_url, secret_ref=None, timeout=30.0))
        context = "\n".join(f"{t.get('speaker_name', '?')}: {t.get('content', '')}" for t in prior[-6:])
        prompt = (
            "Meeting: " + meeting.title + "\n" + "Agenda: " + meeting.agenda + "\n"
            + (("Said so far:\n" + context) if context else "") + "\n"
            "Share one specific, practical opinion in a short paragraph from your role perspective, with an actionable step. "
            "Do not claim you executed anything outside the meeting."
        )
        completion = await asyncio.wait_for(
            adapter.chat_completion(
                system_prompt=employee.system_prompt or f"You are {employee.name}, {employee.role}.",
                user_prompt=prompt,
                secret_value=secret,
                model=employee.provider_model_id,
            ),
            timeout=35,
        )
        text = adapter.extract_text_from_completion(completion).strip()
        # Count meeting spend toward the monthly budget (cycle C).
        from app.budgets.service import BudgetService

        await BudgetService.record_provider_cost(
            session, meeting.company_id, employee.id,
            getattr(completion, "usage", None), employee.provider_model_id,
        )
        return text or None
    except Exception:
        logger.info("meeting_provider_turn_failed", employee_id=employee.id)
        return None


@router.post("/companies/{company_id}/meetings", status_code=status.HTTP_201_CREATED)
async def create_meeting(company_id: str, body: MeetingCreate, user: User = Depends(get_current_user)):
    async with db.async_session_factory() as session:
        await require_company_role(session, company_id, user, CompanyRole.MEMBER)
        await _employees_in_company(session, company_id, body.participant_ids)
        meeting = Meeting(
            company_id=company_id,
            created_by=user.id,
            title=body.title.strip(),
            agenda=body.agenda,
            participant_ids=json.dumps(list(dict.fromkeys(body.participant_ids))),
        )
        session.add(meeting)
        await session.commit()
        await session.refresh(meeting)
        return _meeting_public(meeting)


@router.get("/companies/{company_id}/meetings")
async def list_meetings(company_id: str, user: User = Depends(get_current_user)):
    async with db.async_session_factory() as session:
        await require_company_role(session, company_id, user, CompanyRole.VIEWER)
        rows = (
            (
                await session.execute(
                    select(Meeting).where(Meeting.company_id == company_id).order_by(Meeting.created_at.desc())
                )
            )
            .scalars()
            .all()
        )
        return [_meeting_public(m) for m in rows]


@router.get("/companies/{company_id}/meetings/{meeting_id}")
async def get_meeting(company_id: str, meeting_id: str, user: User = Depends(get_current_user)):
    async with db.async_session_factory() as session:
        await require_company_role(session, company_id, user, CompanyRole.VIEWER)
        return _meeting_public(await _get_meeting(session, company_id, meeting_id))


@router.post("/companies/{company_id}/meetings/{meeting_id}/run")
async def run_meeting(company_id: str, meeting_id: str, user: User = Depends(get_current_user)):
    async with db.async_session_factory() as session:
        # Running a meeting spends provider quota per participant: admin+.
        await require_company_role(session, company_id, user, CompanyRole.ADMIN)
        meeting = await _get_meeting(session, company_id, meeting_id)
        # Inactive/archived participants cannot run tasks and must
        # not spend provider quota speaking in meetings either.
        _participants = await _employees_in_company(
            session, company_id, _loads(meeting.participant_ids, [])
        )
        if _participants and all(
            e.status in ("inactive", "archived") for e in _participants
        ):
            raise ConflictError(
                "All meeting participants are inactive; reactivate someone first"
            )
        # Monthly budget gate (cycle C): tasks pause at the cap,
        # meetings must not spend past it. Deterministic-only
        # meetings (no provider on any participant) still run.
        if any(
            e.provider_connection_id and e.provider_model_id
            for e in _participants
            if e.status not in ("inactive", "archived")
        ):
            from app.budgets.service import BudgetService

            if await BudgetService.company_budget_reached(session, company_id):
                raise ConflictError(
                    "Company monthly budget reached; raise the budget "
                    "in Budgets to run this meeting"
                )
        if meeting.status == "actions_approved":
            raise ConflictError("Meeting actions already approved; create a new meeting to re-run")
        # Claim the run atomically: two concurrent runs would each call
        # every participant's provider (double spend) and the later
        # transcript would silently overwrite the earlier one. A stale
        # "running" claim (>15 min: 20 participants x 35s provider cap,
        # or a crashed process) may be reclaimed; a fresh one conflicts.
        # Sequential re-runs of a completed meeting stay allowed.
        prev_status = meeting.status
        if prev_status == "running" and meeting.updated_at > _now() - timedelta(minutes=15):
            raise ConflictError("Meeting is already running")
        claim = await session.execute(
            sql_update(Meeting)
            .where(Meeting.id == meeting_id, Meeting.status == prev_status)
            .values(status="running", updated_at=_now())
        )
        if claim.rowcount != 1:
            raise ConflictError("Meeting is already running")
        await session.commit()
        await session.refresh(meeting)
        try:
            return await _run_meeting_claimed(session, company_id, meeting)
        except Exception:
            await session.rollback()
            await session.execute(
                sql_update(Meeting)
                .where(Meeting.id == meeting_id, Meeting.status == "running")
                .values(status=prev_status if prev_status != "running" else "draft", updated_at=_now())
            )
            await session.commit()
            raise


async def _run_meeting_claimed(session, company_id: str, meeting: Meeting):
        participants = [
            e
            for e in await _employees_in_company(
                session, company_id, _loads(meeting.participant_ids, [])
            )
            if e.status not in ("inactive", "archived")
        ]
        # Preserve owner interventions: intervening on a draft (or
        # completed) meeting then running it used to overwrite the
        # transcript and silently lose the owner's turns (real-use
        # sweep 2026-12-31 07:54 backend). Employee turns are
        # regenerated; user turns carry over once.
        transcript: list[dict] = [
            t for t in _loads(meeting.transcript, [])
            if isinstance(t, dict) and t.get("kind") == "user"
        ]
        for employee in participants:
            text = await _provider_turn(session, employee, meeting, transcript)
            transcript.append(
                {
                    "speaker_id": employee.id,
                    "speaker_name": employee.name,
                    "role": employee.role,
                    "kind": "employee",
                    "source": "provider" if text else "deterministic",
                    "content": text or _deterministic_turn(employee, meeting),
                    "at": _now().isoformat(),
                }
            )
        agenda = (meeting.agenda or meeting.title).strip()
        decisions = [
            f"Start with a small measurable step on {agenda} and review its result before scaling.",
            "No spending, hiring or external sending without explicit approval from the company owner.",
        ]
        action_items = [
            {
                "title": f"[{meeting.title}] {employee.role} step: {agenda}"[:255],
                "prompt": (
                    f"Execute the step agreed in the {meeting.title} meeting about: {agenda}. "
                    f"From your role ({employee.role}), deliver a documented practical result and name any blocker or cost before any spending."
                ),
                "employee_id": employee.id,
                "status": "proposed",
            }
            for employee in participants
        ]
        from app.archived_guard import ARCHIVED_FROZEN_MESSAGE, company_is_archived

        if await company_is_archived(session, company_id):
            raise ConflictError(ARCHIVED_FROZEN_MESSAGE)
        meeting.transcript = json.dumps(transcript, ensure_ascii=False)
        meeting.decisions = json.dumps(decisions, ensure_ascii=False)
        meeting.action_items = json.dumps(action_items, ensure_ascii=False)
        meeting.status = "completed"
        await session.commit()
        await session.refresh(meeting)
        return _meeting_public(meeting)


@router.post("/companies/{company_id}/meetings/{meeting_id}/intervene")
async def intervene_meeting(
    company_id: str, meeting_id: str, body: InterveneIn, user: User = Depends(get_current_user)
):
    async with db.async_session_factory() as session:
        await require_company_role(session, company_id, user, CompanyRole.ADMIN)
        meeting = await _get_meeting(session, company_id, meeting_id)
        if meeting.status == "running":
            raise ConflictError("Meeting is running; wait for it to finish before intervening")
        if meeting.status == "actions_approved":
            # Terminal state: the action items already became tasks.
            # Appending turns (and spending provider quota on a
            # reply) after approval left the transcript contradicting
            # the approved decisions/tasks (sweep 2026-12-31 03:54
            # backend). Intervening on a merely completed meeting
            # stays allowed: run -> intervene -> approve-actions is
            # the designed lifecycle (test_features7).
            raise ConflictError(
                "Meeting actions already approved; create a new meeting to continue"
            )
        participants = await _employees_in_company(session, company_id, _loads(meeting.participant_ids, []))
        transcript = _loads(meeting.transcript, [])
        transcript.append(
            {
                "speaker_id": user.id,
                "speaker_name": "user",
                "role": "owner",
                "kind": "user",
                "source": "user",
                "content": body.message.strip(),
                "at": _now().isoformat(),
            }
        )
        responder = next(
            (e for e in participants if e.status not in ("inactive", "archived")),
            None,
        )
        if (
            responder is not None
            and responder.provider_connection_id
            and responder.provider_model_id
        ):
            from app.budgets.service import BudgetService

            if await BudgetService.company_budget_reached(session, company_id):
                raise ConflictError(
                    "Company monthly budget reached; raise the budget "
                    "in Budgets to continue this meeting"
                )
        if responder is not None:
            text = await _provider_turn(session, responder, meeting, transcript)
            source = "provider" if text else "deterministic"
            if not text:
                text = (
                    f"Got your note: {body.message.strip()}. "
                    + _deterministic_turn(responder, meeting)
                    + " We will adjust the plan on this basis and show the result before any external execution."
                )
            transcript.append(
                {
                    "speaker_id": responder.id,
                    "speaker_name": responder.name,
                    "role": responder.role,
                    "kind": "employee",
                    "source": source,
                    "content": text,
                    "at": _now().isoformat(),
                }
            )
        from app.archived_guard import ARCHIVED_FROZEN_MESSAGE, company_is_archived

        if await company_is_archived(session, company_id):
            raise ConflictError(ARCHIVED_FROZEN_MESSAGE)
        meeting.transcript = json.dumps(transcript, ensure_ascii=False)
        if meeting.status == "draft":
            meeting.status = "completed"
        await session.commit()
        await session.refresh(meeting)
        return _meeting_public(meeting)


@router.post("/companies/{company_id}/meetings/{meeting_id}/approve-actions")
async def approve_meeting_actions(company_id: str, meeting_id: str, user: User = Depends(get_current_user)):
    """The ONLY point meeting action items become tasks (explicit user call).
    Idempotent: a second call returns the already-created task ids."""
    async with db.async_session_factory() as session:
        await require_company_role(session, company_id, user, CompanyRole.MEMBER)
        meeting = await _get_meeting(session, company_id, meeting_id)
        if meeting.status == "running":
            raise ConflictError("Meeting is running; wait for it to finish before approving actions")
        action_items = _loads(meeting.action_items, [])
        if meeting.status == "actions_approved":
            return {
                "meeting": _meeting_public(meeting),
                "task_ids": [a["task_id"] for a in action_items if isinstance(a, dict) and a.get("task_id")],
                "already_approved": True,
            }
        if not action_items:
            raise ConflictError("Meeting has no action items; run the meeting first")
        if not all(
            isinstance(a, dict)
            and isinstance(a.get("title"), str)
            and isinstance(a.get("prompt"), str)
            for a in action_items
        ):
            raise ConflictError("Meeting action items are corrupt; re-run the meeting")
        # Claim the approval atomically: concurrent approve-actions
        # calls (double-click, second tab) each saw a not-yet-approved
        # meeting and each created a full set of duplicate tasks.
        # Exactly one caller flips the status; losers re-read and
        # return the winner's task ids (the documented idempotency).
        prev_status = meeting.status
        claim = await session.execute(
            sql_update(Meeting)
            .where(Meeting.id == meeting_id, Meeting.status == prev_status)
            .values(status="actions_approved", updated_at=_now())
        )
        if claim.rowcount != 1:
            await session.rollback()
            meeting = await _get_meeting(session, company_id, meeting_id)
            if meeting.status == "actions_approved":
                items = _loads(meeting.action_items, [])
                return {
                    "meeting": _meeting_public(meeting),
                    "task_ids": [a["task_id"] for a in items if isinstance(a, dict) and a.get("task_id")],
                    "already_approved": True,
                }
            raise ConflictError("Meeting is running; wait for it to finish before approving actions")
        task_ids = []
        for item in action_items:
            employee = await session.get(Employee, item.get("employee_id") or "")
            if not employee or employee.company_id != company_id:
                raise NotFoundError("Employee not found")
            task = Task(
                company_id=company_id,
                employee_id=employee.id,
                title=item["title"][:255],
                prompt=item["prompt"],
                status=TaskStatus.DRAFT.value,
            )
            session.add(task)
            await session.flush()
            item["task_id"] = task.id
            item["status"] = "task_created"
            task_ids.append(task.id)
        meeting.action_items = json.dumps(action_items, ensure_ascii=False)
        meeting.status = "actions_approved"
        await session.commit()
        await session.refresh(meeting)
        return {"meeting": _meeting_public(meeting), "task_ids": task_ids, "already_approved": False}


# ------------------------------------------------------- workday / schedules


def _validate_task_template(v):
    """Same caps _template_dict stores (title 255 / prompt 10,000):
    reject absurd templates instead of storing a 200k prompt that
    later becomes a task bypassing the task prompt cap."""
    if v is None:
        return v
    if isinstance(v, str):
        if len(v) > 10_000:
            raise ValueError("task_template must be at most 10000 characters")
        if v and not v.strip():
            raise ValueError("task_template cannot be blank")
        # Control/bidi chars would land verbatim in the created
        # task's prompt (sweep 2026-12-31 04:54 backend).
        return clean_multiline_text(v, "Text")
    if isinstance(v, dict):
        if len(json.dumps(v, ensure_ascii=False, default=str)) > 20_000:
            raise ValueError("task_template is too large")
        # Unknown keys (titel/promt) used to be dropped, so the
        # schedule ran with title/prompt defaulted to its own name
        # instead of the intended task (cycle hunt 2026-12-30 23:33).
        _unknown = sorted(set(v) - {"title", "prompt"})
        if _unknown:
            raise ValueError(
                "task_template has unknown field(s): " + ", ".join(_unknown)
            )
        for _k, _cap in (("title", 255), ("prompt", 10_000)):
            # A non-string title/prompt (123, true, [...], {...}) was
            # silently str()-coerced by _template_dict, so the
            # schedule ran a task titled "123" / "True" / "['x']"
            # instead of refusing the malformed template (mega
            # sweep 2026-12-31, cycle E). null keeps meaning
            # "fall back to the schedule name".
            if _k in v and v[_k] is not None and not isinstance(v[_k], str):
                raise ValueError(f"task_template.{_k} must be a string")
            if isinstance(v.get(_k), str) and len(v[_k]) > _cap:
                raise ValueError(f"task_template.{_k} must be at most {_cap} characters")
            # A whitespace-only title/prompt created a task with a
            # blank title and prompt on run-now, bypassing the task
            # blank checks (mega sweep 2026-12-31, cycle F).
            if isinstance(v.get(_k), str) and v[_k] and not v[_k].strip():
                raise ValueError(f"task_template.{_k} cannot be blank")
            if isinstance(v.get(_k), str):
                clean_multiline_text(v[_k], "Text")
    return v


class ScheduleCreate(BaseModel):
    # extra="forbid": a mistyped field name must 422, not be
    # silently ignored while a default takes its place
    # (cycle hunt 2026-12-30 23:33, backend).
    model_config = ConfigDict(protected_namespaces=(), extra="forbid")
    name: str = Field(min_length=1, max_length=255)
    cron_or_time: str = Field(min_length=1, max_length=100)

    @field_validator("name")
    @classmethod
    def _name_not_blank(cls, v: str) -> str:
        return clean_display_name(v, "Name")
    task_template: dict | str = Field(default_factory=dict)

    @field_validator("task_template")
    @classmethod
    def _template(cls, v):
        return _validate_task_template(v)

    employee_id: str
    enabled: StrictBool = True


class SchedulePatch(BaseModel):
    # extra="forbid": a mistyped field name must 422, not be
    # silently ignored while a default takes its place
    # (cycle hunt 2026-12-30 23:33, backend).
    model_config = ConfigDict(protected_namespaces=(), extra="forbid")

    name: str | None = Field(default=None, max_length=255)

    @field_validator("name")
    @classmethod
    def _name(cls, v: str | None) -> str | None:
        return clean_optional_display_name(v, "Name")
    cron_or_time: str | None = Field(default=None, max_length=100)
    task_template: dict | str | None = None

    @field_validator("task_template")
    @classmethod
    def _template(cls, v):
        return _validate_task_template(v)

    employee_id: str | None = None
    enabled: StrictBool | None = None


def _cron_field_values(part: str, lo: int, hi: int) -> set[int]:
    """Expand one already-validated cron field to its value set."""
    values: set[int] = set()
    for piece in part.split(","):
        base, _, step = piece.partition("/")
        step_n = int(step) if step else 1
        if base == "*":
            start, end = lo, hi
        elif "-" in base:
            a, b = base.split("-", 1)
            start, end = int(a), int(b)
        else:
            start = end = int(base)
        values.update(range(start, end + 1, step_n))
    return values


def _validate_cron_or_time(value: str) -> str:
    value = value.strip()
    m = re.fullmatch(r"([01]?\d|2[0-3]):([0-5]\d)", value)
    if m:
        return f"{int(m.group(1)):02d}:{m.group(2)}"
    parts = value.split()
    if len(parts) == 5 and all(re.fullmatch(r"[\d\*/,\-]+", p) for p in parts):
        # Reject out-of-range fields (e.g. "99 99 * * *") instead of
        # silently storing a schedule that can never fire.
        bounds = [(0, 59), (0, 23), (1, 31), (1, 12), (0, 7)]
        for part, (lo, hi) in zip(parts, bounds, strict=True):
            for piece in part.split(","):
                segments = piece.split("/")
                if len(segments) > 2 or not segments[0]:
                    raise ValidationError("cron_or_time field out of range")
                if len(segments) == 2 and not (segments[1].isdigit() and int(segments[1]) >= 1):
                    raise ValidationError("cron_or_time step must be at least 1")
                base = segments[0]
                if base == "*":
                    continue
                nums = base.split("-")
                if len(nums) > 2 or not all(n.isdigit() and lo <= int(n) <= hi for n in nums):
                    raise ValidationError("cron_or_time field out of range")
                if len(nums) == 2 and int(nums[0]) > int(nums[1]):
                    raise ValidationError("cron_or_time range is reversed")
        # Impossible calendar dates ("0 0 31 4 *", "0 0 30 2 *") are
        # in-range field by field but can never fire — the same
        # silent-never-runs trap the bounds check above exists for.
        # Only when day-of-month and month are both restricted and
        # day-of-week is "*": a restricted day-of-week still fires
        # under standard cron OR semantics, and Feb 29 is real.
        dom, month, dow = parts[2], parts[3], parts[4]
        if dom != "*" and month != "*" and dow == "*":
            days_in_month = [31, 29, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31]
            doms = _cron_field_values(dom, 1, 31)
            months = _cron_field_values(month, 1, 12)
            if not any(d <= days_in_month[m - 1] for d in doms for m in months):
                raise ValidationError(
                    "cron_or_time day-of-month never occurs in the given month"
                )
        return value
    raise ValidationError("cron_or_time must be HH:MM or a 5-field cron expression")


def _template_dict(template: dict | str, fallback_title: str) -> dict:
    if isinstance(template, str):
        return {"title": fallback_title, "prompt": template.strip() or fallback_title}
    _title = str(template.get("title") or "").strip() or fallback_title
    _prompt = (
        str(template.get("prompt") or "").strip()
        or str(template.get("title") or "").strip()
        or fallback_title
    )
    return {"title": _title[:255], "prompt": _prompt[:10000]}


def _schedule_public(s: WorkSchedule) -> dict:
    return {
        "id": s.id,
        "company_id": s.company_id,
        "created_by": s.created_by,
        "name": s.name,
        "cron_or_time": s.cron_or_time,
        "task_template": _loads(s.task_template, {}),
        "employee_id": s.employee_id,
        "enabled": s.enabled,
        "last_run_date": s.last_run_date,
        "last_run_at": s.last_run_at,
        "created_at": s.created_at,
        "updated_at": s.updated_at,
    }


async def _get_schedule(session, company_id: str, schedule_id: str) -> WorkSchedule:
    schedule = await session.get(WorkSchedule, schedule_id)
    if not schedule or schedule.company_id != company_id:
        raise NotFoundError("Schedule not found")
    return schedule


async def _create_task_from_schedule(session, schedule: WorkSchedule) -> Task:
    template = _loads(schedule.task_template, {})
    task = Task(
        company_id=schedule.company_id,
        employee_id=schedule.employee_id,
        title=str(template.get("title") or schedule.name)[:255],
        prompt=str(template.get("prompt") or schedule.name),
        status=TaskStatus.DRAFT.value,
    )
    session.add(task)
    await session.flush()
    schedule.last_run_date = _now().date().isoformat()
    schedule.last_run_at = _now()
    return task


@router.post("/companies/{company_id}/schedules", status_code=status.HTTP_201_CREATED)
async def create_schedule(company_id: str, body: ScheduleCreate, user: User = Depends(get_current_user)):
    async with db.async_session_factory() as session:
        await require_company_role(session, company_id, user, CompanyRole.MEMBER)
        await _employees_in_company(session, company_id, [body.employee_id])
        schedule = WorkSchedule(
            company_id=company_id,
            created_by=user.id,
            name=body.name.strip(),
            cron_or_time=_validate_cron_or_time(body.cron_or_time),
            task_template=json.dumps(_template_dict(body.task_template, body.name.strip()), ensure_ascii=False),
            employee_id=body.employee_id,
            enabled=body.enabled,
        )
        session.add(schedule)
        await session.commit()
        await session.refresh(schedule)
        return _schedule_public(schedule)


@router.get("/companies/{company_id}/schedules")
async def list_schedules(company_id: str, user: User = Depends(get_current_user)):
    async with db.async_session_factory() as session:
        await require_company_role(session, company_id, user, CompanyRole.VIEWER)
        rows = (
            (
                await session.execute(
                    select(WorkSchedule)
                    .where(WorkSchedule.company_id == company_id)
                    .order_by(WorkSchedule.created_at.desc())
                )
            )
            .scalars()
            .all()
        )
        return [_schedule_public(s) for s in rows]


@router.get("/companies/{company_id}/schedules/{schedule_id}")
async def get_schedule(company_id: str, schedule_id: str, user: User = Depends(get_current_user)):
    async with db.async_session_factory() as session:
        await require_company_role(session, company_id, user, CompanyRole.VIEWER)
        return _schedule_public(await _get_schedule(session, company_id, schedule_id))


@router.patch("/companies/{company_id}/schedules/{schedule_id}")
async def patch_schedule(
    company_id: str, schedule_id: str, body: SchedulePatch, user: User = Depends(get_current_user)
):
    async with db.async_session_factory() as session:
        await require_company_role(session, company_id, user, CompanyRole.MEMBER)
        schedule = await _get_schedule(session, company_id, schedule_id)
        if body.name is not None:
            if not body.name.strip():
                raise ValidationError("Name cannot be empty")
            schedule.name = body.name.strip()
        if body.cron_or_time is not None:
            schedule.cron_or_time = _validate_cron_or_time(body.cron_or_time)
        if body.task_template is not None:
            schedule.task_template = json.dumps(
                _template_dict(body.task_template, schedule.name), ensure_ascii=False
            )
        if body.employee_id is not None:
            await _employees_in_company(session, company_id, [body.employee_id])
            schedule.employee_id = body.employee_id
        if body.enabled is not None:
            schedule.enabled = body.enabled
        await session.commit()
        await session.refresh(schedule)
        return _schedule_public(schedule)


@router.delete("/companies/{company_id}/schedules/{schedule_id}")
async def delete_schedule(company_id: str, schedule_id: str, user: User = Depends(get_current_user)):
    async with db.async_session_factory() as session:
        await require_company_role(session, company_id, user, CompanyRole.MEMBER)
        schedule = await _get_schedule(session, company_id, schedule_id)
        result = await session.execute(
            sql_delete(WorkSchedule).where(WorkSchedule.id == schedule.id)
        )
        if result.rowcount != 1:
            raise NotFoundError("Schedule not found")
        await session.commit()
        return {"message": "deleted"}


# A second run-now inside this window is a double-click / retry of
# the same intent, not a new one: exactly one draft is created.
RUN_NOW_DEDUPE_SECONDS = 2


async def _claim_schedule_run(session, schedule: WorkSchedule) -> bool:
    """Atomic claim for one run-now: conditional UPDATE that only
    lands when the previous run is older than the dedupe window.
    Concurrent calls (double-click, retry storm) therefore create
    exactly one draft even when they stagger past each other's
    commits; a deliberate repeat after the window claims normally."""
    now = _now()
    cutoff = now - timedelta(seconds=RUN_NOW_DEDUPE_SECONDS)
    result = await session.execute(
        sql_update(WorkSchedule)
        .where(
            WorkSchedule.id == schedule.id,
            (WorkSchedule.last_run_at.is_(None)) | (WorkSchedule.last_run_at < cutoff),
        )
        .values(last_run_at=now, last_run_date=now.date().isoformat())
    )
    if result.rowcount != 1:
        return False
    schedule.last_run_at = now
    schedule.last_run_date = now.date().isoformat()
    return True


@router.post("/companies/{company_id}/schedules/{schedule_id}/run-now")
async def run_schedule_now(company_id: str, schedule_id: str, user: User = Depends(get_current_user)):
    """Explicit user call: creates one draft task (never auto-runs/spends)."""
    async with db.async_session_factory() as session:
        await require_company_role(session, company_id, user, CompanyRole.MEMBER)
        schedule = await _get_schedule(session, company_id, schedule_id)
        if not await _claim_schedule_run(session, schedule):
            await session.rollback()
            raise ConflictError("Schedule is already being run; try again in a moment")
        task = await _create_task_from_schedule(session, schedule)
        await session.commit()
        return {
            "schedule": _schedule_public(schedule),
            "task_id": task.id,
            "task": {"id": task.id, "title": task.title, "status": task.status, "employee_id": task.employee_id},
        }


def _schedule_due(schedule: WorkSchedule, now: datetime) -> bool:
    """Daily HH:MM (or 'M H * * *' cron) due check, once per day."""
    if not schedule.enabled or schedule.last_run_date == now.date().isoformat():
        return False
    value = schedule.cron_or_time.strip()
    m = re.fullmatch(r"(\d{1,2}):(\d{2})", value)
    if not m:
        parts = value.split()
        if len(parts) == 5 and parts[2:] == ["*", "*", "*"] and parts[0].isdigit() and parts[1].isdigit():
            m = re.fullmatch(r"(\d{1,2}):(\d{2})", f"{parts[1]}:{int(parts[0]):02d}")
        else:
            return False  # richer crons: run-now only, documented limit
    due_minutes = int(m.group(1)) * 60 + int(m.group(2))
    return now.hour * 60 + now.minute >= due_minutes


async def scheduler_tick(now: datetime | None = None) -> list[str]:
    """Create draft tasks for due schedules. Idempotent per day via
    last_run_date. Returns created task ids. Safe to call repeatedly."""
    now = now or _now()
    created: list[str] = []
    async with db.async_session_factory() as session:
        rows = (
            (
                await session.execute(
                    select(WorkSchedule)
                    .join(Company, Company.id == WorkSchedule.company_id)
                    .where(
                        WorkSchedule.enabled == True,
                        # Archived companies are frozen: their
                        # schedules create nothing until unarchived.
                        Company.status != "archived",
                    )
                )
            )
            .scalars()
            .all()
        )
        for schedule in rows:
            if not _schedule_due(schedule, now):
                continue
            try:
                async with session.begin_nested():
                    task = await _create_task_from_schedule(session, schedule)
                    # _create_task_from_schedule stamps today; honour injected now.
                    schedule.last_run_date = now.date().isoformat()
                    schedule.last_run_at = now
                created.append(task.id)
            except Exception:
                logger.warning("scheduler_schedule_failed", schedule_id=schedule.id)
        await session.commit()
    return created


async def scheduler_loop(interval_seconds: int = 60) -> None:
    """Startup background loop (wired in main.py); failures never crash app."""
    while True:
        try:
            await scheduler_tick()
        except Exception:
            logger.exception("scheduler_tick_failed")
        await asyncio.sleep(interval_seconds)


@router.get("/companies/{company_id}/morning-report")
async def morning_report(company_id: str, user: User = Depends(get_current_user)):
    async with db.async_session_factory() as session:
        await require_company_role(session, company_id, user, CompanyRole.VIEWER)
        since = _now() - timedelta(hours=24)
        tasks = (
            (
                await session.execute(
                    select(Task).where(Task.company_id == company_id, Task.created_at >= since)
                )
            )
            .scalars()
            .all()
        )
        done = [t for t in tasks if t.status == TaskStatus.COMPLETED.value]
        pending_approvals = (
            await session.execute(
                select(func.count())
                .select_from(ApprovalRequest)
                .where(
                    ApprovalRequest.company_id == company_id,
                    ApprovalRequest.status == ApprovalStatus.PENDING.value,
                )
            )
        ).scalar() or 0
        cost = round(sum(t.cost_usd or 0.0 for t in tasks), 6)
        active_employee_ids = {t.employee_id for t in tasks}
        employees_active = (
            await session.execute(
                select(func.count())
                .select_from(Employee)
                .where(Employee.company_id == company_id, Employee.status == "active")
            )
        ).scalar() or 0
        summary = (
            f"Last 24 hours: {len(done)} of {len(tasks)} tasks completed, "
            f"{pending_approvals} pending approvals, cost ${cost:.4f}, "
            f"{len(active_employee_ids)} employees worked on tasks ({employees_active} active employees total)."
        )
        return {
            "company_id": company_id,
            "window_hours": 24,
            "since": since,
            "tasks_total_24h": len(tasks),
            "tasks_done_24h": len(done),
            "tasks_by_status": {
                s: sum(1 for t in tasks if t.status == s) for s in sorted({t.status for t in tasks})
            },
            "pending_approvals": pending_approvals,
            "cost_usd_24h": cost,
            "employees_active": employees_active,
            "employees_with_tasks_24h": len(active_employee_ids),
            "summary": summary,
        }


# ---------------------------------------------------------------- marketplace

# Curated, well-known public skill sources. Installing still goes through the
# exact same fetch + vetting path as /skills/import (github-only, blocked
# content rejected); the catalog itself grants nothing.
SKILL_CATALOG = [
    {
        "id": "anthropic-skills",
        "name": "Anthropic Skills (official examples)",
        "description": "Official example Agent Skills from Anthropic.",
        "url": "https://github.com/anthropics/skills",
        "kind": "github_skill_source",
    },
    {
        "id": "obra-superpowers",
        "name": "Superpowers skills",
        "description": "Community collection of development workflow skills.",
        "url": "https://github.com/obra/superpowers",
        "kind": "github_skill_source",
    },
    {
        "id": "awesome-claude-skills",
        "name": "Awesome Claude Skills (index)",
        "description": "Curated index of community skills; pick a SKILL.md URL from it to install.",
        "url": "https://github.com/travisvn/awesome-claude-skills",
        "kind": "github_skill_source",
    },
]

EMPLOYEE_TEMPLATES = [
    {
        "id": "marketing-copywriter",
        "name": "Marketing Copywriter",
        "role": "Marketing Copywriter",
        "rank": "member",
        "system_prompt": "Write clear, honest marketing copy: state price, shipping and cash on delivery clearly, with no exaggeration or unconfirmed promises. Any publishing or spending needs explicit approval.",
        "description": "Marketing copy with clear price/shipping/COD.",
    },
    {
        "id": "sales-support",
        "name": "Sales & Customer Support",
        "role": "Sales & Customer Support",
        "rank": "member",
        "system_prompt": "Be polite and patient with customers, even difficult ones. Collect name, address, phone and size before confirming any order, never promise an unapproved discount, and never message a customer without explicit approval.",
        "description": "Polite COD order-taking and support.",
    },
    {
        "id": "research-analyst",
        "name": "Research Analyst",
        "role": "Research Analyst",
        "rank": "senior",
        "system_prompt": "Search trusted sources first, never invent numbers, cite the source for every important fact, and separate confirmed facts from uncertain ones.",
        "description": "Sourced research and summaries.",
    },
    {
        "id": "code-reviewer",
        "name": "Code Reviewer",
        "role": "Code Reviewer",
        "rank": "senior",
        "system_prompt": "Review code for logic correctness, edge cases, security and permissions, performance, and missing tests. Name the file and line and suggest a specific fix.",
        "description": "Code review for correctness/security/tests.",
    },
    {
        "id": "operations-coordinator",
        "name": "Operations Coordinator",
        "role": "Operations Coordinator",
        "rank": "team_lead",
        "system_prompt": "Coordinate daily tasks: clear priorities, an owner for every task, follow-up on pending approvals, and a short morning report with numbers. No hiring or spending without explicit approval.",
        "description": "Daily coordination and morning reporting.",
    },
]


class InstallSkillIn(BaseModel):
    # extra="forbid": a mistyped field name must 422, not be
    # silently ignored while a default takes its place
    # (cycle hunt 2026-12-30 23:33, backend).
    model_config = ConfigDict(protected_namespaces=(), extra="forbid")

    url: str = Field(min_length=1, max_length=500)


class EmployeeTemplateIn(BaseModel):
    # extra="forbid": a mistyped field name must 422, not be
    # silently ignored while a default takes its place
    # (cycle hunt 2026-12-30 23:33, backend).
    model_config = ConfigDict(protected_namespaces=(), extra="forbid")

    template_id: str = Field(min_length=1, max_length=100)
    name: str | None = Field(default=None, max_length=255)
    department_id: str | None = None


def _skill_public(s: Skill) -> dict:
    return {
        "id": s.id,
        "company_id": s.company_id,
        "name": s.name,
        "display_name": s.display_name,
        "description": s.description,
        "source": s.source,
        "source_url": s.source_url,
        "version": s.version,
        "vetting_status": s.vetting_status,
        "vetting_report": _loads(s.vetting_report, {}),
        "enabled": s.enabled,
        "is_builtin": s.is_builtin,
        "created_at": s.created_at,
    }


@router.get("/companies/{company_id}/marketplace")
async def marketplace_catalog(company_id: str, user: User = Depends(get_current_user)):
    async with db.async_session_factory() as session:
        await require_company_role(session, company_id, user, CompanyRole.VIEWER)
    return {"skill_sources": SKILL_CATALOG, "employee_templates": EMPLOYEE_TEMPLATES}


@router.get("/companies/{company_id}/marketplace/skills-store")
async def marketplace_skills_store(
    company_id: str,
    q: str = Query(default="", max_length=120),
    sort: str = Query(default="stars", pattern="^(stars|updated|forks)$"),
    refresh: bool = Query(default=False),
    user: User = Depends(get_current_user),
):
    """GitHub skills store: discovery only, nothing installs from here.

    Browsing is viewer+; installing stays admin+ through install-skill,
    which re-fetches and re-vets the SKILL.md on the explicit click.
    """
    async with db.async_session_factory() as session:
        await require_company_role(session, company_id, user, CompanyRole.VIEWER)
        installed = (
            await session.execute(select(Skill).where(Skill.company_id == company_id))
        ).scalars().all()
    installed_urls = {s.source_url for s in installed if s.source_url}
    installed_names = {s.name for s in installed}
    payload = await search_skills_store(q=q, sort=sort, refresh=refresh)
    items = []
    for item in payload["items"]:
        items.append(
            {
                **item,
                "installed": item["skill_url"] in installed_urls
                or slugify(item.get("slug") or item["name"]) in installed_names,
            }
        )
    return {**payload, "items": items}


@router.post("/companies/{company_id}/marketplace/install-skill", status_code=status.HTTP_201_CREATED)
async def marketplace_install_skill(
    company_id: str, body: InstallSkillIn, user: User = Depends(get_current_user)
):
    """Same rules as skills import: github/raw only, SKILL.md, vetting gate.
    Admin only (matches /skills/import). Blocked content is rejected."""
    async with db.async_session_factory() as session:
        await require_company_role(session, company_id, user, CompanyRole.ADMIN)
    url = body.url.strip()
    if not (url.startswith("https://github.com/") or url.startswith("https://raw.githubusercontent.com/")):
        raise ValidationError("Only github.com / raw.githubusercontent.com URLs allowed")
    candidates = github_raw_candidates(url)
    if not candidates:
        raise ValidationError("Only github.com / raw.githubusercontent.com URLs allowed")
    fetched_text = None
    last_status = None
    try:
        async with httpx.AsyncClient(timeout=20, follow_redirects=False, **proxy_kwargs("https://raw.githubusercontent.com")) as client:
            for raw in candidates:
                async with client.stream("GET", raw) as response:
                    last_status = response.status_code
                    if response.status_code != 200:
                        continue
                    chunks, total = [], 0
                    async for chunk in response.aiter_bytes():
                        total += len(chunk)
                        if total > 1_000_000:
                            raise ValidationError("SKILL.md too large (max 1MB)")
                        chunks.append(chunk)
                    fetched_text = b"".join(chunks).decode("utf-8", "replace")
                    break
    except httpx.HTTPError as exc:
        raise ValidationError(f"Could not fetch SKILL.md: {exc}") from None
    if fetched_text is None:
        raise ValidationError(
            f"Could not fetch SKILL.md ({last_status}); paste a direct SKILL.md or folder URL"
        )
    slug, display, desc, instructions = parse_skill_md(fetched_text)
    if not (instructions or "").strip():
        raise ValidationError("Skill instructions must not be empty")
    # Same stored-size caps as every other skill door (sweep
    # 2026-12-31 08:36 backend).
    if len(instructions) > MAX_SKILL_INSTRUCTIONS:
        raise ValidationError(
            f"Skill instructions too long (max {MAX_SKILL_INSTRUCTIONS} characters)"
        )
    if desc and len(desc) > MAX_SKILL_DESCRIPTION:
        raise ValidationError(
            f"Skill description too long (max {MAX_SKILL_DESCRIPTION} characters)"
        )
    report = vet_skill(" ".join([display or "", desc or "", instructions or ""]))
    if report["status"] == "blocked":
        raise ValidationError(f"Skill blocked by vetting: {[f['rule'] for f in report['findings']]}")
    async with db.async_session_factory() as session:
        await require_company_role(session, company_id, user, CompanyRole.ADMIN)
        existing = (
            await session.execute(
                select(Skill).where(Skill.company_id == company_id, Skill.name == slugify(slug))
            )
        ).scalars().first()
        if existing:
            raise ConflictError("Skill with this name already exists in company")
        skill = Skill(
            company_id=company_id,
            owner_user_id=user.id,
            name=slugify(slug),
            display_name=display,
            description=desc,
            instructions=instructions,
            source="github",
            source_url=url,
            version="1.0.0",
            vetting_status=report["status"],
            vetting_report=json.dumps(report),
            enabled=report["status"] == "ok",
            is_builtin=False,
        )
        session.add(skill)
        try:
            await session.commit()
        except IntegrityError:
            await session.rollback()
            raise ConflictError("Skill with this name already exists in company") from None
        await session.refresh(skill)
        return _skill_public(skill)


def _employee_public(e: Employee) -> dict:
    return {
        "id": e.id,
        "company_id": e.company_id,
        "name": e.name,
        "role": e.role,
        "system_prompt": e.system_prompt,
        "provider_connection_id": e.provider_connection_id,
        "provider_model_id": e.provider_model_id,
        "status": e.status,
        "department_id": e.department_id,
        "rank": e.rank,
        "created_at": e.created_at,
    }


@router.post("/companies/{company_id}/marketplace/employee-template", status_code=status.HTTP_201_CREATED)
async def marketplace_employee_template(
    company_id: str, body: EmployeeTemplateIn, user: User = Depends(get_current_user)
):
    """Creates an employee ONLY on this explicit user call (admin+, matching
    employee creation). No provider key is attached."""
    template = next((t for t in EMPLOYEE_TEMPLATES if t["id"] == body.template_id), None)
    if not template:
        raise NotFoundError("Employee template not found")
    async with db.async_session_factory() as session:
        await require_company_role(session, company_id, user, CompanyRole.ADMIN)
        if body.department_id:
            dept = await session.get(Department, body.department_id)
            if not dept or dept.company_id != company_id:
                raise NotFoundError("Department not found")
        company = await session.get(Company, company_id)
        employee = Employee(
            company_id=company_id,
            owner_user_id=company.owner_user_id if company else user.id,
            name=(body.name or template["name"]).strip(),
            role=template["role"],
            system_prompt=template["system_prompt"],
            provider_connection_id=None,
            provider_model_id=None,
            department_id=body.department_id,
            rank=template["rank"],
        )
        session.add(employee)
        await session.commit()
        await session.refresh(employee)
        return {"template_id": template["id"], "employee": _employee_public(employee)}


# ------------------------------------------------------------- visual memory

_IMAGE_MAGIC = [
    (b"\x89PNG\r\n\x1a\n", "image/png", ".png"),
    (b"\xff\xd8\xff", "image/jpeg", ".jpg"),
    (b"GIF87a", "image/gif", ".gif"),
    (b"GIF89a", "image/gif", ".gif"),
]


def _detect_image(data: bytes) -> tuple[str, str] | None:
    # Magic bytes alone stored truncated/corrupt files (an 8-byte
    # PNG header, a 3-byte JPEG) that render as broken images for
    # every viewer; require each format's minimal structure and
    # terminator too (real-use sweep 2026-12-31 07:54 backend).
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        # IHDR must be the first chunk and IEND the last.
        if (
            len(data) >= 45
            and data[12:16] == b"IHDR"
            and data[-12:] == b"\x00\x00\x00\x00IEND\xaeB`\x82"
        ):
            return "image/png", ".png"
        return None
    if data.startswith(b"\xff\xd8\xff"):
        if len(data) >= 10 and data.endswith(b"\xff\xd9"):
            return "image/jpeg", ".jpg"
        return None
    if data.startswith((b"GIF87a", b"GIF89a")):
        if len(data) >= 14 and data.endswith(b"\x3b"):
            return "image/gif", ".gif"
        return None
    if len(data) >= 20 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        riff_size = int.from_bytes(data[4:8], "little")
        if riff_size == len(data) - 8 and data[12:15] == b"VP8":
            return "image/webp", ".webp"
        return None
    return None


def visual_memory_dir() -> Path:
    env = os.environ.get("NEXUS_DATA_DIR")
    if env:
        return Path(env).expanduser() / "visual_memory"
    # Default must match the backup data dir (~/.nexus-ai/data) or
    # visual memories silently fall outside every backup. Installs
    # that already have files in the legacy ~/.nexus-ai/visual_memory
    # keep using it (backups capture that legacy dir explicitly).
    current = Path.home() / ".nexus-ai" / "data" / "visual_memory"
    legacy = Path.home() / ".nexus-ai" / "visual_memory"
    if legacy.is_dir() and not current.is_dir():
        return legacy
    return current


class VisualMemoryCreate(BaseModel):
    # extra="forbid": a mistyped field name must 422, not be
    # silently ignored while a default takes its place
    # (cycle hunt 2026-12-30 23:33, backend).
    model_config = ConfigDict(protected_namespaces=(), extra="forbid")
    caption: MultilineText = Field(default="", max_length=2000)
    employee_id: str | None = None
    task_id: str | None = None
    image_data_url: str | None = None
    file_name: str | None = Field(default=None, max_length=255)
    content_base64: str | None = None


def _visual_public(v: VisualMemory) -> dict:
    return {
        "id": v.id,
        "company_id": v.company_id,
        "created_by": v.created_by,
        "caption": v.caption,
        "employee_id": v.employee_id,
        "task_id": v.task_id,
        "file_name": v.file_name,
        "content_type": v.content_type,
        "size_bytes": v.size_bytes,
        "image_url": f"/companies/{v.company_id}/visual-memories/{v.id}/image",
        "created_at": v.created_at,
    }


@router.post("/companies/{company_id}/visual-memories", status_code=status.HTTP_201_CREATED)
async def create_visual_memory(
    company_id: str, body: VisualMemoryCreate, user: User = Depends(get_current_user)
):
    # Authorize before decoding up to 5MB of attacker-supplied base64.
    async with db.async_session_factory() as _auth_session:
        await require_company_role(_auth_session, company_id, user, CompanyRole.MEMBER)
    # The caption is stored and shown to every company viewer, so it
    # gets the same secret scan as company memory text: a labeled
    # secret in a caption was stored verbatim (mega sweep
    # 2026-12-31, cycle E).
    if contains_secret(body.caption) or (
        body.file_name and contains_secret(body.file_name)
    ):
        # The stored file_name is shown to every viewer too:
        # "password: Hunter2.png" was sanitized to
        # "password__Hunter2.png", value still readable (cycle F).
        raise ValidationError(
            "Caption appears to contain secrets. Visual memory creation rejected."
        )
    encoded = body.content_base64
    if body.image_data_url:
        m = re.fullmatch(r"data:image/[a-zA-Z0-9.+-]+;base64,(.+)", body.image_data_url.strip(), re.S)
        if not m:
            raise ValidationError("image_data_url must be a base64 image data URL")
        encoded = m.group(1)
    if not encoded:
        raise ValidationError("Provide image_data_url or content_base64")
    if len(encoded) > (MAX_IMAGE_BYTES * 4 // 3 + 1024):
        raise ValidationError("Image too large (max 5MB)")
    try:
        data = base64.b64decode(encoded, validate=True)
    except (binascii.Error, ValueError):
        raise ValidationError("Invalid base64 image data") from None
    if len(data) > MAX_IMAGE_BYTES:
        raise ValidationError("Image too large (max 5MB)")
    detected = _detect_image(data)
    if not detected:
        raise ValidationError("Unsupported image type (PNG/JPEG/GIF/WebP only, checked by magic bytes)")
    content_type, ext = detected
    async with db.async_session_factory() as session:
        await require_company_role(session, company_id, user, CompanyRole.MEMBER)
        _count = (
            await session.execute(
                select(func.count()).select_from(VisualMemory).where(VisualMemory.company_id == company_id)
            )
        ).scalar() or 0
        if _count >= 500:
            raise ValidationError("Visual memory quota reached for this company (500 images)")
        if body.employee_id:
            await _employees_in_company(session, company_id, [body.employee_id])
        if body.task_id:
            task = await session.get(Task, body.task_id)
            if not task or task.company_id != company_id:
                raise NotFoundError("Task not found")
        safe_name = re.sub(r"[^A-Za-z0-9._-]", "_", Path(body.file_name or f"image{ext}").name)[:120]
        # Strip stacked image/foreign extensions ("photo.png.exe" used to
        # be stored as "photo.png.png"); the detected type wins.
        stem = safe_name
        while "." in stem and Path(stem).suffix.lower() in {ext, ".png", ".jpg", ".jpeg", ".gif", ".webp", ".exe", ".svg", ".html", ".php", ".js"}:
            stem = Path(stem).stem
        safe_name = (stem or "image") + ext
        record = VisualMemory(
            company_id=company_id,
            created_by=user.id,
            caption=body.caption,
            employee_id=body.employee_id,
            task_id=body.task_id,
            file_name=safe_name,
            content_type=content_type,
            size_bytes=len(data),
            storage_path="pending",
        )
        session.add(record)
        await session.flush()
        relative = f"{company_id}/{record.id}{ext}"
        target = visual_memory_dir() / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        record.storage_path = relative
        try:
            await session.commit()
        except Exception:
            await session.rollback()
            target.unlink(missing_ok=True)
            raise
        await session.refresh(record)
        return _visual_public(record)


@router.get("/companies/{company_id}/visual-memories")
async def list_visual_memories(
    company_id: str,
    employee_id: str | None = Query(None),
    task_id: str | None = Query(None),
    user: User = Depends(get_current_user),
):
    async with db.async_session_factory() as session:
        await require_company_role(session, company_id, user, CompanyRole.VIEWER)
        stmt = select(VisualMemory).where(VisualMemory.company_id == company_id)
        if employee_id:
            stmt = stmt.where(VisualMemory.employee_id == employee_id)
        if task_id:
            stmt = stmt.where(VisualMemory.task_id == task_id)
        rows = (await session.execute(stmt.order_by(VisualMemory.created_at.desc()))).scalars().all()
        return [_visual_public(v) for v in rows]


@router.get("/companies/{company_id}/visual-memories/{memory_id}/image")
async def get_visual_memory_image(
    company_id: str, memory_id: str, request: Request, user: User = Depends(get_current_user)
):
    async with db.async_session_factory() as session:
        await require_company_role(session, company_id, user, CompanyRole.VIEWER)
        record = await session.get(VisualMemory, memory_id)
        if not record or record.company_id != company_id:
            raise NotFoundError("Visual memory not found")
        base = visual_memory_dir().resolve()
        target = (base / record.storage_path).resolve()
        if base not in target.parents or not target.is_file():
            raise NotFoundError("Visual memory image not found")
        data = target.read_bytes()
        # ETag/Range/conditional GET (real-use sweep 2026-12-30 12:54):
        # the phone gallery re-downloaded the whole image on every view
        # and ignored Range/If-None-Match. Content is immutable per id.
        etag = f'"{hashlib.sha256(data).hexdigest()}"'
        headers = {
            "Content-Disposition": f'inline; filename="{record.file_name}"',
            "X-Content-Type-Options": "nosniff",
            "Content-Security-Policy": "sandbox",
            "ETag": etag,
            "Cache-Control": "private, max-age=86400",
            "Accept-Ranges": "bytes",
        }
        if request.headers.get("if-none-match") in (etag, "*"):
            return Response(status_code=304, headers=headers)
        range_header = request.headers.get("range", "")
        m = re.fullmatch(r"bytes=(\d*)-(\d*)", range_header.strip())
        if m and (m.group(1) or m.group(2)):
            total = len(data)
            if m.group(1):
                start = int(m.group(1))
                end = min(int(m.group(2)), total - 1) if m.group(2) else total - 1
            else:  # suffix range: last N bytes
                start = max(total - int(m.group(2)), 0)
                end = total - 1
            if start > end or start >= total:
                return Response(
                    status_code=416,
                    headers={**headers, "Content-Range": f"bytes */{total}"},
                )
            return Response(
                content=data[start : end + 1],
                status_code=206,
                media_type=record.content_type,
                headers={**headers, "Content-Range": f"bytes {start}-{end}/{total}"},
            )
        return Response(content=data, media_type=record.content_type, headers=headers)


@router.delete("/companies/{company_id}/visual-memories/{memory_id}")
async def delete_visual_memory(
    company_id: str, memory_id: str, user: User = Depends(get_current_user)
):
    # There was no way to remove a visual memory at all (DELETE
    # 404'd): a mistakenly uploaded image stayed until the whole
    # company was deleted (real-use sweep 2026-12-31 08:36 backend).
    # Creator or company admin/owner may delete; viewers cannot.
    # Archived companies are frozen by the archived-guard
    # middleware (DELETE under /companies/{id}/... -> 409).
    async with db.async_session_factory() as session:
        membership = await require_company_role(
            session, company_id, user, CompanyRole.MEMBER
        )
        record = await session.get(VisualMemory, memory_id)
        if not record or record.company_id != company_id:
            raise NotFoundError("Visual memory not found")
        if record.created_by != user.id and membership.role not in ("admin", "owner"):
            raise PermissionDeniedError(
                "Only the creator or a company admin can delete this visual memory"
            )
        storage_path = record.storage_path
        result = await session.execute(
            sql_delete(VisualMemory).where(
                VisualMemory.id == memory_id,
                VisualMemory.company_id == company_id,
            )
        )
        if result.rowcount != 1:
            await session.rollback()
            raise NotFoundError("Visual memory not found")
        await session.commit()
    # Row is gone; remove the file too (best effort, same traversal
    # guard as the image read).
    base = visual_memory_dir().resolve()
    target = (base / storage_path).resolve()
    if base in target.parents:
        target.unlink(missing_ok=True)
    return {"message": "deleted"}


# ------------------------------------------- generic retail COD template
# Public, generic e-commerce cash-on-delivery starter. No private business
# names, prices or details: departments/employees are draft (no provider
# keys), and nothing is published, sent or spent by creating it.

RETAIL_COD_DEPARTMENTS = [
    ("Marketing", "Organic content and product presentation; price, shipping and COD stated clearly."),
    ("Sales", "Order taking: name, address, phone and size/variant confirmed before any order."),
    ("Support", "Polite, patient customer support; no unapproved discounts or promises."),
]
RETAIL_COD_EMPLOYEES = [
    ("Marketing Copywriter", "Marketing Copywriter", "Marketing",
     "Write honest, clear marketing copy for cash-on-delivery products: price and shipping stated clearly, no exaggeration. No publishing or spending without explicit approval."),
    ("Sales Representative", "Sales Representative", "Sales",
     "Collect the customer name, address, phone and size/variant before confirming any cash-on-delivery order. No unapproved discounts, and never message a customer without explicit approval."),
    ("Customer Support", "Customer Support", "Support",
     "Reply to customers politely and patiently, even difficult ones, follow up on order status, and escalate problems to the company owner instead of making unconfirmed promises."),
]


class RetailCodTemplateIn(BaseModel):
    # extra="forbid": a mistyped field name must 422, not be
    # silently ignored while a default takes its place
    # (cycle hunt 2026-12-30 23:33, backend).
    model_config = ConfigDict(protected_namespaces=(), extra="forbid")

    name: str | None = Field(default=None, max_length=255)

    @field_validator("name")
    @classmethod
    def _name(cls, v: str | None) -> str | None:
        # Template creation bypasses CompanyCreate, so the company
        # name guard must live here too. Blank keeps the default.
        if v is None or not v.strip():
            return None
        return clean_display_name(v, "Name")


@router.post("/companies/from-template/retail-cod", status_code=status.HTTP_201_CREATED)
async def create_retail_cod_company(
    body: RetailCodTemplateIn | None = None, user: User = Depends(get_current_user)
):
    """Explicit user call only. Idempotent-ish: if the user already owns a
    company with the base name, a numeric suffix is used instead of
    duplicating silently under the same name."""
    base_name = (body.name.strip() if body and body.name and body.name.strip() else "Retail COD Store")
    async with db.async_session_factory() as session:
        owned_names = {
            row[0]
            for row in (
                await session.execute(select(Company.name).where(Company.owner_user_id == user.id))
            ).all()
        }
        name = base_name
        suffix = 2
        while name in owned_names:
            name = f"{base_name} {suffix}"
            suffix += 1
        company = Company(
            owner_user_id=user.id,
            name=name,
            description="Generic e-commerce cash-on-delivery starter (draft employees, no provider keys).",
        )
        session.add(company)
        await session.flush()
        session.add(
            CompanyMembership(
                company_id=company.id, user_id=user.id, role=CompanyRole.OWNER.value, invited_by=None
            )
        )
        departments: dict[str, Department] = {}
        for dept_name, description in RETAIL_COD_DEPARTMENTS:
            dept = Department(company_id=company.id, name=dept_name, description=description)
            session.add(dept)
            departments[dept_name] = dept
        await session.flush()
        employees = []
        for emp_name, role, dept_name, prompt in RETAIL_COD_EMPLOYEES:
            employee = Employee(
                company_id=company.id,
                owner_user_id=user.id,
                name=emp_name,
                role=role,
                system_prompt=prompt,
                provider_connection_id=None,
                provider_model_id=None,
                department_id=departments[dept_name].id,
                rank="member",
            )
            session.add(employee)
            employees.append(employee)
        await session.flush()
        for (_n, _r, dept_name, _p), employee in zip(RETAIL_COD_EMPLOYEES, employees, strict=True):
            departments[dept_name].head_employee_id = employee.id
        await session.commit()
        return {
            "template": "retail-cod",
            "company": {"id": company.id, "name": company.name, "description": company.description},
            "company_id": company.id,
            "departments": [
                {"id": d.id, "name": d.name, "head_employee_id": d.head_employee_id}
                for d in departments.values()
            ],
            "department_ids": [d.id for d in departments.values()],
            "employees": [_employee_public(e) for e in employees],
            "employee_ids": [e.id for e in employees],
        }


# -------------------------------------------------------------- notifications


class SubscribeIn(BaseModel):
    # extra="forbid": a mistyped field name must 422, not be
    # silently ignored while a default takes its place
    # (cycle hunt 2026-12-30 23:33, backend).
    model_config = ConfigDict(protected_namespaces=(), extra="forbid")

    endpoint: str = Field(min_length=1, max_length=4000)
    keys: dict = Field(default_factory=dict)

    @field_validator("keys")
    @classmethod
    def _keys_size(cls, v):
        # Push keys (p256dh/auth) are ~100 chars; anything huge is bloat.
        if len(json.dumps(v, ensure_ascii=False, default=str)) > 4096:
            raise ValueError("keys are too large")
        # Present keys must be real Web Push keys (base64url): p256dh is
        # a 65-byte uncompressed P-256 point, auth a 16-byte secret.
        # Storing garbage ("!!!", "") only fails later, silently.
        # An empty dict stays allowed (keys are optional in the API).
        # Unknown keys (a "p256d" typo) were stored and ignored the
        # same silent way (cycle hunt 2026-12-30 23:54).
        unknown = sorted(set(v) - {"p256dh", "auth"})
        if unknown:
            raise ValueError(
                f"unknown push key field(s): {', '.join(unknown)}; "
                "allowed: auth, p256dh"
            )
        import base64

        for name, size in (("p256dh", 65), ("auth", 16)):
            if name not in v:
                continue
            raw = v[name]
            if not isinstance(raw, str) or not raw:
                raise ValueError(f"keys.{name} must be a base64url string")
            try:
                decoded = base64.urlsafe_b64decode(raw + "=" * (-len(raw) % 4))
            except Exception:
                raise ValueError(f"keys.{name} must be base64url") from None
            if len(decoded) != size or (name == "p256dh" and decoded[0] != 0x04):
                raise ValueError(f"keys.{name} has an invalid length")
        return v


def notification_public(n: Notification) -> dict:
    data = _loads(getattr(n, "data", None), {})
    action = _loads(getattr(n, "action", None), {})
    if not action:
        # Rows created before data/action existed still get the action
        # their related_type/kind implies, so old notifications stay
        # actionable after upgrade.
        action = notification_action(n.company_id, n.kind, n.related_type, n.related_id, data)
    return {
        "id": n.id,
        "company_id": n.company_id,
        "user_id": n.user_id,
        "kind": n.kind,
        "title": n.title,
        "body": n.body,
        "is_read": n.is_read,
        "related_type": n.related_type,
        "related_id": n.related_id,
        "data": data,
        "action": action,
        "created_at": n.created_at,
        "updated_at": getattr(n, "updated_at", None) or n.created_at,
    }


# Back-compat alias (existing call sites in this module).
_notification_public = notification_public


@router.get("/companies/{company_id}/notifications")
async def list_notifications(
    company_id: str, unread_only: bool = Query(False), user: User = Depends(get_current_user)
):
    async with db.async_session_factory() as session:
        await require_company_role(session, company_id, user, CompanyRole.VIEWER)
        stmt = select(Notification).where(
            Notification.company_id == company_id, Notification.user_id == user.id
        )
        if unread_only:
            stmt = stmt.where(Notification.is_read == False)
        rows = (await session.execute(stmt.order_by(Notification.created_at.desc()))).scalars().all()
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
        return {"notifications": [_notification_public(n) for n in rows], "unread_count": unread}


@router.post("/companies/{company_id}/notifications/{notification_id}/read")
async def mark_notification_read(
    company_id: str, notification_id: str, user: User = Depends(get_current_user)
):
    async with db.async_session_factory() as session:
        await require_company_role(session, company_id, user, CompanyRole.VIEWER)
        note = await session.get(Notification, notification_id)
        if not note or note.company_id != company_id or note.user_id != user.id:
            raise NotFoundError("Notification not found")
        if not note.is_read:
            # Idempotent: re-marking a read notification must not bump
            # updated_at, or device sync redelivers it as a change.
            note.is_read = True
            note.updated_at = _now()
            await session.commit()
        return _notification_public(note)


@router.post("/companies/{company_id}/notifications/read-all")
async def mark_all_notifications_read(company_id: str, user: User = Depends(get_current_user)):
    async with db.async_session_factory() as session:
        await require_company_role(session, company_id, user, CompanyRole.VIEWER)
        rows = (
            (
                await session.execute(
                    select(Notification).where(
                        Notification.company_id == company_id,
                        Notification.user_id == user.id,
                        Notification.is_read == False,
                    )
                )
            )
            .scalars()
            .all()
        )
        for note in rows:
            note.is_read = True
            note.updated_at = _now()
        await session.commit()
        return {"marked_read": len(rows), "unread_count": 0}


@router.delete("/companies/{company_id}/notifications/{notification_id}")
async def delete_notification(
    company_id: str, notification_id: str, user: User = Depends(get_current_user)
):
    """Delete one of the caller's own notifications in this company."""
    async with db.async_session_factory() as session:
        await require_company_role(session, company_id, user, CompanyRole.VIEWER)
        note = await session.get(Notification, notification_id)
        if not note or note.company_id != company_id or note.user_id != user.id:
            raise NotFoundError("Notification not found")
        result = await session.execute(
            sql_delete(Notification).where(
                Notification.id == notification_id,
                Notification.company_id == company_id,
                Notification.user_id == user.id,
            )
        )
        if result.rowcount != 1:
            await session.rollback()
            raise NotFoundError("Notification not found")
        await session.commit()
        return {"deleted": 1}


@router.delete("/companies/{company_id}/notifications")
async def clear_notifications(company_id: str, user: User = Depends(get_current_user)):
    """Clear all of the caller's own notifications in this company."""
    async with db.async_session_factory() as session:
        await require_company_role(session, company_id, user, CompanyRole.VIEWER)
        result = await session.execute(
            sql_delete(Notification).where(
                Notification.company_id == company_id,
                Notification.user_id == user.id,
            )
        )
        await session.commit()
        return {"deleted": int(result.rowcount or 0)}


@router.post("/companies/{company_id}/notifications/subscribe", status_code=status.HTTP_201_CREATED)
async def subscribe_push(company_id: str, body: SubscribeIn, user: User = Depends(get_current_user)):
    """Store a Web Push subscription. Stored only: this backend never sends
    push messages (no VAPID keys configured), notifications stay in-app."""
    async with db.async_session_factory() as _auth_session:
        await require_company_role(_auth_session, company_id, user, CompanyRole.VIEWER)
    endpoint = body.endpoint.strip()
    if not endpoint.startswith("https://"):
        raise ValidationError("Push endpoint must be an https URL")
    from urllib.parse import urlparse as _up

    try:
        _parsed = _up(endpoint)
    except ValueError:  # malformed IPv6 literal raised a 500 (sweep 2026-12-30 13:54)
        raise ValidationError("Push endpoint must be an https URL") from None
    if "%" in (_parsed.hostname or ""):
        # Percent-encoded host (%31%32%37.0.0.1) slipped past the
        # local-host check below while plain loopback was refused
        # (real-use sweep 2026-12-31 05:54 backend).
        raise ValidationError("Push endpoint host must not be percent-encoded")
    from app.netenv import invalid_bracketed_host as _invalid_bracketed

    if _invalid_bracketed(_parsed):
        # Future IP literal (https://[v7.a]/push) is not a real host
        # (sweep 2026-12-31 06:54, same hole as provider/MCP URLs).
        raise ValidationError("Push endpoint must be an https URL")
    if _parsed.username or _parsed.password:
        # Credentials embedded in the endpoint would be stored and echoed
        # back in API responses; real push endpoints never carry them.
        raise ValidationError("Push endpoint must not contain credentials")
    try:
        _port = _parsed.port
    except ValueError:
        raise ValidationError("Push endpoint port must be between 1 and 65535") from None
    if _port is not None and not 1 <= _port <= 65535:
        raise ValidationError("Push endpoint port must be between 1 and 65535")
    _host = (_parsed.hostname or "").lower()
    # is_local_host covers localhost/*.localhost/*.local/*.internal,
    # literal IPs in inet_aton forms (2130706433, 0x7f000001,
    # 0177.0.0.1) and a missing host (https:///path was stored);
    # sub.localhost slipped through the hand-rolled copy here
    # (cycle hunt 2026-12-30 23:54).
    from app.netenv import is_local_host as _is_local_host

    if _is_local_host(_host):
        raise ValidationError("Push endpoint host not allowed")
    endpoint_hash = hashlib.sha256(endpoint.encode()).hexdigest()
    async with db.async_session_factory() as session:
        await require_company_role(session, company_id, user, CompanyRole.VIEWER)
        existing = (
            await session.execute(
                select(PushSubscription).where(
                    PushSubscription.company_id == company_id,
                    PushSubscription.user_id == user.id,
                    PushSubscription.endpoint_hash == endpoint_hash,
                )
            )
        ).scalar_one_or_none()
        if existing:
            existing.keys = json.dumps(body.keys)
            await session.commit()
            sub = existing
        else:
            sub = PushSubscription(
                company_id=company_id,
                user_id=user.id,
                endpoint=endpoint,
                endpoint_hash=endpoint_hash,
                keys=json.dumps(body.keys),
            )
            session.add(sub)
            await session.commit()
            await session.refresh(sub)
        return {"id": sub.id, "company_id": company_id, "endpoint": sub.endpoint, "stored_only": True}


@router.post("/companies/{company_id}/notifications/test", status_code=status.HTTP_201_CREATED)
async def test_notification(company_id: str, user: User = Depends(get_current_user)):
    async with db.async_session_factory() as session:
        await require_company_role(session, company_id, user, CompanyRole.VIEWER)
        note = await create_notification(
            session,
            company_id=company_id,
            user_id=user.id,
            kind="test",
            title="Test notification",
            body="In-app notifications work. Nothing is sent externally.",
        )
        await session.commit()
        await session.refresh(note)
        return _notification_public(note)


# --------------------------------------------------------------- simulations

_RISK_WORDS = ("risk", "خطر", "مخاطر", "expensive", "مكلف", "unknown", "غير مؤكد", "delay", "تأخير")
_COST_WORDS = ("paid", "ads", "إعلان", "مدفوع", "buy", "شراء", "hire", "توظيف", "spend", "صرف")
_IMPACT_WORDS = ("growth", "نمو", "sales", "مبيعات", "customers", "عملاء", "reach", "وصول", "revenue", "دخل")
_SAFE_WORDS = ("free", "مجاني", "organic", "عضوي", "test", "تجربة", "small", "صغير", "pilot", "تدريجي")


class SimulationCreate(BaseModel):
    # extra="forbid": a mistyped field name must 422, not be
    # silently ignored while a default takes its place
    # (cycle hunt 2026-12-30 23:33, backend).
    model_config = ConfigDict(protected_namespaces=(), extra="forbid")
    title: str = Field(min_length=1, max_length=255)
    scenario: MultilineText = Field(default="", max_length=10000)

    @field_validator("title")
    @classmethod
    def _title_not_blank(cls, v: str) -> str:
        return clean_display_name(v, "Title")
    # A decision simulation needs at least two options to compare;
    # a single option "won" by default (mega sweep 2026-12-31,
    # cycle E).
    options: list[Any] = Field(min_length=2, max_length=20)

    @field_validator("options")
    @classmethod
    def _options_size(cls, v):
        if len(json.dumps(v, ensure_ascii=False, default=str)) > 50_000:
            raise ValueError("options are too large (max 50000 characters total)")
        # Unknown keys inside an option dict were silently ignored
        # while scoring fell back to defaults: {"name": "opt1",
        # "cost_usdd": 5} created a simulation whose estimated cost
        # was null (cycle hunt 2026-12-30 23:54). Only the keys the
        # scorer actually reads are allowed, with sane types.
        allowed = {"name", "title", "description", "estimated_cost_usd"}
        for option in v:
            if isinstance(option, str):
                clean_multiline_text(option, "Text")
                continue
            if not isinstance(option, dict):
                raise ValueError("each simulation option must be a string or an object")
            unknown = sorted(set(option) - allowed)
            if unknown:
                raise ValueError(
                    f"unknown simulation option field(s): {', '.join(unknown)}; "
                    f"allowed: {', '.join(sorted(allowed))}"
                )
            for field in ("name", "title", "description"):
                if field in option and not isinstance(option[field], str):
                    raise ValueError(f"simulation option {field} must be a string")
                if isinstance(option.get(field), str):
                    clean_multiline_text(option[field], "Text")
            cost = option.get("estimated_cost_usd")
            if cost is not None and (
                isinstance(cost, bool)
                or not isinstance(cost, int | float)
                or not 0 <= cost <= 1_000_000_000
            ):
                raise ValueError(
                    "simulation option estimated_cost_usd must be a number "
                    "between 0 and 1000000000"
                )
        # Duplicate option names make the ranked result ambiguous
        # (two rows both called "a" with different scores/costs,
        # mega sweep 2026-12-31, cycle C).
        names = [
            (o if isinstance(o, str) else str(o.get("name") or o.get("title") or ""))
            .strip()
            .casefold()
            for o in v
        ]
        # Blank/whitespace option names ("", "   ", {"name": " "})
        # produced unnamed ranked rows and a recommendation naming
        # nobody (same cycle).
        if any(not name for name in names):
            raise ValueError("simulation options must have non-empty names")
        if len(names) != len(set(names)):
            raise ValueError("simulation options must have unique names")
        return v


def _score_option(option: Any) -> dict:
    if isinstance(option, dict):
        name = str(option.get("name") or option.get("title") or "option")
        text = " ".join(str(v) for v in option.values())
        given_cost = option.get("estimated_cost_usd")
    else:
        name = str(option)
        text = name
        given_cost = None
    low = text.lower()
    risk_hits = sum(low.count(w) for w in _RISK_WORDS)
    cost_hits = sum(low.count(w) for w in _COST_WORDS)
    impact_hits = sum(low.count(w) for w in _IMPACT_WORDS)
    safe_hits = sum(low.count(w) for w in _SAFE_WORDS)
    # Deterministic, explainable scoring (no provider, no execution).
    risk = max(5, min(95, 35 + 15 * risk_hits + 5 * cost_hits - 10 * safe_hits))
    impact = max(5, min(95, 40 + 15 * impact_hits + 5 * safe_hits - 5 * risk_hits))
    if isinstance(given_cost, int | float) and not isinstance(given_cost, bool) and 0 <= given_cost < float('inf'):
        cost_usd = float(given_cost)
        cost_level = "low" if cost_usd == 0 else "medium" if cost_usd <= 50 else "high"
    else:
        cost_level = "high" if cost_hits >= 2 else "medium" if cost_hits == 1 else "low"
        cost_usd = None
    cost_penalty = {"low": 0, "medium": 10, "high": 25}[cost_level]
    score = round(max(0, min(100, impact - risk * 0.5 - cost_penalty + 20)), 1)
    return {
        "name": name,
        "score": score,
        "risk_score": risk,
        "risk_level": "high" if risk >= 65 else "medium" if risk >= 40 else "low",
        "cost_level": cost_level,
        "estimated_cost_usd": cost_usd,
        "impact_score": impact,
        "impact_level": "high" if impact >= 65 else "medium" if impact >= 40 else "low",
        "rationale": (
            f"Deterministic estimate: impact {impact}/100, risk {risk}/100, cost {cost_level}. "
            "Simulation only; nothing was executed, spent or sent."
        ),
    }


def _simulation_public(s: Simulation) -> dict:
    return {
        "id": s.id,
        "company_id": s.company_id,
        "created_by": s.created_by,
        "title": s.title,
        "scenario": s.scenario,
        "options": _loads(s.options, []),
        "results": _loads(s.results, []),
        "recommendation": s.recommendation,
        "executed": False,
        "created_at": s.created_at,
    }


@router.post("/companies/{company_id}/simulations", status_code=status.HTTP_201_CREATED)
async def create_simulation(company_id: str, body: SimulationCreate, user: User = Depends(get_current_user)):
    async with db.async_session_factory() as session:
        await require_company_role(session, company_id, user, CompanyRole.MEMBER)
        results = sorted((_score_option(o) for o in body.options), key=lambda r: r["score"], reverse=True)
        best = results[0]
        _lvl = {"low": "low", "medium": "medium", "high": "high"}
        recommendation = (
            f"Best estimated option: {best['name']} (score {best['score']}/100, "
            f"risk {_lvl[best['risk_level']]}, cost {_lvl[best['cost_level']]}, "
            f"impact {_lvl[best['impact_level']]}). "
            "This is a simulation only; nothing was executed. Execution needs an explicit decision and approval."
        )
        sim = Simulation(
            company_id=company_id,
            created_by=user.id,
            title=body.title.strip(),
            scenario=body.scenario,
            options=json.dumps(body.options, ensure_ascii=False),
            results=json.dumps(results, ensure_ascii=False),
            recommendation=recommendation,
        )
        session.add(sim)
        await session.commit()
        await session.refresh(sim)
        return _simulation_public(sim)


@router.get("/companies/{company_id}/simulations")
async def list_simulations(company_id: str, user: User = Depends(get_current_user)):
    async with db.async_session_factory() as session:
        await require_company_role(session, company_id, user, CompanyRole.VIEWER)
        rows = (
            (
                await session.execute(
                    select(Simulation)
                    .where(Simulation.company_id == company_id)
                    .order_by(Simulation.created_at.desc())
                )
            )
            .scalars()
            .all()
        )
        return [_simulation_public(s) for s in rows]


@router.get("/companies/{company_id}/simulations/{simulation_id}")
async def get_simulation(company_id: str, simulation_id: str, user: User = Depends(get_current_user)):
    async with db.async_session_factory() as session:
        await require_company_role(session, company_id, user, CompanyRole.VIEWER)
        sim = await session.get(Simulation, simulation_id)
        if not sim or sim.company_id != company_id:
            raise NotFoundError("Simulation not found")
        return _simulation_public(sim)
