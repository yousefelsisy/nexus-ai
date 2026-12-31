import structlog
from fastapi import APIRouter, Depends, Query, status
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
    NotFoundError,
)
from app.models.company import Company
from app.models.department import Department
from app.models.employee import Employee
from app.text_validation import OptionalMultilineText, clean_display_name

logger = structlog.get_logger()

router = APIRouter(prefix="/org", tags=["org"])


# --- Pydantic Models ---


class DepartmentCreate(BaseModel):
    # extra="forbid": a mistyped field name must 422, not be
    # silently ignored while a default takes its place
    # (cycle hunt 2026-12-30 23:33, backend).
    model_config = ConfigDict(protected_namespaces=(), extra="forbid")

    name: str = Field(min_length=1, max_length=255)
    description: OptionalMultilineText = Field(default=None, max_length=5000)
    color: str | None = Field(default=None, max_length=7)
    head_employee_id: str | None = None

    @field_validator("name")
    @classmethod
    def validate_name(cls, v: str) -> str:
        return clean_display_name(v)

    @field_validator("color")
    @classmethod
    def validate_color(cls, v: str | None) -> str | None:
        if v is not None:
            import re as _re

            if not _re.fullmatch(r"#[0-9a-fA-F]{6}", v):
                raise ValueError("Color must be a hex color like #FF5733")
        return v

    @field_validator("head_employee_id", mode="before")
    @classmethod
    def blank_head_is_none(cls, v):
        return None if isinstance(v, str) and not v.strip() else v


class DepartmentUpdate(BaseModel):
    # extra="forbid": a mistyped field name must 422, not be
    # silently ignored while a default takes its place
    # (cycle hunt 2026-12-30 23:33, backend).
    model_config = ConfigDict(protected_namespaces=(), extra="forbid")

    name: str | None = Field(default=None, max_length=255)
    description: OptionalMultilineText = Field(default=None, max_length=5000)
    color: str | None = Field(default=None, max_length=7)
    head_employee_id: str | None = None

    @field_validator("name")
    @classmethod
    def validate_name(cls, v: str | None) -> str | None:
        return clean_display_name(v) if v is not None else v

    @field_validator("color")
    @classmethod
    def validate_color(cls, v: str | None) -> str | None:
        if v is not None:
            import re as _re

            if not _re.fullmatch(r"#[0-9a-fA-F]{6}", v):
                raise ValueError("Color must be a hex color like #FF5733")
        return v

    @field_validator("head_employee_id", mode="before")
    @classmethod
    def blank_head_is_none(cls, v):
        return None if isinstance(v, str) and not v.strip() else v


from datetime import datetime


class DepartmentPublic(BaseModel):
    model_config = ConfigDict(protected_namespaces=(), from_attributes=True)

    id: str
    company_id: str
    name: str = Field(min_length=1, max_length=255)
    description: str | None = Field(default=None, max_length=5000)
    color: str | None = Field(default=None, max_length=7)
    head_employee_id: str | None = None
    created_at: datetime
    updated_at: datetime

    # Rows written before write-side validation existed (e.g. via an
    # approved agent action) must not 500 every department response:
    # drop a non-hex color and truncate an over-long description.
    @field_validator("color", mode="before")
    @classmethod
    def _sanitize_color(cls, v):
        if isinstance(v, str):
            import re as _re

            return v if _re.fullmatch(r"#[0-9a-fA-F]{6}", v) else None
        return v

    @field_validator("description", mode="before")
    @classmethod
    def _truncate_description(cls, v):
        return v[:5000] if isinstance(v, str) else v


class OrgChartNode(BaseModel):
    model_config = ConfigDict(protected_namespaces=())

    id: str
    name: str
    role: str
    rank: str
    department_id: str | None = None
    department_name: str | None = None
    department_color: str | None = None
    is_department_head: bool = False
    children: list["OrgChartNode"] = []


class OrgChartResponse(BaseModel):
    model_config = ConfigDict(protected_namespaces=())

    company_id: str
    company_name: str
    departments: list[DepartmentPublic]
    tree: list[OrgChartNode]


# --- Helper Functions ---


async def get_department_in_company(department_id: str, company_id: str) -> Department | None:
    async with db.async_session_factory() as session:
        stmt = select(Department).where(Department.id == department_id, Department.company_id == company_id)
        result = await session.execute(stmt)
        return result.scalar_one_or_none()


# --- Endpoints ---


@router.post("/departments", response_model=DepartmentPublic, status_code=status.HTTP_201_CREATED)
async def create_department(
    dept_in: DepartmentCreate,
    company_id: str = Query(..., description="Company ID"),
    user: User = Depends(get_current_user),
):
    """Create a department. Requires admin+ role."""
    async with db.async_session_factory() as session:
        await require_company_role(session, company_id, user, CompanyRole.ADMIN)

        # Validate head_employee_id if provided
        if dept_in.head_employee_id:
            stmt = select(Employee).where(Employee.id == dept_in.head_employee_id, Employee.company_id == company_id)
            head = (await session.execute(stmt)).scalar_one_or_none()
            if not head:
                raise NotFoundError("Head employee not found in this company")

        department = Department(
            company_id=company_id,
            name=dept_in.name,
            description=dept_in.description,
            color=dept_in.color,
            head_employee_id=dept_in.head_employee_id,
        )
        session.add(department)
        await session.commit()
        await session.refresh(department)

    logger.info("department_created", department_id=department.id, company_id=company_id, user_id=user.id)
    return DepartmentPublic.model_validate(department)


@router.get("/departments", response_model=list[DepartmentPublic])
async def list_departments(
    company_id: str = Query(..., description="Company ID"),
    user: User = Depends(get_current_user),
):
    """List departments in a company. Requires viewer+ role."""
    async with db.async_session_factory() as session:
        await require_company_role(session, company_id, user, CompanyRole.VIEWER)

        stmt = select(Department).where(Department.company_id == company_id)
        result = await session.execute(stmt)
        departments = result.scalars().all()

    return [DepartmentPublic.model_validate(d) for d in departments]


@router.get("/departments/{department_id}", response_model=DepartmentPublic)
async def get_department(
    department_id: str,
    company_id: str = Query(..., description="Company ID"),
    user: User = Depends(get_current_user),
):
    """Get department by ID. Requires viewer+ role."""
    async with db.async_session_factory() as session:
        await require_company_role(session, company_id, user, CompanyRole.VIEWER)

    department = await get_department_in_company(department_id, company_id)
    if not department:
        raise NotFoundError("Department not found")

    return DepartmentPublic.model_validate(department)


@router.patch("/departments/{department_id}", response_model=DepartmentPublic)
async def update_department(
    department_id: str,
    dept_in: DepartmentUpdate,
    company_id: str = Query(..., description="Company ID"),
    user: User = Depends(get_current_user),
):
    """Update department. Requires admin+ role."""
    async with db.async_session_factory() as session:
        await require_company_role(session, company_id, user, CompanyRole.ADMIN)

        department = await get_department_in_company(department_id, company_id)
        if not department:
            raise NotFoundError("Department not found")

        # Validate head_employee_id if provided
        if dept_in.head_employee_id is not None and dept_in.head_employee_id:
            stmt = select(Employee).where(Employee.id == dept_in.head_employee_id, Employee.company_id == company_id)
            head = (await session.execute(stmt)).scalar_one_or_none()
            if not head:
                raise NotFoundError("Head employee not found in this company")

        _fields = dept_in.model_fields_set
        if dept_in.name is not None:
            department.name = dept_in.name
        if "description" in _fields:
            department.description = dept_in.description
        if "color" in _fields:
            department.color = dept_in.color
        if "head_employee_id" in _fields:
            department.head_employee_id = dept_in.head_employee_id

        session.add(department)
        await session.commit()
        await session.refresh(department)

    logger.info("department_updated", department_id=department.id, user_id=user.id)
    return DepartmentPublic.model_validate(department)


@router.delete("/departments/{department_id}")
async def delete_department(
    department_id: str,
    company_id: str = Query(..., description="Company ID"),
    user: User = Depends(get_current_user),
):
    """Delete department. Requires admin+ role."""
    async with db.async_session_factory() as session:
        await require_company_role(session, company_id, user, CompanyRole.ADMIN)

        department = await get_department_in_company(department_id, company_id)
        if not department:
            raise NotFoundError("Department not found")

        # Detach members/hiring requests, else FK constraint fails.
        from sqlalchemy import delete, update

        from app.models.hiring_request import HiringRequest

        await session.execute(
            update(Employee).where(Employee.department_id == department_id).values(department_id=None)
        )
        await session.execute(
            update(HiringRequest).where(HiringRequest.department_id == department_id).values(department_id=None)
        )
        stmt = delete(Department).where(Department.id == department_id)
        result = await session.execute(stmt)
        if result.rowcount != 1:
            raise NotFoundError("Department not found")
        await session.commit()

    logger.info("department_deleted", department_id=department_id, user_id=user.id)
    return {"message": "Department deleted"}


@router.get("/companies/{company_id}/org-chart", response_model=OrgChartResponse)
async def get_org_chart(
    company_id: str,
    user: User = Depends(get_current_user),
):
    """Get org chart tree for a company. Requires viewer+ role."""
    async with db.async_session_factory() as session:
        await require_company_role(session, company_id, user, CompanyRole.VIEWER)

        company = await session.get(Company, company_id)
        if not company:
            raise NotFoundError("Company not found")

        # Get departments
        dept_stmt = select(Department).where(Department.company_id == company_id)
        dept_result = await session.execute(dept_stmt)
        departments = dept_result.scalars().all()
        dept_map = {d.id: d for d in departments}

        # Get all employees
        emp_stmt = select(Employee).where(Employee.company_id == company_id)
        emp_result = await session.execute(emp_stmt)
        employees = emp_result.scalars().all()
        emp_map = {e.id: e for e in employees}

        # Build tree. Roots are employees with no (in-company)
        # manager; a CEO existing must not hide other roots, and a
        # manager cycle in stored data must not recurse forever or
        # drop the employees in it.
        children_of: dict[str, list[Employee]] = {}
        for e in employees:
            if e.manager_id in emp_map and e.manager_id != e.id:
                children_of.setdefault(e.manager_id, []).append(e)
        rank_order = {"ceo": 0, "department_head": 1, "team_lead": 2, "senior": 3, "member": 4, "intern": 5}
        placed: set[str] = set()

        def build_node(emp: Employee, path: frozenset) -> OrgChartNode:
            placed.add(emp.id)
            dept = dept_map.get(emp.department_id)
            is_head = bool(dept and dept.head_employee_id == emp.id)
            children = [
                build_node(child, path | {emp.id})
                for child in children_of.get(emp.id, [])
                if child.id not in path and child.id not in placed
            ]
            children.sort(key=lambda c: rank_order.get(c.rank, 6))
            return OrgChartNode(
                id=emp.id,
                name=emp.name,
                role=emp.role,
                rank=emp.rank,
                department_id=emp.department_id,
                department_name=dept.name if dept else None,
                department_color=dept.color if dept else None,
                is_department_head=is_head,
                children=children,
            )

        roots = [e for e in employees if e.manager_id is None or e.manager_id not in emp_map]
        roots.sort(key=lambda e: rank_order.get(e.rank, 6))
        tree = [build_node(emp, frozenset()) for emp in roots]
        # Anyone left is inside a manager cycle: surface them as roots.
        for emp in employees:
            if emp.id not in placed:
                tree.append(build_node(emp, frozenset()))
        tree.sort(key=lambda n: rank_order.get(n.rank, 6))

        return OrgChartResponse(
            company_id=company.id,
            company_name=company.name,
            departments=[DepartmentPublic.model_validate(d) for d in departments],
            tree=tree,
        )


# Register recursive model
OrgChartNode.model_rebuild()
