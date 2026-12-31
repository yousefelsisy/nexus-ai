"""Admin board: everything needing the app user's reply/decision, one inbox."""

from fastapi import APIRouter, BackgroundTasks, Depends, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select

from app import db
from app.auth import get_current_user
from app.collab.permissions import CompanyRole, accessible_company_ids, require_company_role
from app.db import User
from app.errors import ValidationError
from app.models.approval_request import ApprovalRequest, ApprovalStatus
from app.models.company import Company
from app.models.employee import Employee
from app.models.hiring_request import HiringRequest, HiringRequestStatus
from app.models.proposal import Proposal, ProposalStatus
from app.models.task import Task, TaskStatus
from app.text_validation import OptionalMultilineText

router = APIRouter(prefix="/admin-board", tags=["admin-board"])


class ActionIn(BaseModel):
    # extra="forbid": a mistyped field name must 422, not be
    # silently ignored while a default takes its place
    # (cycle hunt 2026-12-30 23:33, backend).
    model_config = ConfigDict(protected_namespaces=(), extra="forbid")

    company_id: str
    kind: str = Field(max_length=32)
    item_id: str
    decision: str = Field(max_length=32)
    # OptionalMultilineText: a reply note is appended to the task
    # prompt; NUL/bidi must not be stored (sweep 2026-12-31 05:54).
    note: OptionalMultilineText = Field(default=None, max_length=2000)


@router.get("")
async def admin_board(company_id: str | None = Query(None), user: User = Depends(get_current_user)):
    async with db.async_session_factory() as session:
        if company_id:
            await require_company_role(session, company_id, user, CompanyRole.VIEWER)
            cids = [company_id]
        else:
            cids = await accessible_company_ids(session, user.id)
        items = []
        if not cids:
            return {"items": [], "count": 0}
        companies = {
            c.id: c.name for c in (await session.execute(select(Company).where(Company.id.in_(cids)))).scalars().all()
        }
        emps = {
            e.id: e.name
            for e in (await session.execute(select(Employee).where(Employee.company_id.in_(cids)))).scalars().all()
        }
        for a in (
            (
                await session.execute(
                    select(ApprovalRequest).where(
                        ApprovalRequest.company_id.in_(cids), ApprovalRequest.status == ApprovalStatus.PENDING.value
                    )
                )
            )
            .scalars()
            .all()
        ):
            items.append(
                {
                    "kind": "approval",
                    "id": a.id,
                    "company_id": a.company_id,
                    "company": companies.get(a.company_id),
                    "title": "Approval required",
                    "detail": a.reason or a.approval_type,
                    "from": emps.get(a.requested_by, a.requested_by),
                    "created_at": a.requested_at.isoformat() if a.requested_at else None,
                    "actions": ["approve", "reject"],
                }
            )
        for p in (
            (
                await session.execute(
                    select(Proposal).where(Proposal.company_id.in_(cids), Proposal.status == ProposalStatus.PENDING)
                )
            )
            .scalars()
            .all()
        ):
            items.append(
                {
                    "kind": "proposal",
                    "id": p.id,
                    "company_id": p.company_id,
                    "company": companies.get(p.company_id),
                    "title": f"Proposal: {p.action}",
                    "detail": p.payload[:300],
                    "from": emps.get(p.from_employee_id),
                    "reviewer": emps.get(p.current_reviewer_employee_id),
                    "created_at": p.created_at.isoformat() if p.created_at else None,
                    "actions": ["approve", "reject", "forward"],
                }
            )
        for h in (
            (
                await session.execute(
                    select(HiringRequest).where(
                        HiringRequest.company_id.in_(cids),
                        HiringRequest.status.in_([HiringRequestStatus.OPEN.value, HiringRequestStatus.PROPOSED.value]),
                    )
                )
            )
            .scalars()
            .all()
        ):
            items.append(
                {
                    "kind": "hiring",
                    "id": h.id,
                    "company_id": h.company_id,
                    "company": companies.get(h.company_id),
                    "title": f"Hiring: {h.title}",
                    "detail": (h.justification or h.role_needed or "")[:300],
                    "from": emps.get(h.requested_by_employee_id),
                    "status": h.status,
                    "created_at": h.created_at.isoformat() if h.created_at else None,
                    "actions": ["approve", "reject"] if h.status == "proposed" else ["reject"],
                }
            )
        for t in (
            (
                await session.execute(
                    select(Task).where(
                        Task.company_id.in_(cids),
                        Task.status.in_([TaskStatus.WAITING_FOR_INPUT.value, TaskStatus.BLOCKED.value]),
                    )
                )
            )
            .scalars()
            .all()
        ):
            items.append(
                {
                    "kind": "task_blocked",
                    "id": t.id,
                    "company_id": t.company_id,
                    "company": companies.get(t.company_id),
                    "title": f"Blocked task: {t.title}",
                    "detail": (t.error or t.prompt or "")[:300],
                    "from": emps.get(t.employee_id),
                    "status": t.status,
                    "created_at": t.created_at.isoformat() if getattr(t, "created_at", None) else None,
                    "actions": ["reply"],
                }
            )
        items.sort(key=lambda x: x["created_at"] or "", reverse=True)
        return {"items": items, "count": len(items)}


@router.post("/action")
async def admin_action(
    body: ActionIn, background_tasks: BackgroundTasks, user: User = Depends(get_current_user)
):
    # An unknown decision must never silently become a rejection.
    _valid = {
        "approval": {"approve", "reject"},
        "proposal": {"approve", "reject", "forward"},
        "hiring": {"approve", "reject"},
        "task_blocked": {"reply"},
    }
    if body.kind not in _valid:
        raise ValidationError(f"Unknown kind {body.kind}")
    if body.decision not in _valid[body.kind]:
        raise ValidationError(f"Invalid decision '{body.decision}' for kind '{body.kind}'")
    if body.kind == "approval":
        from app.approvals.router import ApprovalAction, approve_request, reject_request

        action = ApprovalAction(reason=body.note, reviewer_note=body.note)
        if body.decision == "approve":
            # approve_request gained a BackgroundTasks parameter (the
            # non-blocking resume); pass ours through so the resumed
            # task still runs after this response, and use kwargs so a
            # future signature change cannot silently shift arguments.
            await approve_request(
                body.item_id,
                action,
                background_tasks,
                company_id=body.company_id,
                user=user,
            )
        else:
            await reject_request(
                body.item_id, action, company_id=body.company_id, user=user
            )
    elif body.kind == "proposal":
        from app.actions.router import ProposalDecision, decide_proposal

        await decide_proposal(
            body.item_id,
            ProposalDecision(decision=body.decision, note=body.note),
            company_id=body.company_id,
            user=user,
        )
    elif body.kind == "hiring":
        from app.hiring.router import approve_hiring_request, reject_hiring_request

        fn = approve_hiring_request if body.decision == "approve" else reject_hiring_request
        await fn(body.item_id, company_id=body.company_id, user=user)
    elif body.kind == "task_blocked":
        # reply = append note to prompt and requeue
        async with db.async_session_factory() as session:
            await require_company_role(session, body.company_id, user, CompanyRole.MEMBER)
            t = await session.get(Task, body.item_id)
            if not t or t.company_id != body.company_id:
                raise ValidationError("Task not found")
            if t.status not in (TaskStatus.WAITING_FOR_INPUT.value, TaskStatus.BLOCKED.value):
                raise ValidationError("Task is not blocked or waiting for input")
            if body.note:
                t.prompt = (t.prompt or "") + f"\n\nManager reply: {body.note}"
            t.status = TaskStatus.QUEUED.value
            t.error = None
            await session.commit()
        from app.tasks.router import run_task

        await run_task(body.item_id, company_id=body.company_id, user=user)
    else:
        raise ValidationError(f"Unknown kind {body.kind}")
    return {"ok": True}
