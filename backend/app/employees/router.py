import structlog
from datetime import datetime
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
from app.models.employee import Employee, EmployeeStatus, EmployeeRank, EmployeeTaskScope
from app.models.company import Company
from app.collab.permissions import (
    require_company_role,
    accessible_company_ids,
    can_manage_employees,
    get_user_role_in_company,
    CompanyRole,
)

logger = structlog.get_logger()

router = APIRouter(prefix="/employees", tags=["employees"])


# --- Pydantic Models ---

class EmployeeCreate(BaseModel):
    model_config = ConfigDict(protected_namespaces=())

    name: str
    role: str
    system_prompt: Optional[str] = None
    provider_connection_id: Optional[str] = None
    provider_model_id: Optional[str] = None
    per_task_cap_usd: Optional[float] = None
    # New fields
    department_id: Optional[str] = None
    rank: str = EmployeeRank.MEMBER.value
    manager_id: Optional[str] = None
    memory_scopes: Optional[List[str]] = None
    task_scope: str = EmployeeTaskScope.OWN.value
    assigner_id: Optional[str] = None
    action_permissions: Optional[dict] = None

    @field_validator("name")
    @classmethod
    def validate_name(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("Name cannot be empty")
        return v.strip()

    @field_validator("role")
    @classmethod
    def validate_role(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("Role cannot be empty")
        return v.strip()

    @field_validator("rank")
    @classmethod
    def validate_rank(cls, v: str) -> str:
        valid_ranks = [r.value for r in EmployeeRank]
        if v not in valid_ranks:
            raise ValueError(f"Invalid rank. Must be one of: {', '.join(valid_ranks)}")
        return v

    @field_validator("task_scope")
    @classmethod
    def validate_task_scope(cls, v: str) -> str:
        valid_scopes = [s.value for s in EmployeeTaskScope]
        if v not in valid_scopes:
            raise ValueError(f"Invalid task_scope. Must be one of: {', '.join(valid_scopes)}")
        return v

    @field_validator("memory_scopes")
    @classmethod
    def validate_memory_scopes(cls, v: Optional[List[str]]) -> Optional[List[str]]:
        if v is not None:
            valid_scopes = {"company", "employee", "task", "user"}
            for scope in v:
                if scope not in valid_scopes:
                    raise ValueError(f"Invalid memory scope: {scope}. Must be one of: {', '.join(valid_scopes)}")
        return v


class EmployeeUpdate(BaseModel):
    model_config = ConfigDict(protected_namespaces=())

    name: Optional[str] = None
    role: Optional[str] = None
    system_prompt: Optional[str] = None
    provider_connection_id: Optional[str] = None
    provider_model_id: Optional[str] = None
    per_task_cap_usd: Optional[float] = None
    status: Optional[str] = None
    # New fields
    department_id: Optional[str] = None
    rank: Optional[str] = None
    manager_id: Optional[str] = None
    memory_scopes: Optional[List[str]] = None
    task_scope: Optional[str] = None
    assigner_id: Optional[str] = None
    action_permissions: Optional[dict] = None

    @field_validator("name")
    @classmethod
    def validate_name(cls, v: Optional[str]) -> Optional[str]:
        if v is not None and not v.strip():
            raise ValueError("Name cannot be empty")
        return v.strip() if v else v

    @field_validator("role")
    @classmethod
    def validate_role(cls, v: Optional[str]) -> Optional[str]:
        if v is not None and not v.strip():
            raise ValueError("Role cannot be empty")
        return v.strip() if v else v

    @field_validator("rank")
    @classmethod
    def validate_rank(cls, v: Optional[str]) -> Optional[str]:
        if v is not None:
            valid_ranks = [r.value for r in EmployeeRank]
            if v not in valid_ranks:
                raise ValueError(f"Invalid rank. Must be one of: {', '.join(valid_ranks)}")
        return v

    @field_validator("task_scope")
    @classmethod
    def validate_task_scope(cls, v: Optional[str]) -> Optional[str]:
        if v is not None:
            valid_scopes = [s.value for s in EmployeeTaskScope]
            if v not in valid_scopes:
                raise ValueError(f"Invalid task_scope. Must be one of: {', '.join(valid_scopes)}")
        return v

    @field_validator("memory_scopes")
    @classmethod
    def validate_memory_scopes(cls, v: Optional[List[str]]) -> Optional[List[str]]:
        if v is not None:
            valid_scopes = {"company", "employee", "task", "user"}
            for scope in v:
                if scope not in valid_scopes:
                    raise ValueError(f"Invalid memory scope: {scope}. Must be one of: {', '.join(valid_scopes)}")
        return v


from datetime import datetime
from typing import List, Optional, Any

from pydantic import BaseModel, ConfigDict, field_validator


def _parse_json_field(v: Any) -> Any:
    """Parse JSON string field from database."""
    if isinstance(v, str):
        import json
        try:
            return json.loads(v)
        except json.JSONDecodeError:
            return [] if v == '[]' else {}
    return v


class EmployeePublic(BaseModel):
    model_config = ConfigDict(protected_namespaces=(), from_attributes=True)

    id: str
    company_id: str
    name: str
    role: str
    system_prompt: Optional[str] = None
    provider_connection_id: Optional[str] = None
    provider_model_id: Optional[str] = None
    per_task_cap_usd: Optional[float] = None
    total_costs_usd: Optional[float] = None
    status: str
    # New fields
    department_id: Optional[str] = None
    rank: str
    manager_id: Optional[str] = None
    memory_scopes: List[str]
    task_scope: str
    assigner_id: Optional[str] = None
    action_permissions: dict
    created_at: datetime
    updated_at: datetime

    @field_validator("memory_scopes", mode="before")
    @classmethod
    def parse_memory_scopes(cls, v: Any) -> List[str]:
        return _parse_json_field(v) or ["company", "employee", "task"]

    @field_validator("action_permissions", mode="before")
    @classmethod
    def parse_action_permissions(cls, v: Any) -> dict:
        return _parse_json_field(v) or {}


async def get_employee_in_company(
    employee_id: str, company_id: str
) -> Optional[Employee]:
    async with db.async_session_factory() as session:
        stmt = select(Employee).where(
            Employee.id == employee_id,
            Employee.company_id == company_id
        )
        result = await session.execute(stmt)
        return result.scalar_one_or_none()


async def validate_same_company_refs(
    session: AsyncSession,
    company_id: str,
    department_id: Optional[str] = None,
    manager_id: Optional[str] = None,
    assigner_id: Optional[str] = None,
    provider_connection_id: Optional[str] = None,
) -> None:
    """Validate that all references belong to the same company."""
    if department_id:
        from app.models.department import Department
        dept = await session.get(Department, department_id)
        if not dept or dept.company_id != company_id:
            raise NotFoundError("Department not found in this company")

    if manager_id:
        manager = await session.get(Employee, manager_id)
        if not manager or manager.company_id != company_id:
            raise NotFoundError("Manager not found in this company")

    if assigner_id:
        assigner = await session.get(Employee, assigner_id)
        if not assigner or assigner.company_id != company_id:
            raise NotFoundError("Assigner not found in this company")

    if provider_connection_id:
        from app.models.provider_connection import ProviderConnection
        from app.models.company import Company
        prov_stmt = select(ProviderConnection).where(
            ProviderConnection.id == provider_connection_id
        )
        provider = (await session.execute(prov_stmt)).scalar_one_or_none()
        if not provider:
            raise NotFoundError("Provider connection not found")
        # Check if provider owner is the company owner
        company = await session.get(Company, company_id)
        if company and provider.owner_user_id == company.owner_user_id:
            pass  # Provider owned by company owner - allowed
        else:
            # Check if user has admin+ role in provider owner's companies
            provider_owner_companies_stmt = select(Company.id).where(Company.owner_user_id == provider.owner_user_id)
            provider_owner_companies = [row[0] for row in (await session.execute(provider_owner_companies_stmt)).all()]
            # We'll need the user_id to check this - we'll do it in the caller
            # For now just validate the provider exists


async def check_manager_cycle(
    session: AsyncSession,
    employee_id: str,
    new_manager_id: Optional[str],
    company_id: str
) -> None:
    """Check if setting new_manager_id would create a cycle.

    Raises ValidationError if cycle detected.
    """
    if not new_manager_id:
        return
    if new_manager_id == employee_id:
        raise ValidationError("Manager cycle detected: employee cannot be their own manager")

    # Traverse up the management chain from new_manager_id
    visited = set()
    current_id = new_manager_id
    while current_id:
        if current_id in visited:
            raise ValidationError("Manager cycle detected")
        if current_id == employee_id:
            raise ValidationError("Manager cycle detected: employee would become their own manager")
        visited.add(current_id)

        manager = await session.get(Employee, current_id)
        if not manager or manager.company_id != company_id:
            break
        current_id = manager.manager_id


# --- Endpoints ---

@router.post("", response_model=EmployeePublic, status_code=status.HTTP_201_CREATED)
async def create_employee(
    employee_in: EmployeeCreate,
    company_id: str = Query(..., description="Company ID"),
    user: User = Depends(get_current_user),
):
    # Require admin+ role to create employees
    async with db.async_session_factory() as session:
        await require_company_role(session, company_id, user, CompanyRole.ADMIN)

        # Validate same-company references
        await validate_same_company_refs(
            session, company_id,
            department_id=employee_in.department_id,
            manager_id=employee_in.manager_id,
            assigner_id=employee_in.assigner_id,
            provider_connection_id=employee_in.provider_connection_id,
        )

        # Validate provider connection access (admin+ in provider owner's company)
        if employee_in.provider_connection_id:
            from app.models.provider_connection import ProviderConnection
            from app.models.company import Company
            prov_stmt = select(ProviderConnection).where(
                ProviderConnection.id == employee_in.provider_connection_id
            )
            provider = (await session.execute(prov_stmt)).scalar_one_or_none()
            if not provider:
                raise NotFoundError("Provider connection not found")
            # Check if provider owner is the company owner
            company = await session.get(Company, company_id)
            if company and provider.owner_user_id == company.owner_user_id:
                pass  # Provider owned by company owner - allowed
            else:
                # Check if user has admin+ role in provider owner's companies
                provider_owner_companies_stmt = select(Company.id).where(Company.owner_user_id == provider.owner_user_id)
                provider_owner_companies = [row[0] for row in (await session.execute(provider_owner_companies_stmt)).all()]
                user_role_in_provider_company = None
                for comp_id in provider_owner_companies:
                    role = await get_user_role_in_company(session, comp_id, user.id)
                    if role in (CompanyRole.ADMIN, CompanyRole.OWNER):
                        user_role_in_provider_company = role
                        break
                if not user_role_in_provider_company:
                    raise PermissionDeniedError("Provider not accessible - must be owned by company owner or user must be admin+ in provider owner's company")

        # Check manager cycle
        # We'll check this after creating the employee since we need the new employee's ID
        # Actually, since it's a new employee, they can't be in a cycle yet

        # Prepare memory_scopes
        import json
        memory_scopes_json = json.dumps(employee_in.memory_scopes or ["company", "employee", "task"])

        # Prepare action_permissions
        action_permissions_json = json.dumps(employee_in.action_permissions or {})

        employee = Employee(
            company_id=company_id,
            owner_user_id=user.id,
            name=employee_in.name,
            role=employee_in.role,
            system_prompt=employee_in.system_prompt,
            provider_connection_id=employee_in.provider_connection_id,
            provider_model_id=employee_in.provider_model_id,
            per_task_cap_usd=employee_in.per_task_cap_usd,
            department_id=employee_in.department_id,
            rank=employee_in.rank,
            manager_id=employee_in.manager_id,
            memory_scopes=memory_scopes_json,
            task_scope=employee_in.task_scope,
            assigner_id=employee_in.assigner_id,
            action_permissions=action_permissions_json,
        )
        session.add(employee)
        await session.commit()
        await session.refresh(employee)

    logger.info("employee_created", employee_id=employee.id, company_id=company_id, user_id=user.id)
    return EmployeePublic.model_validate(employee)


@router.get("", response_model=List[EmployeePublic])
async def list_employees(
    company_id: Optional[str] = Query(None, description="Company ID (optional - lists across all accessible companies)"),
    user: User = Depends(get_current_user),
):
    async with db.async_session_factory() as session:
        # If company_id provided, check viewer+ access
        if company_id:
            await require_company_role(session, company_id, user, CompanyRole.VIEWER)
            stmt = select(Employee).where(Employee.company_id == company_id)
        else:
            # List across all accessible companies
            accessible = await accessible_company_ids(session, user.id)
            if not accessible:
                return []
            stmt = select(Employee).where(Employee.company_id.in_(accessible))

        result = await session.execute(stmt)
        employees = result.scalars().all()

    return [EmployeePublic.model_validate(e) for e in employees]


@router.get("/{employee_id}", response_model=EmployeePublic)
async def get_employee(
    employee_id: str,
    company_id: str = Query(..., description="Company ID"),
    user: User = Depends(get_current_user),
):
    async with db.async_session_factory() as session:
        await require_company_role(session, company_id, user, CompanyRole.VIEWER)

    employee = await get_employee_in_company(employee_id, company_id)
    if not employee:
        raise NotFoundError("Employee not found")

    return EmployeePublic.model_validate(employee)


@router.patch("/{employee_id}", response_model=EmployeePublic)
async def update_employee(
    employee_id: str,
    employee_in: EmployeeUpdate,
    company_id: str = Query(..., description="Company ID"),
    user: User = Depends(get_current_user),
):
    async with db.async_session_factory() as session:
        await require_company_role(session, company_id, user, CompanyRole.ADMIN)

        employee = await get_employee_in_company(employee_id, company_id)
        if not employee:
            raise NotFoundError("Employee not found")

        # Validate same-company references for any provided fields
        await validate_same_company_refs(
            session, company_id,
            department_id=employee_in.department_id,
            manager_id=employee_in.manager_id,
            assigner_id=employee_in.assigner_id,
            provider_connection_id=employee_in.provider_connection_id,
        )

        # Validate provider connection if provided
        if employee_in.provider_connection_id is not None:
            from app.models.provider_connection import ProviderConnection
            from app.models.company import Company
            prov_stmt = select(ProviderConnection).where(
                ProviderConnection.id == employee_in.provider_connection_id
            )
            provider = (await session.execute(prov_stmt)).scalar_one_or_none()
            if not provider:
                raise NotFoundError("Provider connection not found")
            # Check if provider owner is the company owner
            company = await session.get(Company, company_id)
            if company and provider.owner_user_id == company.owner_user_id:
                pass  # Provider owned by company owner - allowed
            else:
                # Check if user has admin+ role in provider owner's companies
                provider_owner_companies_stmt = select(Company.id).where(Company.owner_user_id == provider.owner_user_id)
                provider_owner_companies = [row[0] for row in (await session.execute(provider_owner_companies_stmt)).all()]
                user_role_in_provider_company = None
                for comp_id in provider_owner_companies:
                    role = await get_user_role_in_company(session, comp_id, user.id)
                    if role in (CompanyRole.ADMIN, CompanyRole.OWNER):
                        user_role_in_provider_company = role
                        break
                if not user_role_in_provider_company:
                    raise PermissionDeniedError("Provider not accessible - must be owned by company owner or user must be admin+ in provider owner's company")

        # Check manager cycle if manager_id is being changed
        if employee_in.manager_id is not None and employee_in.manager_id != employee.manager_id:
            await check_manager_cycle(session, employee_id, employee_in.manager_id, company_id)

        # Update fields
        import json
        if employee_in.name is not None:
            employee.name = employee_in.name
        if employee_in.role is not None:
            employee.role = employee_in.role
        if employee_in.system_prompt is not None:
            employee.system_prompt = employee_in.system_prompt
        if employee_in.provider_connection_id is not None:
            employee.provider_connection_id = employee_in.provider_connection_id
        if employee_in.provider_model_id is not None:
            employee.provider_model_id = employee_in.provider_model_id
        if employee_in.per_task_cap_usd is not None:
            employee.per_task_cap_usd = employee_in.per_task_cap_usd
        if employee_in.status is not None:
            employee.status = employee_in.status
        if employee_in.department_id is not None:
            employee.department_id = employee_in.department_id
        if employee_in.rank is not None:
            employee.rank = employee_in.rank
        if employee_in.manager_id is not None:
            employee.manager_id = employee_in.manager_id
        if employee_in.memory_scopes is not None:
            employee.memory_scopes = json.dumps(employee_in.memory_scopes)
        if employee_in.task_scope is not None:
            employee.task_scope = employee_in.task_scope
        if employee_in.assigner_id is not None:
            employee.assigner_id = employee_in.assigner_id
        if employee_in.action_permissions is not None:
            employee.action_permissions = json.dumps(employee_in.action_permissions)

        session.add(employee)
        await session.commit()
        await session.refresh(employee)

    logger.info("employee_updated", employee_id=employee.id, user_id=user.id)
    emp_public = EmployeePublic.model_validate(employee)
    emp_public.memory_scopes = json.loads(employee.memory_scopes)
    emp_public.action_permissions = json.loads(employee.action_permissions)
    return emp_public


@router.delete("/{employee_id}")
async def delete_employee(
    employee_id: str,
    company_id: str = Query(..., description="Company ID"),
    user: User = Depends(get_current_user),
):
    async with db.async_session_factory() as session:
        await require_company_role(session, company_id, user, CompanyRole.ADMIN)

        employee = await get_employee_in_company(employee_id, company_id)
        if not employee:
            raise NotFoundError("Employee not found")

        from sqlalchemy import delete
        stmt = delete(Employee).where(Employee.id == employee_id)
        await session.execute(stmt)
        await session.commit()

    logger.info("employee_deleted", employee_id=employee_id, user_id=user.id)
    return {"message": "Employee deleted"}