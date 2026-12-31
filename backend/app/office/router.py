"""Office API endpoints: layout management, presence, and SSE events."""

import asyncio
import json
from datetime import UTC, datetime

import structlog
from fastapi import APIRouter, Depends, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict, Field, StrictInt
from sqlalchemy import select, update

from app import db
from app.auth import get_current_user, get_current_user_from_token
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
from app.models.approval_request import ApprovalRequest
from app.models.employee import Employee
from app.models.office_layout import OfficeLayout
from app.models.task import Task, TaskStatus
from app.office.events import EventPublisher, notify_layout_update, notify_presence_change
from app.office.layout import (
    DeskItem,
    OfficeLayoutData,
    auto_assign_unassigned_employees,
    get_default_starter_layout,
    validate_layout_json,
)
from app.office.presence import (
    CurrentTaskInfo,
    PresenceItem,
    get_presence_status_from_task,
)

logger = structlog.get_logger()

router = APIRouter(prefix="/office", tags=["office"])


class LayoutUpdateBody(BaseModel):
    # extra="forbid": a mistyped field name must 422, not be
    # silently ignored while a default takes its place
    # (cycle hunt 2026-12-30 23:33, backend).
    model_config = ConfigDict(protected_namespaces=(), extra="forbid")

    layout: str = Field(max_length=2_000_000)
    version: StrictInt = Field(ge=0, le=1_000_000_000)


class AssignBody(BaseModel):
    # extra="forbid": a mistyped field (seat_id for desk_id) used to be
    # silently ignored, so desk_id defaulted to None and the employee
    # was unassigned instead of the request being rejected
    # (cycle hunt 2026-12-30 22:56).
    model_config = ConfigDict(protected_namespaces=(), extra="forbid")

    employee_id: str
    desk_id: str | None = None


class LayoutPublic(BaseModel):
    model_config = ConfigDict(protected_namespaces=(), from_attributes=True)

    id: str
    company_id: str
    schema_version: int
    layout: str
    version: int
    created_at: datetime
    updated_at: datetime


class PresenceResponse(BaseModel):
    model_config = ConfigDict(protected_namespaces=())

    employees: list[PresenceItem]
    unassigned_employees: list[dict]
    # Single source for strip/dashboard counters: pending_approvals is the
    # exact pending ApprovalRequest count the dashboard card shows.
    summary: dict = {}


class LayoutWithPresenceResponse(BaseModel):
    model_config = ConfigDict(protected_namespaces=())

    schema_version: int
    layout: str
    version: int
    employees_placement: list[dict]
    unassigned_employees: list[dict]


async def get_or_create_layout(session, company_id: str, owner_user_id: str) -> OfficeLayout:
    """Get existing layout or create starter layout.

    In an archived (frozen) company a read must not write: when no
    layout row exists yet, return a transient starter layout that
    is never added to the session (mega sweep 2026-12-31, cycle D).
    Callers check ``_nexus_transient`` before committing changes.
    """
    stmt = select(OfficeLayout).where(OfficeLayout.company_id == company_id)
    result = await session.execute(stmt)
    layout = result.scalar_one_or_none()

    if not layout:
        from app.archived_guard import company_is_archived

        layout = OfficeLayout(
            company_id=company_id,
            owner_user_id=owner_user_id,
            schema_version=validate_layout_json(get_default_starter_layout()).schema_version,
            layout=get_default_starter_layout(),
        )
        if await company_is_archived(session, company_id):
            import uuid as _uuid

            now = datetime.now(UTC).replace(tzinfo=None)
            layout.id = str(_uuid.uuid4())
            layout.version = 1
            layout.created_at = now
            layout.updated_at = now
            layout._nexus_transient = True
            return layout
        session.add(layout)
        await session.flush()

    return layout


def get_employee_with_desk_info(
    employee: Employee,
    layout_data: OfficeLayoutData,
) -> str | None:
    """Find the desk ID assigned to an employee."""
    for desk in layout_data.desks:
        if desk.employee_id == employee.id:
            return desk.id
    return None


@router.get("/{company_id}", response_model=LayoutPublic)
async def get_office_layout(
    company_id: str,
    user: User = Depends(get_current_user),
):
    """Get office layout for a company. Auto-creates starter layout if none exists. Requires viewer+."""
    async with db.async_session_factory() as session:
        await require_company_role(session, company_id, user, CompanyRole.VIEWER)
        layout = await get_or_create_layout(session, company_id, user.id)
        if not getattr(layout, "_nexus_transient", False):
            session.add(layout)
            await session.commit()
            await session.refresh(layout)

    return LayoutPublic.model_validate(layout)


@router.get("/{company_id}/with-presence", response_model=LayoutWithPresenceResponse)
async def get_office_layout_with_presence(
    company_id: str,
    user: User = Depends(get_current_user),
):
    """Get office layout with employee placement and unassigned employees list. Requires viewer+."""
    async with db.async_session_factory() as session:
        await require_company_role(session, company_id, user, CompanyRole.VIEWER)

        # Get or create layout
        layout = await get_or_create_layout(session, company_id, user.id)

        # Validate layout JSON
        try:
            layout_data = validate_layout_json(layout.layout)
        except ValueError as e:
            raise ValidationError(str(e)) from None

        # Get all employees in company (accessible companies)
        emp_stmt = select(Employee).where(Employee.company_id == company_id)
        employees = (await session.execute(emp_stmt)).scalars().all()

        # Get active employees for unassigned list
        active_employees = [e for e in employees if e.status in ("active", "active")]

        # Seat unassigned employees at free desks so the office never
        # renders empty desks with everyone "unassigned" (round-5 defect 1).
        if auto_assign_unassigned_employees(layout_data, [e.id for e in active_employees]):
            layout.layout = layout_data.model_dump_json()
            # Frozen company: show the seating, never persist it.
            from app.archived_guard import company_is_archived

            if not getattr(layout, "_nexus_transient", False) and not await company_is_archived(
                session, company_id
            ):
                layout.version = (layout.version or 1) + 1
                session.add(layout)
                await session.commit()
                await session.refresh(layout)

        # Get employees with desks
        employees_placement = []
        for desk in layout_data.desks:
            if desk.employee_id:
                for emp in employees:
                    if emp.id == desk.employee_id:
                        employees_placement.append(
                            {
                                "employee_id": emp.id,
                                "desk_id": desk.id,
                                "name": emp.name,
                                "role": emp.role,
                                "desk_position": {
                                    "x": desk.x,
                                    "y": desk.y,
                                    "w": desk.w,
                                    "h": desk.h,
                                },
                            }
                        )
                        break

        # Get unassigned employees
        unassigned = [
            {
                "employee_id": emp.id,
                "name": emp.name,
                "role": emp.role,
            }
            for emp in active_employees
            if get_employee_with_desk_info(emp, layout_data) is None
        ]

    return LayoutWithPresenceResponse(
        schema_version=layout_data.schema_version,
        layout=layout.layout,
        version=layout.version,
        employees_placement=employees_placement,
        unassigned_employees=unassigned,
    )


def check_employee_assignments(employee_to_desk_count: dict[str, int]) -> str | None:
    """Check that no employee is assigned to multiple desks."""
    for emp_id, count in employee_to_desk_count.items():
        if count > 1:
            return f"Employee {emp_id} is assigned to multiple desks"
    return None


@router.put("/{company_id}", response_model=LayoutPublic)
async def update_layout(
    company_id: str,
    body: LayoutUpdateBody,
    user: User = Depends(get_current_user),
):
    """Update office layout. Validates layout JSON and optimistic lock on version. Requires member+."""
    async with db.async_session_factory() as session:
        await require_company_role(session, company_id, user, CompanyRole.MEMBER)

        # Validate layout JSON
        try:
            layout_data = validate_layout_json(body.layout)
        except ValueError as e:
            raise ValidationError(str(e)) from None

        # A desk pointing at a room that is not in the layout was
        # stored as an orphan: it renders nowhere yet keeps its
        # employee assignment (mega sweep 2026-12-31, cycle E).
        # Enforced on save only, so a legacy layout that already
        # has one still loads and can be fixed by the next save.
        _room_ids = {room.id for room in layout_data.rooms}
        for desk in layout_data.desks:
            if desk.room_id is not None and desk.room_id not in _room_ids:
                raise ValidationError(
                    f"Desk {desk.id} references unknown room {desk.room_id}"
                )

        # Check for duplicate desk assignments (one employee per desk)
        employee_to_desk_count: dict[str, int] = {}
        for desk in layout_data.desks:
            if desk.employee_id:
                employee_to_desk_count[desk.employee_id] = employee_to_desk_count.get(desk.employee_id, 0) + 1

        dup_error = check_employee_assignments(employee_to_desk_count)
        if dup_error:
            raise ValidationError(dup_error)

        layout = await get_or_create_layout(session, company_id, user.id)

        # Optimistic lock check
        if layout.version != body.version:
            raise ConflictError(f"Layout version conflict: expected {body.version}, got {layout.version}")

        # Validate employee assignments belong to company. Desk
        # assignments were checked; a detected room's head_employee_id
        # was not, so a bogus/cross-company head was stored and echoed
        # to every viewer (sweep 2026-12-31 03:54 backend).
        _referenced_employee_ids = {
            desk.employee_id for desk in layout_data.desks if desk.employee_id
        } | {
            room.head_employee_id
            for room in layout_data.detected_rooms
            if room.head_employee_id
        }
        for employee_id in _referenced_employee_ids:
            emp_stmt = select(Employee).where(
                Employee.id == employee_id, Employee.company_id == company_id
            )
            emp = (await session.execute(emp_stmt)).scalar_one_or_none()
            if not emp:
                raise ValidationError(f"Employee {employee_id} not found in company")

        # Atomic optimistic lock: the version predicate is part of the UPDATE,
        # so concurrent saves with the same version cannot both succeed
        # (a read-check-then-write sequence races under parallel requests).
        result = await session.execute(
            update(OfficeLayout)
            .where(OfficeLayout.id == layout.id, OfficeLayout.version == body.version)
            .values(
                # Store the validated model, not the raw request string:
                # unknown keys (arbitrary JSON smuggled into the layout,
                # e.g. decor rotation/scale) must not persist and be
                # echoed back to every viewer. The assign endpoint
                # already stores model_dump() the same way.
                layout=json.dumps(layout_data.model_dump()),
                schema_version=layout_data.schema_version,
                version=body.version + 1,
            )
        )
        if result.rowcount == 0:
            await session.rollback()
            raise ConflictError(f"Layout version conflict: expected {body.version}, layout changed concurrently")
        await session.commit()
        await session.refresh(layout)

    # Publish SSE event
    await notify_layout_update(company_id, layout.version)

    logger.info("layout_updated", company_id=company_id, user_id=user.id, version=layout.version)
    return LayoutPublic.model_validate(layout)


def build_updated_desks_list(
    layout_data: OfficeLayoutData,
    employee_id: str,
    desk_id: str | None,
) -> list[DeskItem]:
    """Build updated desks list after assigning/unassigning employee."""
    updated_desks = []

    if desk_id is None:
        # Unassign: remove employee assignment from all desks
        for desk in layout_data.desks:
            desk_dict = desk.model_dump()
            if desk.employee_id == employee_id:
                desk_dict["employee_id"] = None
            updated_desks.append(desk_dict)
    else:
        # Assign: find the desk and assign
        for desk in layout_data.desks:
            desk_dict = desk.model_dump()
            if desk.id == desk_id:
                # Check if employee already assigned to another desk
                if desk.employee_id and desk.employee_id != employee_id:
                    raise ValidationError(f"Desk {desk_id} is already assigned to another employee")
                desk_dict["employee_id"] = employee_id
            elif desk.employee_id == employee_id:
                # Remove assignment from other desk
                desk_dict["employee_id"] = None
            updated_desks.append(desk_dict)

    return [DeskItem(**d) for d in updated_desks]


@router.post("/{company_id}/assign", response_model=dict)
async def assign_employee_to_desk(
    company_id: str,
    body: AssignBody,
    user: User = Depends(get_current_user),
):
    """Assign or unassign an employee to/from a desk. Requires member+."""
    async with db.async_session_factory() as session:
        await require_company_role(session, company_id, user, CompanyRole.MEMBER)

        # Validate employee belongs to company
        emp_stmt = select(Employee).where(Employee.id == body.employee_id, Employee.company_id == company_id)
        employee = (await session.execute(emp_stmt)).scalar_one_or_none()
        if not employee:
            raise NotFoundError("Employee not found")
        # Seating an inactive/archived employee occupied a desk
        # (blocking auto-seating) for someone who cannot work;
        # unassigning them stays allowed (mega sweep 2026-12-31,
        # cycle F).
        if body.desk_id and employee.status in ("inactive", "archived"):
            raise ConflictError(
                f"Employee is {employee.status}; reactivate them before assigning a desk"
            )

        # Read-modify-write with an atomic version predicate; retry on a
        # concurrent layout change instead of silently overwriting it.
        layout = None
        for _attempt in range(3):
            layout = await get_or_create_layout(session, company_id, user.id)
            read_version = layout.version

            # Validate layout JSON and check desk exists
            try:
                layout_data = validate_layout_json(layout.layout)
            except ValueError as e:
                raise ValidationError(str(e)) from None

            if body.desk_id and not any(d.id == body.desk_id for d in layout_data.desks):
                raise NotFoundError("Desk not found")

            layout_data.desks = build_updated_desks_list(layout_data, body.employee_id, body.desk_id)
            result = await session.execute(
                update(OfficeLayout)
                .where(OfficeLayout.id == layout.id, OfficeLayout.version == read_version)
                .values(layout=json.dumps(layout_data.model_dump()), version=read_version + 1)
            )
            if result.rowcount == 1:
                await session.commit()
                await session.refresh(layout)
                break
            await session.rollback()
            session.expire_all()
        else:
            raise ConflictError("Layout changed concurrently; retry the assignment")

    # Publish events
    await notify_layout_update(company_id, layout.version)
    await notify_presence_change(company_id, body.employee_id)

    logger.info("employee_assigned", company_id=company_id, employee_id=body.employee_id, desk_id=body.desk_id)
    return {"success": True, "employee_id": body.employee_id, "desk_id": body.desk_id}


@router.get("/{company_id}/presence", response_model=PresenceResponse)
async def get_office_presence(
    company_id: str,
    user: User = Depends(get_current_user),
):
    """Get presence info for all employees in a company. Requires viewer+."""
    async with db.async_session_factory() as session:
        await require_company_role(session, company_id, user, CompanyRole.VIEWER)

        # Get all employees in company
        emp_stmt = select(Employee).where(Employee.company_id == company_id)
        employees = (await session.execute(emp_stmt)).scalars().all()

        # Get layout to find current desk assignments
        layout = await get_or_create_layout(session, company_id, user.id)
        try:
            layout_data = validate_layout_json(layout.layout)
        except ValueError:
            layout_data = OfficeLayoutData()

        pending_tasks, pending_count = await pending_approval_task_ids(session, company_id)
        # Newest non-terminal task per employee, one query for the company
        active_tasks = await _active_tasks_by_employee(session, company_id)
        employee_presences = []
        for emp in employees:
            active_task = active_tasks.get(emp.id)
            task_status = active_task.status if active_task else None

            if task_status is None and emp.status not in ("archived", "inactive"):
                presence_status, status_text = "idle", "Available"
            else:
                presence_status, status_text = get_presence_status_from_task(
                    task_status or TaskStatus.DRAFT.value, emp.status
                )
                if presence_status == "waiting_approval" and (not active_task or active_task.id not in pending_tasks):
                    # Stale task state with no pending approval record: the
                    # dashboard counts approvals, so presence must not claim
                    # "waiting on you" either (single source of truth).
                    presence_status, status_text = "idle", "Available"

            current_task_info = None
            if active_task and task_status not in ("idle", "completed", "failed", "cancelled"):
                current_task_info = CurrentTaskInfo(
                    id=active_task.id,
                    title=active_task.title,
                    status=active_task.status,
                )

            employee_presences.append(
                PresenceItem(
                    employee_id=emp.id,
                    name=emp.name,
                    title=emp.role,
                    status=presence_status,
                    status_text=status_text,
                    current_task=current_task_info,
                    model_name=emp.provider_model_id if emp.provider_model_id else None,
                )
            )

        # Get unassigned employees
        assigned_emp_ids = set()
        for desk in layout_data.desks:
            if desk.employee_id:
                assigned_emp_ids.add(desk.employee_id)

        unassigned = [
            {
                "employee_id": emp.id,
                "name": emp.name,
                "role": emp.role,
            }
            for emp in employees
            if emp.id not in assigned_emp_ids
        ]


    return PresenceResponse(
        employees=employee_presences,
        unassigned_employees=unassigned,
        summary={
            "pending_approvals": pending_count,
            "waiting_approval_employees": sum(1 for e in employee_presences if e.status == "waiting_approval"),
            "working": sum(1 for e in employee_presences if e.status == "working"),
        },
    )


# Valid presence status values
PresenceStatusValues: dict[str, str] = {
    "working": "working",
    "waiting_approval": "waiting_approval",
    "waiting_input": "waiting_input",
    "blocked": "blocked",
    "idle": "idle",
    "paused": "paused",
}


# Presence priority: a running task must not be masked by a newer
# draft/queued task (the employee is working, whatever was created
# last). Waiting states outrank queued/draft for the same reason:
# "waiting on you" is the actionable signal.
_PRESENCE_TASK_RANK = {
    "running": 0,
    "waiting_for_approval": 1,
    "waiting_for_input": 2,
    "blocked": 3,
    "queued": 4,
    "draft": 5,
}


async def _active_tasks_by_employee(session, company_id: str) -> dict:
    """employee_id -> presence-defining non-terminal Task, in ONE query.

    Highest-priority status wins (see _PRESENCE_TASK_RANK); ties go to
    the most recently updated task.
    """
    stmt = (
        select(Task)
        .where(
            Task.company_id == company_id,
            Task.employee_id.is_not(None),
            Task.status.in_(list(_PRESENCE_TASK_RANK)),
        )
        .order_by(Task.updated_at.desc())
    )
    active: dict = {}
    for task in (await session.execute(stmt)).scalars().all():
        current = active.get(task.employee_id)
        if current is None or _PRESENCE_TASK_RANK[task.status] < _PRESENCE_TASK_RANK[
            current.status
        ]:
            active[task.employee_id] = task
    return active

async def pending_approval_task_ids(session, company_id: str) -> tuple[set[str], int]:
    rows = (await session.execute(
        select(ApprovalRequest.task_id).where(
            ApprovalRequest.company_id == company_id,
            ApprovalRequest.status == "pending",
        )
    )).scalars().all()
    return {r for r in rows if r}, len(rows)


async def build_presence_snapshot(company_id: str, user: User) -> dict:
    """Build presence snapshot data for SSE initial event."""
    async with db.async_session_factory() as session:
        from sqlalchemy import select

        emp_stmt = select(Employee).where(Employee.company_id == company_id)
        employees = (await session.execute(emp_stmt)).scalars().all()

        pending_tasks, _pending_count = await pending_approval_task_ids(session, company_id)
        active_tasks = await _active_tasks_by_employee(session, company_id)
        presence_data = []
        for emp in employees:
            active_task = active_tasks.get(emp.id)
            task_status = active_task.status if active_task else None

            if task_status is None and emp.status not in ("archived", "inactive"):
                presence_status, status_text = "idle", "Available"
            else:
                presence_status, status_text = get_presence_status_from_task(
                    task_status or TaskStatus.DRAFT.value, emp.status
                )
                if presence_status == "waiting_approval" and (not active_task or active_task.id not in pending_tasks):
                    # Stale task state with no pending approval record: the
                    # dashboard counts approvals, so presence must not claim
                    # "waiting on you" either (single source of truth).
                    presence_status, status_text = "idle", "Available"

            current_task = None
            if active_task and task_status not in ("idle", "completed", "failed", "cancelled"):
                current_task = {
                    "id": active_task.id,
                    "title": active_task.title,
                    "status": active_task.status,
                }

            presence_data.append(
                {
                    "employee_id": emp.id,
                    "name": emp.name,
                    "title": emp.role,
                    "status": presence_status,
                    "status_text": status_text,
                    "current_task": current_task,
                    "model_name": emp.provider_model_id if emp.provider_model_id else None,
                }
            )

        return presence_data


@router.get("/{company_id}/events")
async def office_events(
    company_id: str,
    request: Request,
    user: User = Depends(get_current_user_from_token),
):
    """SSE endpoint for office events (layout updates, presence changes).

    Supports both Authorization header and ?token= query parameter
    since EventSource cannot set headers.
    """
    # First verify user has viewer+ access to the company
    async with db.async_session_factory() as session:
        await require_company_role(session, company_id, user, CompanyRole.VIEWER)

    async def event_generator():
        pub = await EventPublisher.get_instance()

        # Create a unique queue for this client
        queue = pub.subscribe("layout_updated")

        try:
            # Get initial state
            async with db.async_session_factory() as session:
                # Get layout
                layout = await get_or_create_layout(session, company_id, user.id)
                try:
                    validate_layout_json(layout.layout)
                except ValueError:
                    OfficeLayoutData()

                # Build presence snapshot
                presence_data = await build_presence_snapshot(company_id, user)

            # Send the initial presence snapshot
            data = {
                "type": "presence_snapshot",
                "data": {
                    "company_id": company_id,
                    "employees": presence_data,
                    "version": layout.version,
                    "layout": json.loads(layout.layout),
                },
                "timestamp": datetime.now(UTC).isoformat().replace("+00:00", "Z"),
            }
            yield f"data: {json.dumps(data)}\n\n"

            # Poll for layout/presence changes and emit on change
            last_version = layout.version
            last_presence = json.dumps(presence_data, sort_keys=True, default=str)
            heartbeat_counter = 0

            while True:
                # 1s tick, presence every 4s, layout check each tick.
                # The old 0.5s tick ran a DB query twice a second per
                # connected client; with several devices that alone
                # could saturate the connection pool and queue pages.
                await asyncio.sleep(1.0)
                heartbeat_counter += 1
                if await request.is_disconnected():
                    break

                # Presence diff (real task state) every ~4s
                if heartbeat_counter % 4 == 0:
                    current_presence = await build_presence_snapshot(company_id, user)
                    encoded = json.dumps(current_presence, sort_keys=True, default=str)
                    if encoded != last_presence:
                        last_presence = encoded
                        event = {
                            "type": "presence_changed",
                            "data": {
                                "company_id": company_id,
                                "employees": current_presence,
                            },
                            "timestamp": datetime.now(UTC).isoformat().replace("+00:00", "Z"),
                        }
                        yield f"data: {json.dumps(event)}\n\n"

                # Check for layout changes
                async with db.async_session_factory() as session:
                    from sqlalchemy import select

                    stmt = select(OfficeLayout).where(OfficeLayout.company_id == company_id)
                    current_layout = (await session.execute(stmt)).scalar_one_or_none()
                    if current_layout and current_layout.version != last_version:
                        last_version = current_layout.version
                        event = {
                            "type": "layout_updated",
                            "data": {
                                "company_id": company_id,
                                "version": current_layout.version,
                                "layout": json.loads(current_layout.layout),
                            },
                            "timestamp": datetime.now(UTC).isoformat().replace("+00:00", "Z"),
                        }
                        yield f"data: {json.dumps(event)}\n\n"

                # Heartbeat every 15 seconds (15 iterations at 1s each)
                if heartbeat_counter >= 15:
                    heartbeat_counter = 0
                    yield ": heartbeat\n\n"

        except asyncio.CancelledError:
            pass
        finally:
            pub.unsubscribe("layout_updated", queue)

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
        },
    )
