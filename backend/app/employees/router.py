import unicodedata
from datetime import datetime

import structlog
from fastapi import APIRouter, Depends, Query, status
from pydantic import BaseModel, ConfigDict, Field, StrictBool, field_validator, model_validator
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app import db
from app.auth import get_current_user
from app.collab.permissions import (
    CompanyRole,
    accessible_company_ids,
    require_company_role,
)
from app.db import User
from app.errors import (
    NotFoundError,
    PermissionDeniedError,
    ValidationError,
)
from app.models.employee import Employee, EmployeeRank, EmployeeTaskScope
from app.number_validation import MoneyOrNone
from app.text_validation import OptionalMultilineText, clean_display_name

logger = structlog.get_logger()

router = APIRouter(prefix="/employees", tags=["employees"])


def _clean_model_id(v: str | None) -> str | None:
    # Model ids land in a String(255) column and are sent verbatim to
    # the provider; unbounded/control-char values (10k chars, NUL, bidi
    # overrides) were accepted and stored. Same rules as display names,
    # plus: a model id is an identifier, not prose — invisible
    # characters inside it (zero-width space/joiner, BOM, soft hyphen,
    # NBSP and other non-ASCII spaces) were stored and then sent to
    # the provider, which rejects the unknown model with an opaque
    # error (sweep 2026-12-31 08:36 backend). Reject them here with a
    # clear message instead.
    if v is None:
        return v
    cleaned = clean_display_name(v, "Model")
    for ch in cleaned:
        if ch == " ":
            continue
        if unicodedata.category(ch) in ("Cf", "Zs", "Zl", "Zp"):
            raise ValueError("Model cannot contain invisible characters")
    return cleaned


def _clean_action_permissions(v: dict | None) -> dict | None:
    # Unknown permission keys were accepted and stored while nothing
    # ever consulted them: {"create_taskk": true, "delete_company":
    # true} saved happily and granted nothing (cycle hunt 2026-12-30
    # 23:54). Refuse them on the create/update API so a typo is a
    # 422, not a silently inert permission. Backup import restores
    # the DB snapshot directly and never passes through here, so
    # imported rows with legacy keys still load and read back.
    if v is None:
        return v
    unknown = sorted(set(v) - set(CAN_PERMISSION_FIELDS))
    if unknown:
        raise ValueError(
            f"Unknown action permission(s): {', '.join(unknown)}; "
            f"allowed: {', '.join(CAN_PERMISSION_FIELDS)}"
        )
    return v


# --- Pydantic Models ---


# The web UI sends action permissions as flat can_* checkboxes
# (can_hire, can_edit_office, ...); the stored/consulted form is the
# action_permissions dict. The flat fields used to be silently
# ignored, so permission checkboxes in the UI never saved
# (cycle hunt 2026-12-30 23:33, backend).
CAN_PERMISSION_FIELDS = (
    "can_edit_office",
    "can_hire",
    "can_create_department",
    "can_fire",
    "can_manage_tasks",
    "can_manage_memory",
    "can_manage_skills",
    "can_manage_mcp",
)


def _merged_action_permissions(model, base: dict | None) -> dict:
    merged = dict(base or {})
    for field in CAN_PERMISSION_FIELDS:
        value = getattr(model, field)
        if value is not None:
            merged[field] = value
    return merged

class EmployeeCreate(BaseModel):
    # extra="forbid": a mistyped field name must 422, not be
    # silently ignored while a default takes its place
    # (cycle hunt 2026-12-30 23:33, backend).
    model_config = ConfigDict(protected_namespaces=(), extra="forbid")

    name: str = Field(min_length=1, max_length=255)
    role: str = Field(min_length=1, max_length=255)
    system_prompt: OptionalMultilineText = Field(default=None, max_length=100_000)
    provider_connection_id: str | None = None
    provider_model_id: str | None = Field(default=None, max_length=255)
    per_task_cap_usd: MoneyOrNone
    # New fields
    department_id: str | None = None
    rank: str = EmployeeRank.MEMBER.value
    manager_id: str | None = None
    memory_scopes: list[str] | None = None
    task_scope: str = EmployeeTaskScope.OWN.value
    assigner_id: str | None = None
    action_permissions: dict[str, StrictBool] | None = None
    can_edit_office: StrictBool | None = None
    can_hire: StrictBool | None = None
    can_create_department: StrictBool | None = None
    can_fire: StrictBool | None = None
    can_manage_tasks: StrictBool | None = None
    can_manage_memory: StrictBool | None = None
    can_manage_skills: StrictBool | None = None
    can_manage_mcp: StrictBool | None = None

    @field_validator("name")
    @classmethod
    def validate_name(cls, v: str) -> str:
        return clean_display_name(v)

    @field_validator("role")
    @classmethod
    def validate_role(cls, v: str) -> str:
        return clean_display_name(v, "Role")

    @field_validator("provider_model_id")
    @classmethod
    def validate_model_id(cls, v: str | None) -> str | None:
        return _clean_model_id(v)

    @field_validator("action_permissions")
    @classmethod
    def validate_action_permissions(cls, v: dict | None) -> dict | None:
        return _clean_action_permissions(v)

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
    def validate_memory_scopes(cls, v: list[str] | None) -> list[str] | None:
        if v is not None:
            valid_scopes = {"company", "employee", "task", "user"}
            for scope in v:
                if scope not in valid_scopes:
                    raise ValueError(f"Invalid memory scope: {scope}. Must be one of: {', '.join(valid_scopes)}")
            return list(dict.fromkeys(v))
        return v
    @field_validator(
        "provider_connection_id", "provider_model_id", "department_id",
        "manager_id", "assigner_id", mode="before",
    )
    @classmethod
    def blank_ref_is_none(cls, v):
        # "" from a cleared dropdown means "none", not an FK to "".
        if isinstance(v, str) and not v.strip():
            return None
        return v


class EmployeeUpdate(BaseModel):
    # extra="forbid": a mistyped field name must 422, not be
    # silently ignored while a default takes its place
    # (cycle hunt 2026-12-30 23:33, backend).
    model_config = ConfigDict(protected_namespaces=(), extra="forbid")

    name: str | None = Field(default=None, max_length=255)
    role: str | None = Field(default=None, max_length=255)
    system_prompt: OptionalMultilineText = Field(default=None, max_length=100_000)
    provider_connection_id: str | None = None
    provider_model_id: str | None = Field(default=None, max_length=255)
    per_task_cap_usd: MoneyOrNone
    status: str | None = Field(default=None, max_length=32)
    # New fields
    department_id: str | None = None
    rank: str | None = Field(default=None, max_length=32)
    manager_id: str | None = None
    memory_scopes: list[str] | None = None
    task_scope: str | None = Field(default=None, max_length=32)
    assigner_id: str | None = None
    action_permissions: dict[str, StrictBool] | None = None
    can_edit_office: StrictBool | None = None
    can_hire: StrictBool | None = None
    can_create_department: StrictBool | None = None
    can_fire: StrictBool | None = None
    can_manage_tasks: StrictBool | None = None
    can_manage_memory: StrictBool | None = None
    can_manage_skills: StrictBool | None = None
    can_manage_mcp: StrictBool | None = None

    @field_validator("name")
    @classmethod
    def validate_name(cls, v: str | None) -> str | None:
        return clean_display_name(v) if v is not None else v

    @field_validator("role")
    @classmethod
    def validate_role(cls, v: str | None) -> str | None:
        return clean_display_name(v, "Role") if v is not None else v

    @field_validator("provider_model_id")
    @classmethod
    def validate_model_id(cls, v: str | None) -> str | None:
        return _clean_model_id(v)

    @field_validator("action_permissions")
    @classmethod
    def validate_action_permissions(cls, v: dict | None) -> dict | None:
        return _clean_action_permissions(v)

    @field_validator("rank")
    @classmethod
    def validate_rank(cls, v: str | None) -> str | None:
        if v is not None:
            valid_ranks = [r.value for r in EmployeeRank]
            if v not in valid_ranks:
                raise ValueError(f"Invalid rank. Must be one of: {', '.join(valid_ranks)}")
        return v

    @field_validator("task_scope")
    @classmethod
    def validate_task_scope(cls, v: str | None) -> str | None:
        if v is not None:
            valid_scopes = [s.value for s in EmployeeTaskScope]
            if v not in valid_scopes:
                raise ValueError(f"Invalid task_scope. Must be one of: {', '.join(valid_scopes)}")
        return v

    @field_validator("memory_scopes")
    @classmethod
    def validate_memory_scopes(cls, v: list[str] | None) -> list[str] | None:
        if v is not None:
            valid_scopes = {"company", "employee", "task", "user"}
            for scope in v:
                if scope not in valid_scopes:
                    raise ValueError(f"Invalid memory scope: {scope}. Must be one of: {', '.join(valid_scopes)}")
            return list(dict.fromkeys(v))
        return v
    @field_validator(
        "provider_connection_id", "provider_model_id", "department_id",
        "manager_id", "assigner_id", mode="before",
    )
    @classmethod
    def blank_ref_is_none(cls, v):
        # "" from a cleared dropdown means "none", not an FK to "".
        if isinstance(v, str) and not v.strip():
            return None
        return v


from typing import Any

from pydantic import BaseModel, ConfigDict, StrictBool, field_validator


def _strip_lone_surrogates(value: Any) -> Any:
    """Replace lone surrogates (U+D800-U+DFFF) with U+FFFD.

    Rows written before the API rejected surrogate escapes in JSON
    dict fields can hold them in memory_scopes/action_permissions;
    without this, serializing the employee 500s and poisons every
    list that includes the row.
    """
    if isinstance(value, str):
        return "".join("\ufffd" if 0xD800 <= ord(ch) <= 0xDFFF else ch for ch in value)
    if isinstance(value, dict):
        return {_strip_lone_surrogates(k): _strip_lone_surrogates(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_strip_lone_surrogates(item) for item in value]
    return value


def _parse_json_field(v: Any) -> Any:
    """Parse JSON string field from database."""
    if isinstance(v, str):
        import json

        try:
            return _strip_lone_surrogates(json.loads(v))
        except json.JSONDecodeError:
            return [] if v == "[]" else {}
    return _strip_lone_surrogates(v)


class EmployeePublic(BaseModel):
    model_config = ConfigDict(protected_namespaces=(), from_attributes=True)

    id: str
    company_id: str
    name: str
    role: str
    system_prompt: str | None = Field(default=None, max_length=100_000)
    provider_connection_id: str | None = None
    provider_model_id: str | None = None
    per_task_cap_usd: float | None = None
    total_costs_usd: float | None = None
    status: str
    # New fields
    department_id: str | None = None
    rank: str
    manager_id: str | None = None
    memory_scopes: list[str]
    task_scope: str
    assigner_id: str | None = None
    action_permissions: dict
    can_edit_office: bool = False
    can_hire: bool = False
    can_create_department: bool = False
    can_fire: bool = False
    can_manage_tasks: bool = False
    can_manage_memory: bool = False
    can_manage_skills: bool = False
    can_manage_mcp: bool = False
    created_at: datetime
    updated_at: datetime

    @field_validator("memory_scopes", mode="before")
    @classmethod
    def parse_memory_scopes(cls, v: Any) -> list[str]:
        return _parse_json_field(v) or ["company", "employee", "task"]

    @field_validator("action_permissions", mode="before")
    @classmethod
    def parse_action_permissions(cls, v: Any) -> dict:
        return _parse_json_field(v) or {}

    @model_validator(mode="after")
    def _derive_can_fields(self):
        perms = self.action_permissions if isinstance(self.action_permissions, dict) else {}
        for field in CAN_PERMISSION_FIELDS:
            setattr(self, field, perms.get(field) is True)
        return self


async def get_employee_in_company(employee_id: str, company_id: str) -> Employee | None:
    async with db.async_session_factory() as session:
        stmt = select(Employee).where(Employee.id == employee_id, Employee.company_id == company_id)
        result = await session.execute(stmt)
        return result.scalar_one_or_none()


async def validate_same_company_refs(
    session: AsyncSession,
    company_id: str,
    department_id: str | None = None,
    manager_id: str | None = None,
    assigner_id: str | None = None,
    provider_connection_id: str | None = None,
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
        from app.models.company import Company
        from app.models.provider_connection import ProviderConnection

        prov_stmt = select(ProviderConnection).where(ProviderConnection.id == provider_connection_id)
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
            [row[0] for row in (await session.execute(provider_owner_companies_stmt)).all()]
            # We'll need the user_id to check this - we'll do it in the caller
            # For now just validate the provider exists


async def check_manager_cycle(
    session: AsyncSession, employee_id: str, new_manager_id: str | None, company_id: str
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
            session,
            company_id,
            department_id=employee_in.department_id,
            manager_id=employee_in.manager_id,
            assigner_id=employee_in.assigner_id,
            provider_connection_id=employee_in.provider_connection_id,
        )

        # Validate provider connection access (admin+ in provider owner's company)
        if employee_in.provider_connection_id:
            from app.models.company import Company
            from app.models.provider_connection import ProviderConnection

            prov_stmt = select(ProviderConnection).where(ProviderConnection.id == employee_in.provider_connection_id)
            provider = (await session.execute(prov_stmt)).scalar_one_or_none()
            if not provider:
                raise NotFoundError("Provider connection not found")
            # Check if provider owner is the company owner
            company = await session.get(Company, company_id)
            if company and provider.owner_user_id == company.owner_user_id:
                pass  # Provider owned by company owner - allowed
            else:
                raise PermissionDeniedError(
                    "Provider not accessible - must be owned by the company owner"
                )

        # Check manager cycle
        # We'll check this after creating the employee since we need the new employee's ID
        # Actually, since it's a new employee, they can't be in a cycle yet

        if employee_in.per_task_cap_usd is not None and employee_in.per_task_cap_usd < 0:
            raise ValidationError("per_task_cap_usd cannot be negative")

        # Prepare memory_scopes
        import json

        memory_scopes_json = json.dumps(employee_in.memory_scopes or ["company", "employee", "task"])

        # Prepare action_permissions
        action_permissions_json = json.dumps(
            _merged_action_permissions(employee_in, employee_in.action_permissions)
        )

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


@router.get("", response_model=list[EmployeePublic])
async def list_employees(
    company_id: str | None = Query(None, description="Company ID (optional - lists across all accessible companies)"),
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
            session,
            company_id,
            department_id=employee_in.department_id,
            manager_id=employee_in.manager_id,
            assigner_id=employee_in.assigner_id,
            provider_connection_id=employee_in.provider_connection_id,
        )

        # Validate provider connection if provided
        if employee_in.provider_connection_id:
            from app.models.company import Company
            from app.models.provider_connection import ProviderConnection

            prov_stmt = select(ProviderConnection).where(ProviderConnection.id == employee_in.provider_connection_id)
            provider = (await session.execute(prov_stmt)).scalar_one_or_none()
            if not provider:
                raise NotFoundError("Provider connection not found")
            # Check if provider owner is the company owner
            company = await session.get(Company, company_id)
            if company and provider.owner_user_id == company.owner_user_id:
                pass  # Provider owned by company owner - allowed
            else:
                raise PermissionDeniedError(
                    "Provider not accessible - must be owned by the company owner"
                )

        # Manager change: apply it with a single guarded UPDATE whose
        # recursive-CTE condition re-checks the cycle rule inside the
        # statement. The previous check-then-write (check_manager_cycle
        # in Python, then commit) raced: two concurrent PATCHes
        # (A's manager := B, B's manager := A) each passed the check
        # against the pre-write state and both committed, persisting a
        # manager cycle. A single statement is atomic in SQLite — the
        # second writer waits for the first commit (busy_timeout) and
        # its guard then sees the first write. Rolling back first ends
        # the read snapshot so the write upgrade cannot fail with
        # SQLITE_BUSY_SNAPSHOT. The ORM field assignment below writes
        # the same value again at commit, which is harmless.
        if employee_in.manager_id is not None and employee_in.manager_id != employee.manager_id:
            await check_manager_cycle(session, employee_id, employee_in.manager_id, company_id)
            await session.rollback()
            try:
                guarded = await session.execute(
                    text(
                        "WITH RECURSIVE chain(id, manager_id) AS ("
                        " SELECT id, manager_id FROM employees WHERE id = :mgr"
                        " UNION"
                        " SELECT e.id, e.manager_id FROM employees e"
                        " JOIN chain c ON e.id = c.manager_id"
                        ") "
                        "UPDATE employees SET manager_id = :mgr WHERE id = :emp"
                        " AND NOT EXISTS (SELECT 1 FROM chain WHERE chain.id = :emp)"
                        " RETURNING id"
                    ),
                    {"mgr": employee_in.manager_id, "emp": employee_id},
                )
                applied = guarded.fetchone()
            except IntegrityError:
                await session.rollback()
                raise NotFoundError("Manager not found in this company") from None
            if applied is None:
                await session.rollback()
                raise ValidationError(
                    "Manager cycle detected: employee would become their own manager"
                )

        # Update fields
        import json

        if employee_in.name is not None:
            employee.name = employee_in.name
        if employee_in.role is not None:
            employee.role = employee_in.role
        _fields = employee_in.model_fields_set
        if "system_prompt" in _fields:
            employee.system_prompt = employee_in.system_prompt
        if "provider_connection_id" in _fields:
            employee.provider_connection_id = employee_in.provider_connection_id
            if employee_in.provider_connection_id is None:
                employee.provider_model_id = None
        if "provider_model_id" in _fields:
            employee.provider_model_id = employee_in.provider_model_id
        if "per_task_cap_usd" in _fields:
            if employee_in.per_task_cap_usd is not None and employee_in.per_task_cap_usd < 0:
                raise ValidationError("per_task_cap_usd cannot be negative")
            employee.per_task_cap_usd = employee_in.per_task_cap_usd
        if employee_in.status is not None:
            from app.models.employee import EmployeeStatus

            if employee_in.status not in [st.value for st in EmployeeStatus]:
                raise ValidationError("Invalid employee status")
            employee.status = employee_in.status
        if "department_id" in _fields:
            employee.department_id = employee_in.department_id
        if employee_in.rank is not None:
            employee.rank = employee_in.rank
        if "manager_id" in _fields:
            employee.manager_id = employee_in.manager_id
        if employee_in.memory_scopes is not None:
            employee.memory_scopes = json.dumps(employee_in.memory_scopes)
        if employee_in.task_scope is not None:
            employee.task_scope = employee_in.task_scope
        if "assigner_id" in _fields:
            employee.assigner_id = employee_in.assigner_id
        if employee_in.action_permissions is not None or any(
            getattr(employee_in, f) is not None for f in CAN_PERMISSION_FIELDS
        ):
            _base = employee_in.action_permissions
            if _base is None:
                try:
                    _base = json.loads(employee.action_permissions or "{}")
                except (json.JSONDecodeError, TypeError):
                    _base = {}
            employee.action_permissions = json.dumps(
                _merged_action_permissions(employee_in, _base)
            )

        session.add(employee)
        await session.commit()
        await session.refresh(employee)

    logger.info("employee_updated", employee_id=employee.id, user_id=user.id)
    emp_public = EmployeePublic.model_validate(employee)
    try:
        emp_public.memory_scopes = json.loads(employee.memory_scopes)
    except (json.JSONDecodeError, TypeError):
        emp_public.memory_scopes = []
    try:
        emp_public.action_permissions = json.loads(employee.action_permissions)
    except (json.JSONDecodeError, TypeError):
        emp_public.action_permissions = {}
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

        from sqlalchemy import delete, update
        from sqlalchemy.exc import IntegrityError

        from app.errors import ConflictError
        from app.features7.models import VisualMemory
        from app.models.board_card import BoardCard
        from app.models.department import Department
        from app.models.mcp_server import McpServer
        from app.models.memory import Memory
        from app.models.skill import EmployeeSkill
        from app.models.tool_grant import ToolGrant

        # Configuration references are not history: an employee whose
        # only links are tool grants, skill assignments, a board-card
        # assignment, or being someone's manager/head must be
        # deletable without first hunting down and revoking each one
        # (the old code reported a misleading "has tasks, chats or
        # other history" conflict). Clear/null them in the same
        # transaction; real history (tasks, chats, tool executions,
        # skill usage) still blocks via the FK check below.
        await session.execute(delete(ToolGrant).where(ToolGrant.employee_id == employee_id))
        await session.execute(
            delete(EmployeeSkill).where(EmployeeSkill.employee_id == employee_id)
        )
        await session.execute(
            update(EmployeeSkill)
            .where(EmployeeSkill.assigned_by == employee_id)
            .values(assigned_by=None)
        )
        for model in (BoardCard, McpServer, Memory, VisualMemory):
            await session.execute(
                update(model).where(model.employee_id == employee_id).values(employee_id=None)
            )
        await session.execute(
            update(Employee).where(Employee.manager_id == employee_id).values(manager_id=None)
        )
        await session.execute(
            update(Employee).where(Employee.assigner_id == employee_id).values(assigner_id=None)
        )
        await session.execute(
            update(Department)
            .where(Department.head_employee_id == employee_id)
            .values(head_employee_id=None)
        )

        stmt = delete(Employee).where(Employee.id == employee_id)
        try:
            result = await session.execute(stmt)
            if result.rowcount != 1:
                # A concurrent delete already removed the employee
                # after our existence check above; only the request
                # that actually deletes the row may report success.
                await session.rollback()
                raise NotFoundError("Employee not found")
            await session.commit()
        except IntegrityError:
            await session.rollback()
            raise ConflictError(
                "Employee has tasks, chats or other history and cannot be deleted. "
                "Set the employee status to inactive/archived instead."
            ) from None

    logger.info("employee_deleted", employee_id=employee_id, user_id=user.id)
    return {"message": "Employee deleted"}
