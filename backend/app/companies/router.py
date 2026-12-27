from datetime import datetime

import structlog
from fastapi import APIRouter, Depends, status
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import select

from app import db
from app.auth import get_current_user
from app.collab.permissions import require_company_role
from app.db import User
from app.errors import (
    NotFoundError,
)
from app.models.company import Company, CompanyStatus
from app.models.membership import CompanyMembership, CompanyRole

logger = structlog.get_logger()

router = APIRouter(prefix="/companies", tags=["companies"])


# --- Pydantic Models ---


class CompanyCreate(BaseModel):
    model_config = ConfigDict(protected_namespaces=())

    name: str = Field(min_length=1, max_length=255)
    description: str | None = None

    @field_validator("name")
    @classmethod
    def validate_name(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("Name cannot be empty")
        return v.strip()


class CompanyUpdate(BaseModel):
    model_config = ConfigDict(protected_namespaces=())

    name: str | None = Field(default=None, max_length=255)
    description: str | None = Field(default=None, max_length=5000)
    status: str | None = Field(default=None, max_length=32)
    monthly_budget_usd: float | None = Field(default=None, ge=0, allow_inf_nan=False)

    @field_validator("name")
    @classmethod
    def validate_name(cls, v: str) -> str:
        if v is not None and not v.strip():
            raise ValueError("Name cannot be empty")
        return v.strip() if v else v

    @field_validator("monthly_budget_usd")
    @classmethod
    def validate_budget(cls, v: float | None) -> float | None:
        if v is not None and v < 0:
            raise ValueError("Budget cannot be negative")
        return v


class CompanyPublic(BaseModel):
    model_config = ConfigDict(protected_namespaces=(), from_attributes=True)

    id: str
    name: str
    description: str | None = None
    status: str
    monthly_budget_usd: float | None = None
    current_month_costs_usd: float = 0.0
    total_costs_usd: float = 0.0
    created_at: datetime
    updated_at: datetime
    my_role: str  # owner, admin, member, viewer


class CompanyListResponse(BaseModel):
    model_config = ConfigDict(protected_namespaces=())

    companies: list[CompanyPublic]


# For backward compatibility with existing tests
class CompanyPublicLegacy(BaseModel):
    model_config = ConfigDict(protected_namespaces=(), from_attributes=True)

    id: str
    name: str
    description: str | None = None
    status: str
    monthly_budget_usd: float | None = None
    current_month_costs_usd: float = 0.0
    total_costs_usd: float = 0.0
    created_at: datetime
    updated_at: datetime


# --- Helper Functions ---


async def get_user_companies_with_role(user: User) -> list[CompanyPublic]:
    """All companies the user can access (owned + member), oldest first.

    One query. The old path ran accessible_company_ids (2 queries,
    set-ordered), then a company query with no ORDER BY, then one
    membership query per company, holding the session open through
    all of it. Under several devices that held pool connections long
    enough to queue other requests, and the list order changed
    between loads. Stable order + one round trip fixes both.
    """
    from sqlalchemy import or_

    async with db.async_session_factory() as session:
        stmt = (
            select(Company, CompanyMembership.role)
            .outerjoin(
                CompanyMembership,
                (CompanyMembership.company_id == Company.id)
                & (CompanyMembership.user_id == user.id),
            )
            .where(
                or_(
                    Company.owner_user_id == user.id,
                    CompanyMembership.user_id == user.id,
                )
            )
        )
        # created_at has one-second precision in SQLite, so companies
        # created in the same second need the rowid tiebreak to keep
        # insertion order; UUID order looked random and reshuffled
        # the page. Other dialects fall back to id (still stable).
        if session.bind is not None and session.bind.dialect.name == "sqlite":
            from sqlalchemy import text as _text

            stmt = stmt.order_by(Company.created_at.asc(), _text("companies.rowid ASC"))
        else:
            stmt = stmt.order_by(Company.created_at.asc(), Company.id.asc())
        rows = (await session.execute(stmt)).all()
    seen: set[str] = set()
    result: list[CompanyPublic] = []
    for company, membership_role in rows:
        if company.id in seen:  # duplicate membership rows, if any
            continue
        seen.add(company.id)
        my_role = (
            CompanyRole.OWNER.value
            if company.owner_user_id == user.id
            else (membership_role or CompanyRole.MEMBER.value)
        )
        result.append(
            CompanyPublic(
                id=company.id,
                name=company.name,
                description=company.description,
                status=company.status,
                monthly_budget_usd=company.monthly_budget_usd,
                current_month_costs_usd=company.current_month_costs_usd,
                total_costs_usd=company.total_costs_usd,
                created_at=company.created_at,
                updated_at=company.updated_at,
                my_role=my_role,
            )
        )
    return result


async def get_company_with_role(company_id: str, user: User) -> CompanyPublic | None:
    """Get company by ID with user's role. Returns None if no access."""
    async with db.async_session_factory() as session:
        company = await session.get(Company, company_id)
        if not company:
            return None
        if company.owner_user_id == user.id:
            my_role = CompanyRole.OWNER.value
        else:
            membership = (
                await session.execute(
                    select(CompanyMembership).where(
                        CompanyMembership.company_id == company_id,
                        CompanyMembership.user_id == user.id,
                    )
                )
            ).scalar_one_or_none()
            if not membership:
                return None
            my_role = membership.role
        return CompanyPublic(
            id=company.id,
            name=company.name,
            description=company.description,
            status=company.status,
            monthly_budget_usd=company.monthly_budget_usd,
            current_month_costs_usd=company.current_month_costs_usd,
            total_costs_usd=company.total_costs_usd,
            created_at=company.created_at,
            updated_at=company.updated_at,
            my_role=my_role,
        )


# --- Endpoints ---


@router.post("", response_model=CompanyPublic, status_code=status.HTTP_201_CREATED)
async def create_company(company_in: CompanyCreate, user: User = Depends(get_current_user)):
    """Create a new company. Also creates owner membership row."""
    async with db.async_session_factory() as session:
        company = Company(
            owner_user_id=user.id,
            name=company_in.name,
            description=company_in.description,
        )
        session.add(company)
        await session.flush()  # Get company.id

        # Create owner membership row
        membership = CompanyMembership(
            company_id=company.id,
            user_id=user.id,
            role=CompanyRole.OWNER.value,
            invited_by=None,
        )
        session.add(membership)

        await session.commit()
        await session.refresh(company)

    logger.info("company_created", company_id=company.id, user_id=user.id)
    from app.project_data import refresh_instance_data_file

    await refresh_instance_data_file()
    return CompanyPublic(
        id=company.id,
        name=company.name,
        description=company.description,
        status=company.status,
        monthly_budget_usd=company.monthly_budget_usd,
        current_month_costs_usd=company.current_month_costs_usd,
        total_costs_usd=company.total_costs_usd,
        created_at=company.created_at,
        updated_at=company.updated_at,
        my_role=CompanyRole.OWNER.value,
    )


@router.get("", response_model=list[CompanyPublic])
async def list_companies(user: User = Depends(get_current_user)):
    """List all companies user has access to (owned + member) with my_role field."""
    return await get_user_companies_with_role(user)


@router.get("/{company_id}", response_model=CompanyPublic)
async def get_company(company_id: str, user: User = Depends(get_current_user)):
    """Get company by ID. Member+ readable incl my_role."""
    async with db.async_session_factory() as session:
        # Verify member+ access (IDOR-safe)
        await require_company_role(session, company_id, user, CompanyRole.VIEWER)
    company_public = await get_company_with_role(company_id, user)
    if not company_public:
        raise NotFoundError("Company not found")
    return company_public


@router.patch("/{company_id}", response_model=CompanyPublic)
async def update_company(
    company_id: str,
    company_in: CompanyUpdate,
    user: User = Depends(get_current_user),
):
    """Update company. Requires admin+ role."""
    async with db.async_session_factory() as session:
        # Verify admin+ role
        await require_company_role(session, company_id, user, CompanyRole.ADMIN)

        company = await session.get(Company, company_id)
        if not company:
            raise NotFoundError("Company not found")

        fields = company_in.model_fields_set
        if company_in.name is not None:
            company.name = company_in.name
        if "description" in fields:
            company.description = company_in.description
        if company_in.status is not None:
            if company_in.status not in [st.value for st in CompanyStatus]:
                from app.errors import ValidationError

                raise ValidationError("Invalid company status")
            # Archiving/unarchiving is owner-only (DELETE endpoint);
            # a company admin must not bypass it through PATCH.
            if (
                company_in.status == CompanyStatus.ARCHIVED.value
                or company.status == CompanyStatus.ARCHIVED.value
            ) and company_in.status != company.status:
                await require_company_role(session, company_id, user, CompanyRole.OWNER)
            company.status = company_in.status
        if "monthly_budget_usd" in fields:
            company.monthly_budget_usd = company_in.monthly_budget_usd

        session.add(company)
        await session.commit()
        await session.refresh(company)

    logger.info("company_updated", company_id=company.id, user_id=user.id)
    from app.project_data import refresh_instance_data_file

    await refresh_instance_data_file()

    # Get updated company with role
    company_public = await get_company_with_role(company_id, user)
    return company_public


@router.delete("/{company_id}", response_model=CompanyPublic)
async def archive_company(company_id: str, user: User = Depends(get_current_user)):
    """Archive (soft delete) company. Owner only."""
    async with db.async_session_factory() as session:
        # Verify owner role
        await require_company_role(session, company_id, user, CompanyRole.OWNER)

        company = await session.get(Company, company_id)
        if not company:
            raise NotFoundError("Company not found")

        company.status = CompanyStatus.ARCHIVED.value

        session.add(company)
        await session.commit()
        await session.refresh(company)

    logger.info("company_archived", company_id=company.id, user_id=user.id)
    from app.project_data import refresh_instance_data_file

    await refresh_instance_data_file()

    company_public = await get_company_with_role(company_id, user)
    return company_public
