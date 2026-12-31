from datetime import datetime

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
    ValidationError,
)
from app.models.department import Department
from app.models.employee import Employee, EmployeeRank, EmployeeStatus
from app.models.hiring_request import HiringRequest, HiringRequestStatus
from app.text_validation import MultilineText, OptionalMultilineText

logger = structlog.get_logger()

router = APIRouter(prefix="/hiring", tags=["hiring"])


# --- Pydantic Models ---


class HiringRequestCreate(BaseModel):
    # extra="forbid": a mistyped field name must 422, not be
    # silently ignored while a default takes its place
    # (cycle hunt 2026-12-30 23:33, backend).
    model_config = ConfigDict(protected_namespaces=(), extra="forbid")

    title: str = Field(min_length=1, max_length=255)
    role_needed: str = Field(min_length=1, max_length=255)
    department_id: str | None = None
    justification: OptionalMultilineText = Field(default=None, max_length=5000)

    @field_validator("title", "role_needed")
    @classmethod
    def validate_not_empty(cls, v: str) -> str:
        from app.text_validation import clean_display_name

        return clean_display_name(v, "Name")

    @field_validator("department_id", mode="before")
    @classmethod
    def blank_dept_is_none(cls, v):
        return None if isinstance(v, str) and not v.strip() else v


class HiringRequestUpdate(BaseModel):
    # extra="forbid": a mistyped field name must 422, not be
    # silently ignored while a default takes its place
    # (cycle hunt 2026-12-30 23:33, backend).
    model_config = ConfigDict(protected_namespaces=(), extra="forbid")

    title: str | None = Field(default=None, max_length=255)
    role_needed: str | None = Field(default=None, max_length=255)
    department_id: str | None = None
    justification: OptionalMultilineText = Field(default=None, max_length=5000)

    @field_validator("title", "role_needed")
    @classmethod
    def validate_not_empty(cls, v: str | None) -> str | None:
        from app.text_validation import clean_optional_display_name

        return clean_optional_display_name(v, "Name")

    @field_validator("department_id", mode="before")
    @classmethod
    def blank_dept_is_none(cls, v):
        return None if isinstance(v, str) and not v.strip() else v


class HiringRequestPropose(BaseModel):
    # extra="forbid": a mistyped field name must 422, not be
    # silently ignored while a default takes its place
    # (cycle hunt 2026-12-30 23:33, backend).
    model_config = ConfigDict(protected_namespaces=(), extra="forbid")

    # Deterministic proposal - no LLM needed
    proposed_name: str = Field(min_length=1, max_length=255)
    proposed_system_prompt: MultilineText = Field(min_length=1, max_length=100_000)
    proposed_rank: str = EmployeeRank.MEMBER.value

    @field_validator("proposed_name")
    @classmethod
    def _proposed_name(cls, v: str) -> str:
        # Approval turns this into an employee name directly, so it
        # gets the same guard as employee creation.
        from app.text_validation import clean_display_name

        return clean_display_name(v, "Name")

    @field_validator("proposed_system_prompt")
    @classmethod
    def _not_empty(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("Cannot be empty")
        return v.strip()

    @field_validator("proposed_rank")
    @classmethod
    def _rank(cls, v: str) -> str:
        if v not in [r.value for r in EmployeeRank]:
            raise ValueError("Invalid rank")
        return v


class HiringRequestPublic(BaseModel):
    model_config = ConfigDict(protected_namespaces=(), from_attributes=True)

    id: str
    company_id: str
    requested_by_employee_id: str | None = None
    title: str
    role_needed: str
    department_id: str | None = None
    justification: str | None = None
    proposed_name: str | None = None
    proposed_system_prompt: str | None = None
    proposed_rank: str | None = None
    status: str
    approved_employee_id: str | None = None
    created_by_user_id: str
    created_at: datetime
    updated_at: datetime


# --- Helper Functions ---


async def get_hiring_request_in_company(hr_id: str, company_id: str) -> HiringRequest | None:
    async with db.async_session_factory() as session:
        stmt = select(HiringRequest).where(HiringRequest.id == hr_id, HiringRequest.company_id == company_id)
        result = await session.execute(stmt)
        return result.scalar_one_or_none()


def generate_deterministic_proposal(role_needed: str, department_id: str | None = None) -> dict:
    """Generate deterministic employee proposal from role and department. No LLM needed."""
    # Simple deterministic generation
    name = f"{role_needed.title()} Bot"

    system_prompt = f"""You are a {role_needed} in a virtual company.
Your role: {role_needed}
Department: {department_id or "General"}
Follow company policies and procedures.
Be helpful, professional, and efficient."""

    rank = EmployeeRank.MEMBER.value
    if "lead" in role_needed.lower() or "head" in role_needed.lower() or "manager" in role_needed.lower():
        rank = EmployeeRank.TEAM_LEAD.value
    if "senior" in role_needed.lower():
        rank = EmployeeRank.SENIOR.value
    if "director" in role_needed.lower() or "vp" in role_needed.lower() or "chief" in role_needed.lower():
        rank = EmployeeRank.DEPARTMENT_HEAD.value

    return {
        "proposed_name": name,
        "proposed_system_prompt": system_prompt,
        "proposed_rank": rank,
    }


# --- Endpoints ---


@router.post("/requests", response_model=HiringRequestPublic, status_code=status.HTTP_201_CREATED)
async def create_hiring_request(
    hr_in: HiringRequestCreate,
    company_id: str = Query(..., description="Company ID"),
    user: User = Depends(get_current_user),
):
    """Create a hiring request. Requires member+ role."""
    async with db.async_session_factory() as session:
        await require_company_role(session, company_id, user, CompanyRole.MEMBER)

        # Validate department if provided
        if hr_in.department_id:
            dept = await session.get(Department, hr_in.department_id)
            if not dept or dept.company_id != company_id:
                raise NotFoundError("Department not found in this company")

        # Find if there's a CEO employee to use as requested_by
        ceo_stmt = select(Employee).where(Employee.company_id == company_id, Employee.rank == EmployeeRank.CEO.value)
        ceo = (await session.execute(ceo_stmt)).scalars().first()

        hiring_request = HiringRequest(
            company_id=company_id,
            requested_by_employee_id=ceo.id if ceo else None,
            title=hr_in.title,
            role_needed=hr_in.role_needed,
            department_id=hr_in.department_id,
            justification=hr_in.justification,
            status=HiringRequestStatus.OPEN.value,
            created_by_user_id=user.id,
        )
        session.add(hiring_request)
        await session.commit()
        await session.refresh(hiring_request)

    logger.info("hiring_request_created", hr_id=hiring_request.id, company_id=company_id, user_id=user.id)
    return HiringRequestPublic.model_validate(hiring_request)


@router.get("/requests", response_model=list[HiringRequestPublic])
async def list_hiring_requests(
    company_id: str = Query(..., description="Company ID"),
    status_filter: str | None = Query(None, description="Filter by status"),
    user: User = Depends(get_current_user),
):
    """List hiring requests. Requires viewer+ role."""
    async with db.async_session_factory() as session:
        await require_company_role(session, company_id, user, CompanyRole.VIEWER)

        stmt = select(HiringRequest).where(HiringRequest.company_id == company_id)
        if status_filter:
            stmt = stmt.where(HiringRequest.status == status_filter)
        stmt = stmt.order_by(HiringRequest.created_at.desc())

        result = await session.execute(stmt)
        requests = result.scalars().all()

    return [HiringRequestPublic.model_validate(r) for r in requests]


@router.get("/requests/{hr_id}", response_model=HiringRequestPublic)
async def get_hiring_request(
    hr_id: str,
    company_id: str = Query(..., description="Company ID"),
    user: User = Depends(get_current_user),
):
    """Get hiring request by ID. Requires viewer+ role."""
    async with db.async_session_factory() as session:
        await require_company_role(session, company_id, user, CompanyRole.VIEWER)

    hiring_request = await get_hiring_request_in_company(hr_id, company_id)
    if not hiring_request:
        raise NotFoundError("Hiring request not found")

    return HiringRequestPublic.model_validate(hiring_request)


@router.patch("/requests/{hr_id}", response_model=HiringRequestPublic)
async def update_hiring_request(
    hr_id: str,
    hr_in: HiringRequestUpdate,
    company_id: str = Query(..., description="Company ID"),
    user: User = Depends(get_current_user),
):
    """Update hiring request. Requires member+ role."""
    async with db.async_session_factory() as session:
        await require_company_role(session, company_id, user, CompanyRole.MEMBER)

        hiring_request = await get_hiring_request_in_company(hr_id, company_id)
        if not hiring_request:
            raise NotFoundError("Hiring request not found")

        # Can only update if still open
        if hiring_request.status != HiringRequestStatus.OPEN.value:
            raise ValidationError("Can only update open hiring requests")

        # Validate department if provided (explicit null clears it)
        if "department_id" in hr_in.model_fields_set:
            if hr_in.department_id:
                dept = await session.get(Department, hr_in.department_id)
                if not dept or dept.company_id != company_id:
                    raise NotFoundError("Department not found in this company")
            hiring_request.department_id = hr_in.department_id

        if hr_in.title is not None:
            hiring_request.title = hr_in.title
        if hr_in.role_needed is not None:
            hiring_request.role_needed = hr_in.role_needed
        if "justification" in hr_in.model_fields_set:
            hiring_request.justification = hr_in.justification

        session.add(hiring_request)
        await session.commit()
        await session.refresh(hiring_request)

    logger.info("hiring_request_updated", hr_id=hiring_request.id, user_id=user.id)
    return HiringRequestPublic.model_validate(hiring_request)


@router.post("/requests/{hr_id}/propose", response_model=HiringRequestPublic)
async def propose_hiring_request(
    hr_id: str,
    proposal_in: HiringRequestPropose | None = None,
    company_id: str = Query(..., description="Company ID"),
    user: User = Depends(get_current_user),
):
    """Generate or accept a deterministic proposal for the hiring request. Requires member+ role."""
    async with db.async_session_factory() as session:
        await require_company_role(session, company_id, user, CompanyRole.MEMBER)

        hiring_request = await get_hiring_request_in_company(hr_id, company_id)
        if not hiring_request:
            raise NotFoundError("Hiring request not found")

        if hiring_request.status not in [HiringRequestStatus.OPEN.value, HiringRequestStatus.PROPOSED.value]:
            raise ValidationError("Can only propose for open or proposed requests")

        if proposal_in:
            # Use provided proposal
            hiring_request.proposed_name = proposal_in.proposed_name
            hiring_request.proposed_system_prompt = proposal_in.proposed_system_prompt
            hiring_request.proposed_rank = proposal_in.proposed_rank
        else:
            # Generate deterministic proposal
            proposal = generate_deterministic_proposal(hiring_request.role_needed, hiring_request.department_id)
            hiring_request.proposed_name = proposal["proposed_name"]
            hiring_request.proposed_system_prompt = proposal["proposed_system_prompt"]
            hiring_request.proposed_rank = proposal["proposed_rank"]

        hiring_request.status = HiringRequestStatus.PROPOSED.value

        session.add(hiring_request)
        await session.commit()
        await session.refresh(hiring_request)

    logger.info("hiring_request_proposed", hr_id=hiring_request.id, user_id=user.id)
    return HiringRequestPublic.model_validate(hiring_request)


@router.post("/requests/{hr_id}/approve", response_model=HiringRequestPublic)
async def approve_hiring_request(
    hr_id: str,
    company_id: str = Query(..., description="Company ID"),
    user: User = Depends(get_current_user),
):
    """Approve hiring request and create employee. Requires admin+ role."""
    async with db.async_session_factory() as session:
        await require_company_role(session, company_id, user, CompanyRole.ADMIN)

        hiring_request = await get_hiring_request_in_company(hr_id, company_id)
        if not hiring_request:
            raise NotFoundError("Hiring request not found")

        if hiring_request.status != HiringRequestStatus.PROPOSED.value:
            raise ValidationError("Can only approve proposed hiring requests")

        if not hiring_request.proposed_name or not hiring_request.proposed_system_prompt:
            raise ValidationError("No proposal to approve. Propose first.")

        # Validate department if set
        if hiring_request.department_id:
            dept = await session.get(Department, hiring_request.department_id)
            if not dept or dept.company_id != company_id:
                raise NotFoundError("Department not found in this company")

        if hiring_request.proposed_rank not in [r.value for r in EmployeeRank]:
            hiring_request.proposed_rank = EmployeeRank.MEMBER.value
        # Atomically claim proposed -> hired: a concurrent approve
        # must not create a second employee from the same request.
        from sqlalchemy import update as _update

        claim = await session.execute(
            _update(HiringRequest)
            .where(
                HiringRequest.id == hr_id,
                HiringRequest.status == HiringRequestStatus.PROPOSED.value,
            )
            .values(status=HiringRequestStatus.HIRED.value)
        )
        if claim.rowcount != 1:
            await session.rollback()
            raise ValidationError("Can only approve proposed hiring requests")
        # Create employee from proposal
        employee = Employee(
            company_id=company_id,
            owner_user_id=user.id,
            name=hiring_request.proposed_name,
            role=hiring_request.role_needed,
            system_prompt=hiring_request.proposed_system_prompt,
            rank=hiring_request.proposed_rank,
            department_id=hiring_request.department_id,
            status=EmployeeStatus.ACTIVE.value,
        )
        session.add(employee)
        await session.flush()

        # Update hiring request
        hiring_request.status = HiringRequestStatus.HIRED.value
        hiring_request.approved_employee_id = employee.id

        session.add(hiring_request)
        await session.commit()
        await session.refresh(hiring_request)
        await session.refresh(employee)

    logger.info("hiring_request_approved", hr_id=hiring_request.id, employee_id=employee.id, user_id=user.id)
    return HiringRequestPublic.model_validate(hiring_request)


@router.post("/requests/{hr_id}/reject", response_model=HiringRequestPublic)
async def reject_hiring_request(
    hr_id: str,
    company_id: str = Query(..., description="Company ID"),
    user: User = Depends(get_current_user),
):
    """Reject hiring request. Requires admin+ role."""
    async with db.async_session_factory() as session:
        await require_company_role(session, company_id, user, CompanyRole.ADMIN)

        hiring_request = await get_hiring_request_in_company(hr_id, company_id)
        if not hiring_request:
            raise NotFoundError("Hiring request not found")

        if hiring_request.status not in [HiringRequestStatus.OPEN.value, HiringRequestStatus.PROPOSED.value]:
            raise ValidationError("Can only reject open or proposed hiring requests")

        # Atomically claim open/proposed -> rejected: a concurrent
        # approve (which claims proposed -> hired and creates the
        # employee) must not be overwritten back to rejected.
        from sqlalchemy import update as _update

        claim = await session.execute(
            _update(HiringRequest)
            .where(
                HiringRequest.id == hr_id,
                HiringRequest.status.in_(
                    [HiringRequestStatus.OPEN.value, HiringRequestStatus.PROPOSED.value]
                ),
            )
            .values(status=HiringRequestStatus.REJECTED.value)
        )
        if claim.rowcount != 1:
            await session.rollback()
            raise ValidationError("Can only reject open or proposed hiring requests")
        await session.commit()
        # hiring_request came from get_hiring_request_in_company's own
        # session (detached); re-read it in this session.
        hiring_request = await session.get(HiringRequest, hr_id)

    logger.info("hiring_request_rejected", hr_id=hiring_request.id, user_id=user.id)
    return HiringRequestPublic.model_validate(hiring_request)


@router.delete("/requests/{hr_id}")
async def delete_hiring_request(
    hr_id: str,
    company_id: str = Query(..., description="Company ID"),
    user: User = Depends(get_current_user),
):
    """Delete hiring request. Requires admin+ role."""
    async with db.async_session_factory() as session:
        await require_company_role(session, company_id, user, CompanyRole.ADMIN)

        hiring_request = await get_hiring_request_in_company(hr_id, company_id)
        if not hiring_request:
            raise NotFoundError("Hiring request not found")

        from sqlalchemy import delete

        stmt = delete(HiringRequest).where(HiringRequest.id == hr_id)
        result = await session.execute(stmt)
        if result.rowcount != 1:
            await session.rollback()
            raise NotFoundError("Hiring request not found")
        await session.commit()

    logger.info("hiring_request_deleted", hr_id=hr_id, user_id=user.id)
    return {"message": "Hiring request deleted"}
