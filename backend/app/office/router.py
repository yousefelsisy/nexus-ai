"""Office API endpoints: layout management, presence, and SSE events."""

import json
import asyncio
import structlog
from datetime import datetime
from typing import List, Optional, Dict

from fastapi import APIRouter, Depends, Request, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict, field_validator

from app import db
from app.db import User
from sqlalchemy import select
from app.auth import get_current_user, get_current_user_from_token
from app.errors import (
    NotFoundError,
    ValidationError,
    ConflictError,
)
from app.models.office_layout import OfficeLayout
from app.models.employee import Employee, EmployeeStatus
from app.models.task import Task, TaskStatus
from app.models.company import Company
from app.models.provider_connection import ProviderConnection
from app.office.layout import (
    OfficeLayoutData,
    RoomItem,
    DeskItem,
    ZoneItem,
    validate_layout_json,
    get_default_starter_layout,
    auto_assign_unassigned_employees,
)
from app.office.presence import (
    PresenceItem,
    CurrentTaskInfo,
    get_presence_status_from_task,
    TASK_STATUS_ARABIC,
    TASK_TO_PRESENCE,
)
from app.office.events import EventPublisher, notify_layout_update, notify_presence_change
from app.collab.permissions import (
    require_company_role,
    accessible_company_ids,
    CompanyRole,
)

logger = structlog.get_logger()

router = APIRouter(prefix="/office", tags=["office"])


class LayoutUpdateBody(BaseModel):
    model_config = ConfigDict(protected_namespaces=())

    layout: str
    version: int


class AssignBody(BaseModel):
    model_config = ConfigDict(protected_namespaces=())

    employee_id: str
    desk_id: Optional[str] = None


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

    employees: List[PresenceItem]
    unassigned_employees: List[dict]


class LayoutWithPresenceResponse(BaseModel):
    model_config = ConfigDict(protected_namespaces=())

    schema_version: int
    layout: str
    version: int
    employees_placement: List[dict]
    unassigned_employees: List[dict]


async def get_or_create_layout(
    session,
    company_id: str,
    owner_user_id: str
) -> OfficeLayout:
    """Get existing layout or create starter layout."""
    stmt = select(OfficeLayout).where(OfficeLayout.company_id == company_id)
    result = await session.execute(stmt)
    layout = result.scalar_one_or_none()

    if not layout:
        layout = OfficeLayout(
            company_id=company_id,
            owner_user_id=owner_user_id,
            layout=get_default_starter_layout(),
        )
        session.add(layout)
        await session.flush()

    return layout


def get_employee_with_desk_info(
    employee: Employee,
    layout_data: OfficeLayoutData,
) -> Optional[str]:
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
            raise ValidationError(str(e))

        # Get all employees in company (accessible companies)
        emp_stmt = select(Employee).where(Employee.company_id == company_id)
        employees = (await session.execute(emp_stmt)).scalars().all()

        # Get active employees for unassigned list
        active_employees = [
            e for e in employees
            if e.status in ("active", "active")
        ]

        # Seat unassigned employees at free desks so the office never
        # renders empty desks with everyone "unassigned" (round-5 defect 1).
        if auto_assign_unassigned_employees(
            layout_data, [e.id for e in active_employees]
        ):
            layout.layout = layout_data.model_dump_json()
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
                        employees_placement.append({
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
                        })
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


def check_employee_assignments(employee_to_desk_count: Dict[str, int]) -> Optional[str]:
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
            raise ValidationError(str(e))

        # Check for duplicate desk assignments (one employee per desk)
        employee_to_desk_count: Dict[str, int] = {}
        for desk in layout_data.desks:
            if desk.employee_id:
                employee_to_desk_count[desk.employee_id] = employee_to_desk_count.get(desk.employee_id, 0) + 1

        dup_error = check_employee_assignments(employee_to_desk_count)
        if dup_error:
            raise ValidationError(dup_error)

        layout = await get_or_create_layout(session, company_id, user.id)

        # Optimistic lock check
        if layout.version != body.version:
            raise ConflictError(
                f"Layout version conflict: expected {body.version}, got {layout.version}"
            )

        # Validate employee assignments belong to company
        if layout_data.desks:
            for desk in layout_data.desks:
                if desk.employee_id:
                    emp_stmt = select(Employee).where(
                        Employee.id == desk.employee_id,
                        Employee.company_id == company_id
                    )
                    emp = (await session.execute(emp_stmt)).scalar_one_or_none()
                    if not emp:
                        raise ValidationError(
                            f"Employee {desk.employee_id} not found in company"
                        )

        layout.layout = body.layout
        layout.schema_version = layout_data.schema_version
        layout.version = layout.version + 1
        session.add(layout)
        await session.commit()
        await session.refresh(layout)

    # Publish SSE event
    await notify_layout_update(company_id, layout.version)

    logger.info("layout_updated", company_id=company_id, user_id=user.id, version=layout.version)
    return LayoutPublic.model_validate(layout)


def build_updated_desks_list(
    layout_data: OfficeLayoutData,
    employee_id: str,
    desk_id: Optional[str],
) -> List[DeskItem]:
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
                    raise ValidationError(
                        f"Desk {desk_id} is already assigned to another employee"
                    )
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

        # Get layout
        layout = await get_or_create_layout(session, company_id, user.id)

        # Validate employee belongs to company
        emp_stmt = select(Employee).where(
            Employee.id == body.employee_id,
            Employee.company_id == company_id
        )
        employee = (await session.execute(emp_stmt)).scalar_one_or_none()
        if not employee:
            raise NotFoundError("Employee not found")

        # Validate layout JSON and check desk exists
        try:
            layout_data = validate_layout_json(layout.layout)
        except ValueError as e:
            raise ValidationError(str(e))

        # Check if desk exists if desk_id provided
        if body.desk_id:
            desk_found = any(d.id == body.desk_id for d in layout_data.desks)
            if not desk_found:
                raise NotFoundError("Desk not found")

        # Build updated desks
        updated_desks = build_updated_desks_list(
            layout_data, body.employee_id, body.desk_id
        )

        # Update layout JSON
        layout_data.desks = updated_desks
        new_desk_ids = {d.id for d in updated_desks if d.employee_id}
        if body.employee_id in new_desk_ids or body.desk_id is None:
            pass  # Assignment valid

        layout.layout = json.dumps(layout_data.model_dump())
        layout.version = layout.version + 1
        session.add(layout)
        await session.commit()
        await session.refresh(layout)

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

        # Get recent task for each employee
        employee_presences = []
        for emp in employees:
            # Find active task
            task_stmt = select(Task).where(
                Task.employee_id == emp.id,
                Task.company_id == company_id
            ).order_by(Task.updated_at.desc())

            tasks = (await session.execute(task_stmt)).scalars().all()
            active_task = None
            task_status = None
            for t in tasks:
                if t.status not in ("completed", "failed", "cancelled"):
                    active_task = t
                    task_status = t.status
                    break

            if task_status is None and emp.status not in ("archived", "inactive"):
                presence_status, status_text = "idle", "متاح"
            else:
                presence_status, status_text = get_presence_status_from_task(
                    task_status or TaskStatus.DRAFT.value, emp.status
                )

            current_task_info = None
            if active_task and task_status not in ("idle", "completed", "failed", "cancelled"):
                current_task_info = CurrentTaskInfo(
                    id=active_task.id,
                    title=active_task.title,
                    status=active_task.status,
                )

            employee_presences.append(PresenceItem(
                employee_id=emp.id,
                name=emp.name,
                title=emp.role,
                status=presence_status,
                status_text=status_text,
                current_task=current_task_info,
                model_name=emp.provider_model_id if emp.provider_model_id else None,
            ))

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

        # Get model names for employees
        for emp in employees:
            for p in employee_presences:
                if p.employee_id == emp.id:
                    p.model_name = emp.provider_model_id if emp.provider_model_id else None

    return PresenceResponse(
        employees=employee_presences,
        unassigned_employees=unassigned,
    )


# Valid presence status values
PresenceStatusValues: Dict[str, str] = {
    "working": "working",
    "waiting_approval": "waiting_approval",
    "waiting_input": "waiting_input",
    "blocked": "blocked",
    "idle": "idle",
    "paused": "paused",
}


async def build_presence_snapshot(company_id: str, user: User) -> dict:
    """Build presence snapshot data for SSE initial event."""
    async with db.async_session_factory() as session:
        from sqlalchemy import select

        emp_stmt = select(Employee).where(Employee.company_id == company_id)
        employees = (await session.execute(emp_stmt)).scalars().all()

        presence_data = []
        for emp in employees:
            task_stmt = select(Task).where(
                Task.employee_id == emp.id,
                Task.company_id == company_id
            ).order_by(Task.updated_at.desc())
            tasks = (await session.execute(task_stmt)).scalars().all()
            active_task = None
            task_status = None
            for t in tasks:
                if t.status not in ("completed", "failed", "cancelled"):
                    active_task = t
                    task_status = t.status
                    break

            if task_status is None and emp.status not in ("archived", "inactive"):
                presence_status, status_text = "idle", "متاح"
            else:
                presence_status, status_text = get_presence_status_from_task(
                    task_status or TaskStatus.DRAFT.value, emp.status
                )

            current_task = None
            if active_task and task_status not in ("idle", "completed", "failed", "cancelled"):
                current_task = {
                    "id": active_task.id,
                    "title": active_task.title,
                    "status": active_task.status,
                }

            presence_data.append({
                "employee_id": emp.id,
                "name": emp.name,
                "title": emp.role,
                "status": presence_status,
                "status_text": status_text,
                "current_task": current_task,
                "model_name": emp.provider_model_id if emp.provider_model_id else None,
            })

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
                    layout_data = validate_layout_json(layout.layout)
                except ValueError:
                    layout_data = OfficeLayoutData()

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
                "timestamp": datetime.utcnow().isoformat() + "Z",
            }
            yield f"data: {json.dumps(data)}\n\n"

            # Poll for layout/presence changes and emit on change
            last_version = layout.version
            last_presence = json.dumps(presence_data, sort_keys=True, default=str)
            heartbeat_counter = 0

            while True:
                await asyncio.sleep(0.5)
                heartbeat_counter += 1
                if await request.is_disconnected():
                    break

                # Presence diff (real task state) every ~2s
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
                            "timestamp": datetime.utcnow().isoformat() + "Z",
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
                            "timestamp": datetime.utcnow().isoformat() + "Z",
                        }
                        yield f"data: {json.dumps(event)}\n\n"

                # Heartbeat every 15 seconds (30 iterations at 0.5s each)
                if heartbeat_counter >= 30:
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
        }
    )