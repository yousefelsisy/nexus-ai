import structlog
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, ConfigDict, field_validator
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app import db
from app.db import User
from app.auth import get_current_user
from app.errors import (
    ErrorCodes,
    NotFoundError,
    ValidationError,
    PermissionDeniedError,
    error_response,
)
from app.models.company import Company
from app.models.department import Department
from app.models.employee import Employee
from app.collab.permissions import (
    require_company_role,
    accessible_company_ids,
    can_manage_employees,
    get_user_role_in_company,
    CompanyRole,
)

logger = structlog.get_logger()

router = APIRouter(prefix="/org", tags=["org"])


# --- Pydantic Models ---

class DepartmentCreate(BaseModel):
    model_config = ConfigDict(protected_namespaces=())

    name: str
    description: Optional[str] = None
    color: Optional[str] = None
    head_employee_id: Optional[str] = None

    @field_validator("name")
    @classmethod
    def validate_name(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("Name cannot be empty")
        return v.strip()

    @field_validator("color")
    @classmethod
    def validate_color(cls, v: Optional[str]) -> Optional[str]:
        if v is not None:
            if not v.startswith("#") or len(v) != 7:
                raise ValueError("Color must be a hex color like #FF5733")
        return v


class DepartmentUpdate(BaseModel):
    model_config = ConfigDict(protected_namespaces=())

    name: Optional[str] = None
    description: Optional[str] = None
    color: Optional[str] = None
    head_employee_id: Optional[str] = None

    @field_validator("name")
    @classmethod
    def validate_name(cls, v: Optional[str]) -> Optional[str]:
        if v is not None and not v.strip():
            raise ValueError("Name cannot be empty")
        return v.strip() if v else v

    @field_validator("color")
    @classmethod
    def validate_color(cls, v: Optional[str]) -> Optional[str]:
        if v is not None:
            if not v.startswith("#") or len(v) != 7:
                raise ValueError("Color must be a hex color like #FF5733")
        return v


from datetime import datetime


class DepartmentPublic(BaseModel):
    model_config = ConfigDict(protected_namespaces=(), from_attributes=True)

    id: str
    company_id: str
    name: str
    description: Optional[str] = None
    color: Optional[str] = None
    head_employee_id: Optional[str] = None
    created_at: datetime
    updated_at: datetime


class OrgChartNode(BaseModel):
    model_config = ConfigDict(protected_namespaces=())

    id: str
    name: str
    role: str
    rank: str
    department_id: Optional[str] = None
    department_name: Optional[str] = None
    department_color: Optional[str] = None
    is_department_head: bool = False
    children: List["OrgChartNode"] = []


class OrgChartResponse(BaseModel):
    model_config = ConfigDict(protected_namespaces=())

    company_id: str
    company_name: str
    departments: List[DepartmentPublic]
    tree: List[OrgChartNode]


# --- Helper Functions ---

async def get_department_in_company(
    department_id: str, company_id: str
) -> Optional[Department]:
    async with db.async_session_factory() as session:
        stmt = select(Department).where(
            Department.id == department_id,
            Department.company_id == company_id
        )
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
            stmt = select(Employee).where(
                Employee.id == dept_in.head_employee_id,
                Employee.company_id == company_id
            )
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


@router.get("/departments", response_model=List[DepartmentPublic])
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
        if dept_in.head_employee_id is not None:
            if dept_in.head_employee_id:
                stmt = select(Employee).where(
                    Employee.id == dept_in.head_employee_id,
                    Employee.company_id == company_id
                )
                head = (await session.execute(stmt)).scalar_one_or_none()
                if not head:
                    raise NotFoundError("Head employee not found in this company")

        if dept_in.name is not None:
            department.name = dept_in.name
        if dept_in.description is not None:
            department.description = dept_in.description
        if dept_in.color is not None:
            department.color = dept_in.color
        if dept_in.head_employee_id is not None:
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

        from sqlalchemy import delete
        stmt = delete(Department).where(Department.id == department_id)
        await session.execute(stmt)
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

        # Build tree: start with CEO (rank=ceo) or employees with no manager
        root_employees = [e for e in employees if e.manager_id is None or e.manager_id not in emp_map]

        # If there's a CEO, use them as root
        ceos = [e for e in employees if e.rank == "ceo"]
        if ceos:
            root_employees = ceos

        def build_node(emp: Employee) -> OrgChartNode:
            dept = dept_map.get(emp.department_id)
            is_head = bool(dept and dept.head_employee_id == emp.id)
            children = [build_node(child) for child in employees if child.manager_id == emp.id]
            # Sort children by rank hierarchy
            rank_order = {"ceo": 0, "department_head": 1, "team_lead": 2, "senior": 3, "member": 4, "intern": 5}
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

        tree = [build_node(emp) for emp in root_employees]
        rank_order = {"ceo": 0, "department_head": 1, "team_lead": 2, "senior": 3, "member": 4, "intern": 5}
        tree.sort(key=lambda n: rank_order.get(n.rank, 6))

        return OrgChartResponse(
            company_id=company.id,
            company_name=company.name,
            departments=[DepartmentPublic.model_validate(d) for d in departments],
            tree=tree,
        )


# Register recursive model
OrgChartNode.model_rebuild()