"""Agent action API endpoints with permission checks and approval workflow.

Implements:
- POST /agent-actions {employee_id, action, payload}: executor checks flag, executes or routes to Proposal
- Action types: create_department, hire_employee, fire_employee, edit_office, create_task
- Permission check: execute immediately if permitted, else create Proposal
- Approval chain: actor.manager_id -> ... -> CEO (rank ceo) -> owner
- Audit log: AgentActionLog entry for each executed action
"""

import json
from datetime import UTC, datetime

import structlog
from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app import db
from app.auth import get_current_user
from app.collab.permissions import (
    CompanyRole,
    RoleRank,
    parse_role,
    require_company_role,
)
from app.db import User
from app.errors import (
    NotFoundError,
    PermissionDeniedError,
    ValidationError,
)
from app.models.agent_action_log import AgentActionLog
from app.models.department import Department
from app.models.employee import Employee, EmployeeRank, EmployeeStatus
from app.models.hiring_request import HiringRequest, HiringRequestStatus
from app.models.proposal import Proposal, ProposalStatus
from app.models.task import Task, TaskStatus
from app.text_validation import OptionalMultilineText, clean_display_name, clean_multiline_text

logger = structlog.get_logger()

router = APIRouter(prefix="/actions", tags=["actions"])


# --- Pydantic Models ---


class AgentActionPayload(BaseModel):
    # extra="forbid": a mistyped field name must 422, not be
    # silently ignored while a default takes its place
    # (cycle hunt 2026-12-30 23:33, backend).
    model_config = ConfigDict(protected_namespaces=(), extra="forbid")

    employee_id: str
    action: str = Field(max_length=64)
    payload: dict = {}

    @field_validator("payload")
    @classmethod
    def _payload_size(cls, v):
        if len(json.dumps(v, ensure_ascii=False, default=str)) > 50_000:
            raise ValueError("payload is too large (max 50000 characters)")
        return v

    @field_validator("action")
    @classmethod
    def validate_action(cls, v: str) -> str:
        valid_actions = [
            "create_department",
            "hire_employee",
            "fire_employee",
            "edit_office",
            "create_task",
            "manage_skills",
            "manage_mcp",
        ]
        if v not in valid_actions:
            raise ValueError(f"Invalid action. Must be one of: {', '.join(valid_actions)}")
        return v


class AgentActionResult(BaseModel):
    model_config = ConfigDict(protected_namespaces=())

    success: bool
    proposal_id: str | None = None
    action: str
    message: str


class ProposalDecision(BaseModel):
    # extra="forbid": a mistyped field name must 422, not be
    # silently ignored while a default takes its place
    # (cycle hunt 2026-12-30 23:33, backend).
    model_config = ConfigDict(protected_namespaces=(), extra="forbid")

    decision: str = Field(max_length=32)  # "approve", "reject", "forward"
    # OptionalMultilineText: a reject note is stored as the proposal
    # result; NUL/bidi must not be stored (sweep 2026-12-31 05:54).
    note: OptionalMultilineText = Field(default=None, max_length=2000)
    action_payload: dict | None = None

    @field_validator("action_payload")
    @classmethod
    def _action_payload_size(cls, v):
        if v is not None and len(json.dumps(v, ensure_ascii=False, default=str)) > 50_000:
            raise ValueError("action_payload is too large (max 50000 characters)")
        return v


class ProposalPublic(BaseModel):
    model_config = ConfigDict(protected_namespaces=(), from_attributes=True)

    id: str
    company_id: str
    from_employee_id: str | None
    current_reviewer_employee_id: str | None
    action: str
    payload: str
    status: str
    history: str
    result: str | None = None
    executed_at: datetime | None = None
    created_at: datetime
    updated_at: datetime


# --- Helper Functions ---


def get_action_permission_key() -> dict:
    """Return mapping of action names to employee permission keys."""
    return {
        "create_department": "can_create_department",
        "hire_employee": "can_hire",
        "fire_employee": "can_fire",
        "edit_office": "can_edit_office",
        "create_task": "can_manage_tasks",
        "manage_skills": "can_manage_skills",
        "manage_mcp": "can_manage_mcp",
    }


def parse_action_permissions(permissions_json: str) -> dict:
    """Parse permissions JSON string into dict."""
    try:
        parsed = json.loads(permissions_json) if permissions_json else {}
    except (json.JSONDecodeError, TypeError):
        return {}
    return parsed if isinstance(parsed, dict) else {}


async def check_action_permission(
    session: AsyncSession,
    employee_id: str,
    company_id: str,
    action: str,
    actor: Employee,
) -> bool:
    """Check if employee has permission to perform action."""
    action_perms = get_action_permission_key()
    perm_key = action_perms.get(action, "")

    if not perm_key:
        return False

    perms = parse_action_permissions(actor.action_permissions)
    perm_value = perms.get(perm_key, False)

    # Only a real JSON true grants permission: a truthy string like
    # "false" (hand-edited / imported rows) must not widen access.
    if perm_value is not True:
        return False
    # Special case: fire_employee requires CEO rank to bypass approval
    if action == "fire_employee":
        return actor.rank == EmployeeRank.CEO.value
    return True


def get_manager_chain(employee: Employee) -> list[str]:
    """Get the management chain from employee up to CEO."""
    chain = []
    current = employee
    visited = set()

    while current and current.id not in visited:
        visited.add(current.id)
        if current.manager_id:
            chain.append(current.manager_id)
        else:
            break
        # We'd need to fetch the manager in batch; this is a simplified version
        # In actual implementation, we'd batch these lookups

    return chain


async def get_proposal_approver(
    session: AsyncSession,
    employee: Employee,
) -> Employee | None:
    """Get the next approver in the chain for a proposal."""
    if not employee.manager_id:
        return None

    stmt = select(Employee).where(Employee.id == employee.manager_id)
    manager = (await session.execute(stmt)).scalar_one_or_none()
    return manager


# Known payload keys per action. Unknown keys were silently
# ignored while defaults took their place: a flat
# {"name": "DeptX", "colour": ...} create_department payload (the
# shape is {"dept_data": {...}}) executed and created a department
# literally named "New Department" (cycle hunt 2026-12-31 00:21).
_ACTION_PAYLOAD_KEYS = {
    "create_department": {"dept_data"},
    "hire_employee": {"hire_data"},
    "fire_employee": {"employee_id"},
    "create_task": {"task_data"},
}
_ACTION_NESTED_KEYS = {
    "dept_data": {"name", "description", "color", "head_employee_id"},
    "task_data": {"title", "prompt"},
    "hire_data": {
        "hiring_request_id",
        "department_id",
        "manager_id",
        "name",
        "role",
        "system_prompt",
        "rank",
    },
}


def validate_action_payload(action: str, payload) -> None:
    """Refuse unknown payload keys instead of silently defaulting."""
    if not isinstance(payload, dict):
        raise ValidationError("Action payload must be an object")
    allowed = _ACTION_PAYLOAD_KEYS.get(action)
    if allowed is None:
        return  # edit_office / manage_* payloads are free-form notes
    unknown = sorted(set(payload) - allowed)
    if unknown:
        raise ValidationError(
            f"Unknown payload field(s) for {action}: {', '.join(unknown)}"
        )
    for nested_key, nested_allowed in _ACTION_NESTED_KEYS.items():
        nested = payload.get(nested_key)
        if isinstance(nested, dict):
            nested_unknown = sorted(set(nested) - nested_allowed)
            if nested_unknown:
                raise ValidationError(
                    f"Unknown {nested_key} field(s): "
                    f"{', '.join(nested_unknown)}"
                )


async def execute_action(
    session: AsyncSession,
    company_id: str,
    actor: Employee,
    action: str,
    payload: dict,
) -> dict:
    """Execute the action and return result."""
    result = {"success": True, "message": f"Action {action} executed successfully"}

    validate_action_payload(action, payload)
    if action == "create_department":
        dept_data = payload.get("dept_data", {})
        if not isinstance(dept_data, dict):
            raise ValidationError("dept_data must be an object")
        for _field in ("name", "description", "color", "head_employee_id"):
            if dept_data.get(_field) is not None and not isinstance(dept_data[_field], str):
                raise ValidationError(f"dept_data.{_field} must be a string")
        if dept_data.get("name") is not None and not dept_data["name"].strip():
            raise ValidationError("dept_data.name cannot be empty")
        # Same limits as the departments API: an unvalidated color or
        # over-long description stored here poisons every later
        # department list/get response (DepartmentPublic rejects it).
        if dept_data.get("description") is not None and len(dept_data["description"]) > 5000:
            raise ValidationError("dept_data.description must be at most 5000 characters")
        if dept_data.get("description") is not None:
            # Same multiline guard as the departments API: executing
            # a proposal stored a NUL description verbatim (real-use
            # sweep 2026-12-31 05:54 backend).
            try:
                clean_multiline_text(dept_data["description"], "Text")
            except ValueError as e:
                raise ValidationError(str(e)) from None
        if dept_data.get("color") is not None:
            import re as _re

            if not _re.fullmatch(r"#[0-9a-fA-F]{6}", dept_data["color"]):
                raise ValidationError("dept_data.color must be a hex color like #FF5733")
        if dept_data.get("head_employee_id"):
            _head = await session.get(Employee, dept_data["head_employee_id"])
            if not _head or _head.company_id != company_id:
                raise ValidationError("Head employee not in this company")
        try:
            _dept_name = clean_display_name(dept_data.get("name") or "New Department", "Name")[:255]
        except ValueError as e:
            raise ValidationError(str(e)) from None
        dept = Department(
            company_id=company_id,
            name=_dept_name,
            description=dept_data.get("description"),
            color=dept_data.get("color"),
            head_employee_id=dept_data.get("head_employee_id") or None,
        )
        session.add(dept)
        await session.flush()
        result["department_id"] = dept.id
        result["message"] = f"Department {dept.name} created"

    elif action == "hire_employee":
        # Create hiring request in proposed state, then hire
        hire_data = payload.get("hire_data", {})
        if not isinstance(hire_data, dict):
            raise ValidationError("hire_data must be an object")
        hr_stmt = select(HiringRequest).where(HiringRequest.id == hire_data.get("hiring_request_id"), HiringRequest.company_id == company_id)
        hr = (await session.execute(hr_stmt)).scalar_one_or_none()

        if not hr:
            raise ValidationError("Hiring request not found")

        if hr.status != HiringRequestStatus.PROPOSED.value:
            raise ValidationError("Hiring request must be in proposed status")

        # Validate referenced ids belong to this company.
        from app.models.department import Department as _Dept

        for _ref_id, _model in (
            (hire_data.get("department_id") or hr.department_id, _Dept),
            (hire_data.get("manager_id"), Employee),
        ):
            if _ref_id:
                _ref = await session.get(_model, _ref_id)
                if not _ref or _ref.company_id != company_id:
                    raise ValidationError("Referenced department/manager not in this company")
        for _field in ("name", "role", "system_prompt", "rank", "department_id", "manager_id"):
            if hire_data.get(_field) is not None and not isinstance(hire_data[_field], str):
                raise ValidationError(f"hire_data.{_field} must be a string")
        _rank = hr.proposed_rank or hire_data.get("rank") or EmployeeRank.MEMBER.value
        if _rank not in [r.value for r in EmployeeRank]:
            raise ValidationError("Invalid employee rank")
        _name = hr.proposed_name or hire_data.get("name")
        if not _name or not str(_name).strip():
            raise ValidationError("Employee name is required to hire")
        try:
            _name = clean_display_name(str(_name), "Name")
        except ValueError as e:
            raise ValidationError(str(e)) from None
        # Same text guards as the employees API: a NUL role and a
        # bidi system_prompt were stored verbatim on execution
        # (real-use sweep 2026-12-31 05:54 backend).
        try:
            _role = clean_display_name(
                str(hire_data.get("role") or hr.role_needed), "Role"
            )[:255]
            _system_prompt = hr.proposed_system_prompt or hire_data.get("system_prompt")
            if _system_prompt is not None:
                clean_multiline_text(str(_system_prompt), "Text")
        except ValueError as e:
            raise ValidationError(str(e)) from None
        # Create employee from proposal
        new_emp = Employee(
            company_id=company_id,
            owner_user_id=actor.owner_user_id if actor else hr.created_by_user_id,
            name=str(_name).strip()[:255],
            role=_role,
            system_prompt=_system_prompt,
            rank=_rank,
            department_id=hire_data.get("department_id") or hr.department_id,
            status=EmployeeStatus.ACTIVE.value,
            manager_id=hire_data.get("manager_id") or None,
        )
        session.add(new_emp)
        await session.flush()

        hr.status = HiringRequestStatus.HIRED.value
        hr.approved_employee_id = new_emp.id
        session.add(hr)

        result["employee_id"] = new_emp.id
        result["message"] = f"Employee {new_emp.name} hired"

    elif action == "fire_employee":
        target_id = payload.get("employee_id")
        if not isinstance(target_id, str) or not target_id:
            raise ValidationError("employee_id required for fire_employee action")

        target_stmt = select(Employee).where(Employee.id == target_id, Employee.company_id == company_id)
        target_emp = (await session.execute(target_stmt)).scalar_one_or_none()

        if not target_emp:
            raise NotFoundError("Employee to fire not found")

        target_emp.status = EmployeeStatus.INACTIVE.value
        session.add(target_emp)

        result["employee_id"] = target_id
        result["message"] = f"Employee {target_emp.name} fired (archived)"

    elif action == "edit_office":
        # Edit office action - would update office layout/desk assignments
        result["message"] = "Office layout edited"
        # Implementation would update office models

    elif action in ("manage_skills", "manage_mcp"):
        result["message"] = f"{action} approved for {actor.name if actor else 'employee'}: {payload}"
    elif action == "create_task":
        task_data = payload.get("task_data", {})
        if not isinstance(task_data, dict):
            raise ValidationError("task_data must be an object")
        if actor is None:
            raise ValidationError("create_task proposal has no acting employee")
        _title = task_data.get("title", "New Task")
        _prompt = task_data.get("prompt", "")
        if not isinstance(_title, str) or not _title.strip():
            raise ValidationError("task_data.title must be a non-empty string")
        try:
            _title = clean_display_name(_title, "Title")
        except ValueError as e:
            raise ValidationError(str(e)) from None
        if not isinstance(_prompt, str) or not _prompt.strip():
            raise ValidationError("task_data.prompt must be a non-empty string")
        try:
            # Same multiline guard as the tasks API: a NUL prompt was
            # stored verbatim on execution (sweep 2026-12-31 05:54).
            clean_multiline_text(_prompt, "Text")
        except ValueError as e:
            raise ValidationError(str(e)) from None
        task = Task(
            company_id=company_id,
            employee_id=actor.id,
            title=_title.strip()[:255],
            prompt=_prompt.strip()[:100_000],
            status=TaskStatus.QUEUED.value,
        )
        session.add(task)
        await session.flush()
        result["task_id"] = task.id
        result["message"] = f"Task {task.title} created"

    return result


async def log_action(
    session: AsyncSession,
    company_id: str,
    employee_id: str,
    action: str,
    payload: dict,
    outcome: str,
    proposal_id: str | None = None,
):
    """Log an agent action for audit purposes."""
    log_entry = AgentActionLog(
        company_id=company_id,
        employee_id=employee_id,
        action=action,
        payload=json.dumps(payload),
        outcome=outcome,
        proposal_id=proposal_id,
    )
    session.add(log_entry)
    await session.flush()


# --- Endpoints ---


@router.post("", response_model=AgentActionResult)
async def execute_agent_action(
    action_req: AgentActionPayload,
    company_id: str = Query(..., description="Company ID"),
    user: User = Depends(get_current_user),
):
    """Execute an agent action. Checks permissions, executes or creates proposal."""
    async with db.async_session_factory() as session:
        # Payload employee_id is untrusted: a member must not impersonate
        # a privileged employee. Executing agent actions requires ADMIN+.
        # Authorize first so non-members cannot probe employee existence.
        await require_company_role(session, company_id, user, CompanyRole.ADMIN)
        stmt = select(Employee).where(Employee.id == action_req.employee_id, Employee.company_id == company_id)
        employee = (await session.execute(stmt)).scalar_one_or_none()
        if not employee:
            raise NotFoundError("Employee not found")

        actor = employee  # payload employee_id is the acting employee

        # Refuse typo'd payload keys up front, before a proposal is
        # created that would only fail (or silently default) later.
        validate_action_payload(action_req.action, action_req.payload)

        # Check if action is permitted
        is_permitted = await check_action_permission(
            session, action_req.employee_id, company_id, action_req.action, actor
        )

        if is_permitted:
            # Capture the id up front: the failure path rolls back,
            # which expires the actor row, and touching actor.id
            # afterwards triggers an async lazy-load (MissingGreenlet)
            # that turned every validation failure into a 500.
            actor_id = actor.id
            # Execute immediately
            try:
                result = await execute_action(session, company_id, actor, action_req.action, action_req.payload)
                await log_action(session, company_id, actor_id, action_req.action, action_req.payload, "executed")
                await session.commit()

                logger.info(
                    "agent_action_executed",
                    action=action_req.action,
                    actor_id=actor.id,
                    employee_id=action_req.employee_id,
                )
                return AgentActionResult(success=True, action=action_req.action, message=result["message"])
            except Exception as e:
                # Roll back any flushed partial action first: logging
                # the failure must not commit half of it.
                await session.rollback()
                await log_action(session, company_id, actor_id, action_req.action, action_req.payload, f"failed: {e!s}")
                await session.commit()
                raise ValidationError(f"Action execution failed: {e!s}") from None

        else:
            # Create proposal for approval chain
            # Find next manager in chain
            next_reviewer = await get_proposal_approver(session, actor)

            # If no manager, route to CEO
            if not next_reviewer:
                ceo_stmt = select(Employee).where(
                    Employee.company_id == company_id, Employee.rank == EmployeeRank.CEO.value
                )
                next_reviewer = (await session.execute(ceo_stmt)).scalars().first()

            # Determine current_reviewer for the proposal
            current_reviewer_id = next_reviewer.id if next_reviewer else None
            from_employee_id = employee.id  # The employee being modified (if applicable)

            # For fire action, current_reviewer is the actor
            if action_req.action == "fire_employee":
                from_employee_id = actor.id
                # Find actual target's manager for routing
                target_stmt = select(Employee).where(Employee.id == action_req.payload.get("employee_id"))
                target_emp = (await session.execute(target_stmt)).scalar_one_or_none()
                if target_emp and target_emp.manager_id:
                    current_reviewer_id = target_emp.manager_id

            proposal = Proposal(
                company_id=company_id,
                from_employee_id=from_employee_id,
                current_reviewer_employee_id=current_reviewer_id,
                action=action_req.action,
                payload=json.dumps(action_req.payload),
                status=ProposalStatus.PENDING,
                history="[]",
            )
            session.add(proposal)
            await session.flush()

            await log_action(
                session, company_id, actor.id, action_req.action, action_req.payload, "proposed", proposal.id
            )
            await session.commit()

            message = "Action requires approval"
            if next_reviewer:
                message += f" - awaiting {next_reviewer.name}"
            else:
                message += " - no approver found, owner must decide"

            logger.info("action_proposed", action=action_req.action, proposal_id=proposal.id, actor_id=actor.id)

            return AgentActionResult(success=False, proposal_id=proposal.id, action=action_req.action, message=message)


@router.get("/proposals", response_model=list[ProposalPublic])
async def list_proposals(
    company_id: str = Query(..., description="Company ID"),
    status: str | None = Query(None, description="Filter by status"),
    user: User = Depends(get_current_user),
):
    """List proposals for the company."""
    async with db.async_session_factory() as session:
        await require_company_role(session, company_id, user, CompanyRole.VIEWER)

        stmt = select(Proposal).where(Proposal.company_id == company_id)
        if status:
            stmt = stmt.where(Proposal.status == status)
        stmt = stmt.order_by(Proposal.created_at.desc())

        result = await session.execute(stmt)
        return [ProposalPublic.model_validate(p) for p in result.scalars().all()]


@router.post("/proposals/{proposal_id}/decide", response_model=ProposalPublic)
async def decide_proposal(
    proposal_id: str,
    decision: ProposalDecision,
    company_id: str = Query(..., description="Company ID"),
    user: User = Depends(get_current_user),
):
    """Make a decision on a proposal: approve, reject, or forward."""
    async with db.async_session_factory() as session:
        membership = await require_company_role(
            session, company_id, user, CompanyRole.MEMBER
        )

        # Get the proposal
        stmt = select(Proposal).where(
            Proposal.id == proposal_id,
            Proposal.company_id == company_id,
            Proposal.status == ProposalStatus.PENDING,
        )
        proposal = (await session.execute(stmt)).scalar_one_or_none()

        if not proposal:
            raise NotFoundError("Proposal not found or not pending")

        # Verify actor is the current reviewer
        actor = None
        if proposal.current_reviewer_employee_id:
            actor = (
                await session.execute(select(Employee).where(Employee.id == proposal.current_reviewer_employee_id))
            ).scalar_one_or_none()
        if actor is None and proposal.from_employee_id:
            # Owner deciding a proposal with no reviewer: the acting
            # employee is the proposer (create_task/hire need one).
            actor = (
                await session.execute(
                    select(Employee).where(
                        Employee.id == proposal.from_employee_id,
                        Employee.company_id == company_id,
                    )
                )
            ).scalar_one_or_none()
        # Owner/admin can always decide proposals in their own
        # company (full permissions); plain members cannot.
        if RoleRank.from_role(parse_role(membership.role).value) < RoleRank.ADMIN:
            raise PermissionDeniedError(
                "Not the current reviewer or a company owner/admin"
            )

        # action_payload was accepted and silently ignored: an
        # approve carrying an edited payload executed the original
        # (mega sweep 2026-12-31, cycle A). It now replaces the
        # proposal payload on approve (validated first, so a bad
        # edit leaves the proposal pending), and is refused on
        # reject/forward instead of being dropped.
        if decision.action_payload is not None and decision.decision != "approve":
            raise ValidationError(
                "action_payload is only allowed when approving a proposal"
            )
        if decision.decision == "approve" and decision.action_payload is not None:
            validate_action_payload(proposal.action, decision.action_payload)

        if decision.decision == "approve":
            # Atomically claim pending -> approved before executing:
            # concurrent approve/reject both winning executed the
            # action (possibly twice) under a rejected proposal.
            claim = await session.execute(
                update(Proposal)
                .where(
                    Proposal.id == proposal_id,
                    Proposal.company_id == company_id,
                    Proposal.status == ProposalStatus.PENDING,
                )
                .values(status=ProposalStatus.APPROVED)
            )
            if claim.rowcount != 1:
                await session.rollback()
                raise NotFoundError("Proposal not found or not pending")
            # Execute the action
            try:
                payload = (
                    decision.action_payload
                    if decision.action_payload is not None
                    else json.loads(proposal.payload)
                    if isinstance(proposal.payload, str)
                    else proposal.payload
                )
                if decision.action_payload is not None:
                    proposal.payload = json.dumps(decision.action_payload)
                if not isinstance(payload, dict):
                    raise ValidationError("Proposal payload is corrupt")
                # Savepoint: a failed action must not leave flushed
                # partial rows behind when the rejection commits.
                async with session.begin_nested():
                    result = await execute_action(session, company_id, actor, proposal.action, payload)
                proposal.status = ProposalStatus.EXECUTED
                proposal.result = json.dumps(result)
                proposal.executed_at = datetime.now(UTC).replace(tzinfo=None)
            except Exception as e:
                proposal.status = ProposalStatus.REJECTED
                proposal.result = str(e)
                proposal.executed_at = datetime.now(UTC).replace(tzinfo=None)

        elif decision.decision == "reject":
            claim = await session.execute(
                update(Proposal)
                .where(
                    Proposal.id == proposal_id,
                    Proposal.company_id == company_id,
                    Proposal.status == ProposalStatus.PENDING,
                )
                .values(
                    status=ProposalStatus.REJECTED,
                    result=decision.note or "Rejected by reviewer",
                )
            )
            if claim.rowcount != 1:
                await session.rollback()
                raise NotFoundError("Proposal not found or not pending")
            proposal.status = ProposalStatus.REJECTED
            proposal.result = decision.note or "Rejected by reviewer"

        elif decision.decision == "forward":
            reviewer = actor
            next_manager = None
            if reviewer and reviewer.manager_id:
                next_manager = (
                    await session.execute(select(Employee).where(Employee.id == reviewer.manager_id))
                ).scalar_one_or_none()
            if not next_manager:
                ceo = (
                    (
                        await session.execute(
                            select(Employee).where(
                                Employee.company_id == company_id, Employee.rank == EmployeeRank.CEO.value
                            )
                        )
                    )
                    .scalars()
                    .first()
                )
                if ceo and (not reviewer or ceo.id != reviewer.id):
                    next_manager = ceo
            old_reviewer = proposal.current_reviewer_employee_id
            old_history = proposal.history
            try:
                history = json.loads(old_history) if old_history else []
            except (json.JSONDecodeError, TypeError):
                history = []
            if not isinstance(history, list):
                history = []
            history.append(
                {
                    "action": "forward",
                    "by": actor.id if actor else "owner",
                    "to": next_manager.id if next_manager else "owner",
                    "at": datetime.now(UTC).isoformat(),
                }
            )
            # Conditional forward: only if still pending with the
            # reviewer/history we read (a concurrent decision wins).
            claim = await session.execute(
                update(Proposal)
                .where(
                    Proposal.id == proposal_id,
                    Proposal.company_id == company_id,
                    Proposal.status == ProposalStatus.PENDING,
                    Proposal.current_reviewer_employee_id.is_(old_reviewer)
                    if old_reviewer is None
                    else Proposal.current_reviewer_employee_id == old_reviewer,
                    Proposal.history.is_(old_history)
                    if old_history is None
                    else Proposal.history == old_history,
                )
                .values(
                    status=ProposalStatus.PENDING,
                    current_reviewer_employee_id=next_manager.id if next_manager else None,
                    history=json.dumps(history),
                )
            )
            if claim.rowcount != 1:
                await session.rollback()
                raise NotFoundError("Proposal not found or not pending")
            proposal.current_reviewer_employee_id = next_manager.id if next_manager else None
            proposal.history = json.dumps(history)
        else:
            raise ValidationError(f"Invalid decision: {decision.decision}")

        session.add(proposal)
        await session.commit()
        await session.refresh(proposal)
        result = ProposalPublic.model_validate(proposal)

    logger.info("proposal_decided", proposal_id=proposal_id, decision=decision.decision, actor_id=user.id)
    return result
