"""Role-based permission matrix for company collaboration."""

from enum import IntEnum

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import User
from app.errors import NotFoundError, PermissionDeniedError
from app.models.company import Company
from app.models.membership import CompanyMembership, CompanyRole


class RoleRank(IntEnum):
    VIEWER = 1
    MEMBER = 2
    ADMIN = 3
    OWNER = 4

    @classmethod
    def from_role(cls, role: str) -> "RoleRank":
        try:
            return cls[role.upper()]
        except KeyError:
            return cls.VIEWER


# Permission matrix: minimum role required for each action
# True means the role at that index or higher has permission

# Read permissions
CAN_READ = {
    CompanyRole.VIEWER: True,
    CompanyRole.MEMBER: True,
    CompanyRole.ADMIN: True,
    CompanyRole.OWNER: True,
}

# Write permissions for tasks/memory/office
CAN_WRITE_TASKS = {
    CompanyRole.VIEWER: False,
    CompanyRole.MEMBER: True,
    CompanyRole.ADMIN: True,
    CompanyRole.OWNER: True,
}

CAN_WRITE_MEMORY = {
    CompanyRole.VIEWER: False,
    CompanyRole.MEMBER: True,
    CompanyRole.ADMIN: True,
    CompanyRole.OWNER: True,
}

CAN_WRITE_OFFICE = {
    CompanyRole.VIEWER: False,
    CompanyRole.MEMBER: True,
    CompanyRole.ADMIN: True,
    CompanyRole.OWNER: True,
}

# Manage permissions (admin+)
CAN_MANAGE_EMPLOYEES = {
    CompanyRole.VIEWER: False,
    CompanyRole.MEMBER: False,
    CompanyRole.ADMIN: True,
    CompanyRole.OWNER: True,
}

CAN_MANAGE_TOOLS = {
    CompanyRole.VIEWER: False,
    CompanyRole.MEMBER: False,
    CompanyRole.ADMIN: True,
    CompanyRole.OWNER: True,
}

CAN_MANAGE_BUDGETS = {
    CompanyRole.VIEWER: False,
    CompanyRole.MEMBER: False,
    CompanyRole.ADMIN: True,
    CompanyRole.OWNER: True,
}

CAN_MANAGE_INVITES = {
    CompanyRole.VIEWER: False,
    CompanyRole.MEMBER: False,
    CompanyRole.ADMIN: True,
    CompanyRole.OWNER: True,
}

# Owner/admin permissions: a company admin has full permissions
# over the company's own resources, including managing other
# admins and deleting the company. The owner row itself stays
# protected (cannot be demoted/removed; see collab router).
# The instance (global) admin — the first account, User.is_admin —
# is the owner of the whole install and has full OWNER-level
# permission in EVERY company, member or not, so they can never be
# locked out of their own project. Company roles alone still grant
# nothing in any other company.
CAN_MANAGE_ADMINS = {
    CompanyRole.VIEWER: False,
    CompanyRole.MEMBER: False,
    CompanyRole.ADMIN: True,
    CompanyRole.OWNER: True,
}

CAN_DELETE_COMPANY = {
    CompanyRole.VIEWER: False,
    CompanyRole.MEMBER: False,
    CompanyRole.ADMIN: True,
    CompanyRole.OWNER: True,
}


def has_permission(role: CompanyRole, permission_map: dict[CompanyRole, bool]) -> bool:
    """Check if a role has a specific permission."""
    return permission_map.get(role, False)


def parse_role(value: str | None) -> CompanyRole:
    """Stored role -> CompanyRole, least-privilege on garbage.

    A corrupt/legacy role string used to raise ValueError out of
    CompanyRole(...) and 500 every company page for that member.
    Unknown roles read as viewer until an admin fixes the row.
    """
    try:
        return CompanyRole((value or "").strip().lower())
    except ValueError:
        return CompanyRole.VIEWER


def role_permissions(role: CompanyRole) -> dict[str, bool]:
    """UI-discoverable permission flags for a company role.

    Serialized on every CompanyPublic so the frontend can show or
    hide actions (delete company, manage members, ...) from the
    same matrix the backend enforces, instead of re-deriving it
    from my_role and drifting.
    """
    admin_plus = RoleRank.from_role(role.value) >= RoleRank.ADMIN
    member_plus = RoleRank.from_role(role.value) >= RoleRank.MEMBER
    return {
        "can_read": has_permission(role, CAN_READ),
        "can_write": member_plus,
        "can_manage_employees": has_permission(role, CAN_MANAGE_EMPLOYEES),
        "can_manage_tools": has_permission(role, CAN_MANAGE_TOOLS),
        "can_manage_budgets": has_permission(role, CAN_MANAGE_BUDGETS),
        "can_manage_invites": has_permission(role, CAN_MANAGE_INVITES),
        "can_manage_admins": has_permission(role, CAN_MANAGE_ADMINS),
        "can_update_company": admin_plus,
        "can_archive_company": admin_plus,
        "can_delete_company": has_permission(role, CAN_DELETE_COMPANY),
    }


async def get_membership(session: AsyncSession, company_id: str, user_id: str) -> CompanyMembership | None:
    """Get membership record for a user in a company."""
    stmt = select(CompanyMembership).where(
        CompanyMembership.company_id == company_id, CompanyMembership.user_id == user_id
    )
    result = await session.execute(stmt)
    return result.scalar_one_or_none()


async def _is_global_admin(session: AsyncSession, user_id: str) -> bool:
    user = await session.get(User, user_id)
    return bool(user and user.is_admin)


async def get_user_role_in_company(session: AsyncSession, company_id: str, user_id: str) -> CompanyRole | None:
    """Get the effective role of a user in a company.

    Owner of the company row counts as OWNER even without membership
    row (back-compat), and so does the instance (global) admin in
    every company.
    """
    company = await session.get(Company, company_id)
    if not company:
        return None
    if company.owner_user_id == user_id or await _is_global_admin(session, user_id):
        return CompanyRole.OWNER

    # Check membership
    membership = await get_membership(session, company_id, user_id)
    if membership:
        return parse_role(membership.role)

    return None


async def require_company_role(
    session: AsyncSession, company_id: str, user: User, min_role: CompanyRole
) -> CompanyMembership:
    """Require that the user has at least the minimum role in the company.

    Raises:
        NotFoundError: If user is not a member (IDOR-safe per SEC-062)
        PermissionDeniedError: If user has insufficient role
    """
    company = await session.get(Company, company_id)
    if company and (
        company.owner_user_id == user.id or getattr(user, "is_admin", False)
    ):
        # Pseudo-membership for the company owner and for the
        # instance (global) admin, who has full permission in
        # every company.
        return CompanyMembership(
            id="owner",
            company_id=company_id,
            user_id=user.id,
            role=CompanyRole.OWNER.value,
        )

    membership = await get_membership(session, company_id, user.id)
    if not membership:
        # IDOR-safe: return 404 for non-members (don't leak company existence)
        raise NotFoundError("Company not found")

    user_role = parse_role(membership.role)
    if RoleRank.from_role(user_role.value) < RoleRank.from_role(min_role.value):
        raise PermissionDeniedError(f"Requires {min_role.value} role or higher")

    return membership


async def accessible_company_ids(session: AsyncSession, user_id: str) -> list[str]:
    """All company IDs the user can access (owned + member).

    The instance (global) admin can access every company.
    """
    if await _is_global_admin(session, user_id):
        rows = await session.execute(
            select(Company.id).order_by(Company.created_at.asc(), Company.id.asc())
        )
        return [row[0] for row in rows.all()]
    # Owned companies
    owned_stmt = select(Company.id).where(Company.owner_user_id == user_id)
    owned_result = await session.execute(owned_stmt)
    owned_ids = [row[0] for row in owned_result.all()]

    # Member companies
    member_stmt = select(CompanyMembership.company_id).where(CompanyMembership.user_id == user_id)
    member_result = await session.execute(member_stmt)
    member_ids = [row[0] for row in member_result.all()]

    # Combine and deduplicate, preserving query order. A set made
    # list order change between loads (pages reshuffled / the
    # selected company jumped), which read as data disappearing.
    seen: set[str] = set()
    all_ids = []
    for cid in owned_ids + member_ids:
        if cid not in seen:
            seen.add(cid)
            all_ids.append(cid)
    return all_ids


# Convenience functions for specific permissions
async def can_read_company(session: AsyncSession, company_id: str, user_id: str) -> bool:
    role = await get_user_role_in_company(session, company_id, user_id)
    return role is not None and has_permission(role, CAN_READ)


async def can_write_tasks(session: AsyncSession, company_id: str, user_id: str) -> bool:
    role = await get_user_role_in_company(session, company_id, user_id)
    return role is not None and has_permission(role, CAN_WRITE_TASKS)


async def can_write_memory(session: AsyncSession, company_id: str, user_id: str) -> bool:
    role = await get_user_role_in_company(session, company_id, user_id)
    return role is not None and has_permission(role, CAN_WRITE_MEMORY)


async def can_write_office(session: AsyncSession, company_id: str, user_id: str) -> bool:
    role = await get_user_role_in_company(session, company_id, user_id)
    return role is not None and has_permission(role, CAN_WRITE_OFFICE)


async def can_manage_employees(session: AsyncSession, company_id: str, user_id: str) -> bool:
    role = await get_user_role_in_company(session, company_id, user_id)
    return role is not None and has_permission(role, CAN_MANAGE_EMPLOYEES)


async def can_manage_tools(session: AsyncSession, company_id: str, user_id: str) -> bool:
    role = await get_user_role_in_company(session, company_id, user_id)
    return role is not None and has_permission(role, CAN_MANAGE_TOOLS)


async def can_manage_budgets(session: AsyncSession, company_id: str, user_id: str) -> bool:
    role = await get_user_role_in_company(session, company_id, user_id)
    return role is not None and has_permission(role, CAN_MANAGE_BUDGETS)


async def can_manage_invites(session: AsyncSession, company_id: str, user_id: str) -> bool:
    role = await get_user_role_in_company(session, company_id, user_id)
    return role is not None and has_permission(role, CAN_MANAGE_INVITES)


async def can_manage_admins(session: AsyncSession, company_id: str, user_id: str) -> bool:
    role = await get_user_role_in_company(session, company_id, user_id)
    return role is not None and has_permission(role, CAN_MANAGE_ADMINS)


async def can_delete_company(session: AsyncSession, company_id: str, user_id: str) -> bool:
    role = await get_user_role_in_company(session, company_id, user_id)
    return role is not None and has_permission(role, CAN_DELETE_COMPANY)
