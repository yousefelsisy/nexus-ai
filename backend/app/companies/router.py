"""Companies API.

Permission contract (enforced here, mirrored in every
CompanyPublic.permissions payload for the UI):
- Read: viewer+ of the company.
- Update / archive / unarchive: admin+ (owner or company admin).
- Delete (hard, cascading): admin+ of that company. Member/viewer
  get 403, non-members get the IDOR-safe 404, and no company role
  grants anything in another company. The instance (global) admin
  has full OWNER-level permission in every company.
- Archive is the reversible soft state (POST /{id}/archive or
  PATCH status); DELETE removes the company and its data for good.
"""

from datetime import datetime

import structlog
from fastapi import APIRouter, Depends, status
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import delete as sa_delete
from sqlalchemy import or_, select
from sqlalchemy import update as sa_update

from app import db
from app.auth import get_current_user
from app.collab.permissions import parse_role, require_company_role, role_permissions
from app.db import User
from app.errors import NotFoundError, ValidationError
from app.models.company import Company, CompanyStatus
from app.models.membership import CompanyMembership, CompanyRole
from app.number_validation import MoneyOrNone
from app.text_validation import OptionalMultilineText, clean_display_name

logger = structlog.get_logger()

router = APIRouter(prefix="/companies", tags=["companies"])


# --- Pydantic Models ---


class CompanyCreate(BaseModel):
    # extra="forbid": a mistyped field name must 422, not be
    # silently ignored while a default takes its place
    # (cycle hunt 2026-12-30 23:33, backend).
    model_config = ConfigDict(protected_namespaces=(), extra="forbid")

    name: str = Field(min_length=1, max_length=255)
    # Same cap as CompanyUpdate: create previously accepted unbounded
    # descriptions (200k chars stored) that update then rejected.
    description: OptionalMultilineText = Field(default=None, max_length=5000)
    # Accepted at create too: sending it used to be silently ignored,
    # so the company started uncapped (cycle hunt 2026-12-30 23:33).
    monthly_budget_usd: MoneyOrNone

    @field_validator("name")
    @classmethod
    def validate_name(cls, v: str) -> str:
        return clean_display_name(v)

    @field_validator("monthly_budget_usd")
    @classmethod
    def validate_budget(cls, v: float | None) -> float | None:
        if v is not None and v < 0:
            raise ValueError("Budget cannot be negative")
        return v


class CompanyUpdate(BaseModel):
    # extra="forbid": a mistyped field name must 422, not be
    # silently ignored while a default takes its place
    # (cycle hunt 2026-12-30 23:33, backend).
    model_config = ConfigDict(protected_namespaces=(), extra="forbid")

    name: str | None = Field(default=None, max_length=255)
    description: OptionalMultilineText = Field(default=None, max_length=5000)
    status: str | None = Field(default=None, max_length=32)
    monthly_budget_usd: MoneyOrNone

    @field_validator("name")
    @classmethod
    def validate_name(cls, v: str | None) -> str | None:
        return clean_display_name(v) if v is not None else v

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
    # UI contract: the same permission matrix the backend enforces,
    # so the frontend shows/hides actions (incl. Delete company)
    # without re-deriving rules from my_role. Owner/admin get every
    # flag true for their own company; member/viewer do not.
    permissions: dict[str, bool] = Field(default_factory=dict)
    can_delete_company: bool = False
    can_update_company: bool = False
    # Only on the DELETE response: the row is gone, status reads
    # "deleted", and deleted_counts reports the cascade per table
    # (plus projects_unlinked: user projects survive, unlinked).
    deleted: bool = False
    deleted_counts: dict[str, int] | None = None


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


def _company_public(company: Company, my_role: str, **extra) -> CompanyPublic:
    role = parse_role(my_role)
    permissions = role_permissions(role)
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
        my_role=role.value,
        permissions=permissions,
        can_delete_company=permissions["can_delete_company"],
        can_update_company=permissions["can_update_company"],
        **extra,
    )


async def get_user_companies_with_role(user: User) -> list[CompanyPublic]:
    """All companies the user can access (owned + member), oldest first.

    One query. The old path ran accessible_company_ids (2 queries,
    set-ordered), then a company query with no ORDER BY, then one
    membership query per company, holding the session open through
    all of it. Under several devices that held pool connections long
    enough to queue other requests, and the list order changed
    between loads. Stable order + one round trip fixes both.
    """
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
                    # Instance (global) admin sees every company.
                    bool(getattr(user, "is_admin", False)),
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
            or getattr(user, "is_admin", False)
            else parse_role(membership_role).value
        )
        result.append(_company_public(company, my_role))
    return result


async def get_company_with_role(company_id: str, user: User) -> CompanyPublic | None:
    """Get company by ID with user's role. Returns None if no access."""
    async with db.async_session_factory() as session:
        company = await session.get(Company, company_id)
        if not company:
            return None
        if company.owner_user_id == user.id or getattr(user, "is_admin", False):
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
            my_role = parse_role(membership.role).value
        return _company_public(company, my_role)


# --- Hard-delete cascade ---

# Tables that must never be cascade-deleted with a company: user
# accounts, and user-owned projects (unlinked instead, folder and
# row survive — deleting a company must not destroy a project).
_PRESERVE_TABLES = {"users", "projects"}


def _all_tables():
    """Every mapped table, importing model modules that app.db does
    not import itself so the cascade cannot miss a table just
    because its router was not loaded yet."""
    import importlib

    for module in (
        "app.features7.models",
        "app.models.agent_action_log",
        "app.models.board_card",
        "app.models.chat",
        "app.models.department",
        "app.models.hiring_request",
        "app.models.proposal",
        "app.models.skill",
    ):
        importlib.import_module(module)
    from app.db import Base

    # Not sorted_tables: FK cycles (task<->approval etc.) make
    # SQLAlchemy warn and return an arbitrary order; the
    # cascade computes its own delete order below.
    return list(Base.metadata.tables.values())


async def _delete_company_cascade(session, company_id: str) -> tuple[dict[str, int], list[str]]:
    """Delete every row belonging to the company, in one transaction
    (caller commits). Returns (counts per table, MCP secret refs to
    drop from the secret store after commit).

    Generic over the schema: a row belongs to the company when its
    company_id matches or it (transitively) references a row that
    does — chat messages via threads, skill usages via employees,
    and so on — so a future company-scoped table is covered without
    editing this function. Rows in other companies that merely
    reference a deleted row through a nullable FK are unlinked by
    the null-out pass; non-nullable references are company data by
    construction and are collected.
    """
    tables = _all_tables()
    by_name = {t.name: t for t in tables}

    # MCP secrets live outside the DB; collect refs before deleting.
    secret_refs: list[str] = []
    mcp = by_name.get("mcp_servers")
    if mcp is not None and "secret_ref" in mcp.c:
        rows = (
            await session.execute(
                select(mcp.c.secret_ref).where(
                    mcp.c.company_id == company_id, mcp.c.secret_ref.is_not(None)
                )
            )
        ).all()
        secret_refs = [r[0] for r in rows if r[0]]

    # Projects survive unlinked.
    counts: dict[str, int] = {}
    projects = by_name.get("projects")
    if projects is not None:
        result = await session.execute(
            sa_update(projects)
            .where(projects.c.company_id == company_id)
            .values(company_id=None)
        )
        if result.rowcount:
            counts["projects_unlinked"] = result.rowcount

    # Collect ids per table until stable (transitive FK closure).
    ids: dict[str, set] = {"companies": {company_id}}
    changed = True
    while changed:
        changed = False
        for table in tables:
            if table.name in _PRESERVE_TABLES or table.name == "companies":
                continue
            pk = list(table.primary_key.columns)
            if len(pk) != 1:
                continue
            conditions = []
            if "company_id" in table.c:
                conditions.append(table.c.company_id == company_id)
            for column in table.columns:
                for fk in column.foreign_keys:
                    ref_table = fk.column.table.name
                    if ids.get(ref_table):
                        conditions.append(column.in_(ids[ref_table]))
            if not conditions:
                continue
            found = {
                row[0]
                for row in (
                    await session.execute(select(pk[0]).where(or_(*conditions)))
                ).all()
            }
            if not found <= ids.get(table.name, set()):
                ids.setdefault(table.name, set()).update(found)
                changed = True

    # Null out nullable FKs pointing at rows about to be deleted.
    # Breaks reference cycles (task <-> approval, employee <->
    # department, employee manager chains) that no delete order
    # satisfies, and unlinks surviving rows in other companies.
    for table in tables:
        if table.name == "companies":
            continue
        pk = list(table.primary_key.columns)
        for column in table.columns:
            if not column.nullable:
                continue
            for fk in column.foreign_keys:
                ref_table = fk.column.table.name
                if ids.get(ref_table):
                    await session.execute(
                        sa_update(table)
                        .where(column.in_(ids[ref_table]))
                        .values({column.key: None})
                    )

    # Delete children before parents. Order from non-nullable FK
    # dependencies only (nullable FKs were nulled above, which
    # breaks the task<->approval / employee<->department cycles
    # that make a plain sorted_tables order unreliable).
    nodes = {name for name, table_ids in ids.items() if table_ids}
    before: dict[str, set[str]] = {name: set() for name in nodes}
    for table in tables:
        if table.name not in nodes:
            continue
        for column in table.columns:
            if column.nullable:
                continue
            for fk in column.foreign_keys:
                ref = fk.column.table.name
                if ref in nodes and ref != table.name:
                    before[table.name].add(ref)  # table before ref
    order: list[str] = []
    remaining = dict(before)
    while remaining:
        # A table can go once nothing remaining must precede it.
        preceded = set().union(*remaining.values()) if remaining else set()
        ready = sorted(name for name in remaining if name not in preceded)
        if not ready:  # non-nullable cycle: should not exist; bail deterministically
            ready = [sorted(remaining)[0]]
        for name in ready:
            order.append(name)
            del remaining[name]
    by_name = {t.name: t for t in tables}
    for name in order:
        table = by_name[name]
        if table.name in _PRESERVE_TABLES:
            continue
        table_ids = ids.get(table.name)
        if not table_ids:
            continue
        pk = next(iter(table.primary_key.columns))
        result = await session.execute(sa_delete(table).where(pk.in_(table_ids)))
        if result.rowcount:
            counts[table.name] = result.rowcount
    return counts, secret_refs


# --- Endpoints ---


@router.post("", response_model=CompanyPublic, status_code=status.HTTP_201_CREATED)
async def create_company(company_in: CompanyCreate, user: User = Depends(get_current_user)):
    """Create a new company. Also creates owner membership row."""
    async with db.async_session_factory() as session:
        company = Company(
            owner_user_id=user.id,
            name=company_in.name,
            description=company_in.description,
            monthly_budget_usd=company_in.monthly_budget_usd,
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
    return _company_public(company, CompanyRole.OWNER.value)


@router.get("", response_model=list[CompanyPublic])
async def list_companies(user: User = Depends(get_current_user)):
    """List all companies user has access to (owned + member) with my_role field."""
    return await get_user_companies_with_role(user)


@router.get("/{company_id}", response_model=CompanyPublic)
async def get_company(company_id: str, user: User = Depends(get_current_user)):
    """Get company by ID. Viewer+ readable incl my_role/permissions."""
    async with db.async_session_factory() as session:
        # Verify viewer+ access (IDOR-safe)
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
    """Update company (incl. archive/unarchive via status). Admin+."""
    async with db.async_session_factory() as session:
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
                raise ValidationError("Invalid company status")
            company.status = company_in.status
            if company_in.status == CompanyStatus.ARCHIVED.value:
                from app.archived_guard import freeze_inflight_work

                await freeze_inflight_work(session, company_id)
        if "monthly_budget_usd" in fields:
            company.monthly_budget_usd = company_in.monthly_budget_usd

        session.add(company)
        await session.commit()
        await session.refresh(company)

    logger.info("company_updated", company_id=company.id, user_id=user.id)
    from app.project_data import refresh_instance_data_file

    await refresh_instance_data_file()

    company_public = await get_company_with_role(company_id, user)
    if not company_public:
        # Deleted by a concurrent request after our commit.
        raise NotFoundError("Company not found")
    return company_public


@router.post("/{company_id}/archive", response_model=CompanyPublic)
async def archive_company(company_id: str, user: User = Depends(get_current_user)):
    """Archive (soft delete, reversible via PATCH status). Admin+.

    Kept distinct from DELETE so the UI can offer both: archive
    hides/locks the company but keeps its data; DELETE removes it.
    """
    async with db.async_session_factory() as session:
        await require_company_role(session, company_id, user, CompanyRole.ADMIN)
        company = await session.get(Company, company_id)
        if not company:
            raise NotFoundError("Company not found")
        company.status = CompanyStatus.ARCHIVED.value
        from app.archived_guard import freeze_inflight_work

        await freeze_inflight_work(session, company_id)
        session.add(company)
        await session.commit()
        await session.refresh(company)

    logger.info("company_archived", company_id=company.id, user_id=user.id)
    from app.project_data import refresh_instance_data_file

    await refresh_instance_data_file()
    company_public = await get_company_with_role(company_id, user)
    if not company_public:
        # Deleted by a concurrent request after our commit; without
        # this guard the None response became a 500.
        raise NotFoundError("Company not found")
    return company_public


@router.delete("/{company_id}", response_model=CompanyPublic)
async def delete_company(company_id: str, user: User = Depends(get_current_user)):
    """Permanently delete the company and all of its data. Admin+.

    Owner and company admin may delete their own company;
    member/viewer get 403 and non-members the IDOR-safe 404.
    Employees, tasks, chats, memories, boards, memberships,
    invites, office layout, company skills/MCP servers (and their
    stored secrets) and every other company-scoped row are removed
    in one transaction. User accounts, provider connections and
    user projects survive (projects are unlinked, folders kept).
    The response is the deleted company's snapshot with
    status="deleted", deleted=true and per-table deleted_counts.
    """
    async with db.async_session_factory() as session:
        membership = await require_company_role(
            session, company_id, user, CompanyRole.ADMIN
        )
        company = await session.get(Company, company_id)
        if not company:
            raise NotFoundError("Company not found")
        snapshot = _company_public(company, membership.role)
        counts, secret_refs = await _delete_company_cascade(session, company_id)
        if counts.get("companies", 0) != 1:
            # A concurrent delete already removed the company after
            # our membership/existence checks; only the request that
            # actually deletes the company row may report success
            # (and purge its secrets).
            await session.rollback()
            raise NotFoundError("Company not found")
        await session.commit()

    # Secrets go only after the DB commit succeeds.
    if secret_refs:
        from app.secret_store import delete_secret

        for ref in secret_refs:
            delete_secret(ref)

    logger.info(
        "company_deleted", company_id=company_id, user_id=user.id, counts=counts
    )
    from app.project_data import refresh_instance_data_file

    await refresh_instance_data_file()

    snapshot.status = "deleted"
    snapshot.deleted = True
    snapshot.deleted_counts = counts
    return snapshot
