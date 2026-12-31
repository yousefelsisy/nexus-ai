"""Collaboration API endpoints: memberships, invites, and audit events."""

import hashlib
import secrets
from datetime import UTC, datetime, timedelta
from typing import Annotated

import structlog
from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, BeforeValidator, ConfigDict, field_validator
from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app import db
from app.auth import get_current_user
from app.collab.permissions import (
    RoleRank,
    can_manage_admins,
    parse_role,
    require_company_role,
)
from app.db import User
from app.errors import (
    NotFoundError,
    PermissionDeniedError,
    ValidationError,
)
from app.models.company import Company
from app.models.membership import (
    CompanyInvite,
    CompanyMembership,
    CompanyRole,
    MembershipEvent,
)
from app.number_validation import reject_bool

logger = structlog.get_logger()

router = APIRouter(prefix="/companies", tags=["collaboration"])


# --- Pydantic Models ---


class MemberPublic(BaseModel):
    model_config = ConfigDict(protected_namespaces=(), from_attributes=True)

    id: str  # membership id
    user_id: str
    email: str
    name: str | None = None
    role: str
    invited_by: str | None = None
    created_at: datetime
    updated_at: datetime


class MemberListResponse(BaseModel):
    model_config = ConfigDict(protected_namespaces=())

    members: list[MemberPublic]
    my_role: str


class InviteCreate(BaseModel):
    # extra="forbid": a typo'd field (e.g. expires_in_hours) must 422,
    # not silently fall back to the 72h / 1-use defaults.
    model_config = ConfigDict(protected_namespaces=(), extra="forbid")

    role: str = CompanyRole.MEMBER.value
    expiry_hours: Annotated[int, BeforeValidator(reject_bool)] = 72
    max_uses: Annotated[int, BeforeValidator(reject_bool)] = 1

    @field_validator("role")
    @classmethod
    def validate_role(cls, v: str) -> str:
        valid_roles = [r.value for r in CompanyRole if r != CompanyRole.OWNER]
        if v not in valid_roles:
            raise ValueError(f"Invalid role. Must be one of: {', '.join(valid_roles)}")
        return v

    @field_validator("expiry_hours")
    @classmethod
    def validate_expiry(cls, v: int) -> int:
        if v < 1 or v > 8760:  # max 1 year
            raise ValueError("expiry_hours must be between 1 and 8760")
        return v

    @field_validator("max_uses")
    @classmethod
    def validate_max_uses(cls, v: int) -> int:
        if v < 1 or v > 100:
            raise ValueError("max_uses must be between 1 and 100")
        return v


class InviteCreateResponse(BaseModel):
    model_config = ConfigDict(protected_namespaces=())

    invite: "InvitePublic"
    code: str  # plaintext code returned ONCE


class InvitePublic(BaseModel):
    model_config = ConfigDict(protected_namespaces=(), from_attributes=True)

    id: str
    company_id: str
    role: str
    created_by: str
    expires_at: datetime
    max_uses: int
    use_count: int
    revoked: bool
    created_at: datetime


class JoinInviteRequest(BaseModel):
    # extra="forbid": a mistyped field name must 422, not be
    # silently ignored while a default takes its place
    # (cycle hunt 2026-12-30 23:33, backend).
    model_config = ConfigDict(protected_namespaces=(), extra="forbid")

    code: str

    @field_validator("code")
    @classmethod
    def validate_code(cls, v: str) -> str:
        if not v or len(v.strip()) < 10 or len(v.strip()) > 200:
            raise ValueError("Invalid invite code")
        return v.strip()


class MemberUpdate(BaseModel):
    # extra="forbid": a mistyped field name must 422, not be
    # silently ignored while a default takes its place
    # (cycle hunt 2026-12-30 23:33, backend).
    model_config = ConfigDict(protected_namespaces=(), extra="forbid")

    role: str

    @field_validator("role")
    @classmethod
    def validate_role(cls, v: str) -> str:
        valid_roles = [r.value for r in CompanyRole]
        if v not in valid_roles:
            raise ValueError(f"Invalid role. Must be one of: {', '.join(valid_roles)}")
        return v


class MembershipEventPublic(BaseModel):
    model_config = ConfigDict(protected_namespaces=(), from_attributes=True)

    id: str
    company_id: str
    actor_user_id: str
    target_user_id: str | None = None
    event_type: str
    detail: str | None = None
    created_at: datetime


# --- Helper Functions ---


def hash_code(code: str) -> str:
    """Hash invite code with SHA256."""
    return hashlib.sha256(code.encode()).hexdigest()


def generate_invite_code() -> str:
    """Generate a secure random invite code."""
    return secrets.token_urlsafe(32)


async def log_membership_event(
    session: AsyncSession,
    company_id: str,
    actor_user_id: str,
    event_type: str,
    target_user_id: str | None = None,
    detail: str | None = None,
) -> MembershipEvent:
    """Create a membership audit event."""
    event = MembershipEvent(
        company_id=company_id,
        actor_user_id=actor_user_id,
        target_user_id=target_user_id,
        event_type=event_type,
        detail=detail,
    )
    session.add(event)
    await session.flush()
    return event


async def get_company_with_role_check(
    session: AsyncSession, company_id: str, user: User, min_role: CompanyRole
) -> Company:
    """Get company and verify user has minimum role.

    Uses require_company_role for IDOR-safe check.
    """
    await require_company_role(session, company_id, user, min_role)
    company = await session.get(Company, company_id)
    if not company:
        raise NotFoundError("Company not found")
    return company


async def get_user_email(session: AsyncSession, user_id: str) -> str | None:
    """Get user email by ID."""
    user = await session.get(User, user_id)
    return user.email if user else None


# --- Members Endpoints ---


@router.get("/{company_id}/members", response_model=MemberListResponse)
async def list_members(
    company_id: str,
    user: User = Depends(get_current_user),
):
    """List all members of a company. Requires member+ role."""
    async with db.async_session_factory() as session:
        # Verify membership (member+)
        await require_company_role(session, company_id, user, CompanyRole.MEMBER)

        # Get memberships with user info
        stmt = (
            select(CompanyMembership, User.email)
            .join(User, CompanyMembership.user_id == User.id)
            .where(CompanyMembership.company_id == company_id)
        )
        result = await session.execute(stmt)
        rows = result.all()

        members = []
        my_role = CompanyRole.MEMBER.value
        for membership, email in rows:
            if membership.user_id == user.id:
                my_role = membership.role
            members.append(
                MemberPublic(
                    id=membership.id,
                    user_id=membership.user_id,
                    email=email,
                    role=membership.role,
                    invited_by=membership.invited_by,
                    created_at=membership.created_at,
                    updated_at=membership.updated_at,
                )
            )

        # Also include owner if not in memberships (back-compat)
        company = await session.get(Company, company_id)
        if company and (
            company.owner_user_id == user.id or getattr(user, "is_admin", False)
        ):
            my_role = CompanyRole.OWNER.value
        if (
            company
            and not any(m.user_id == company.owner_user_id for m in members)
        ):
            owner_email = await get_user_email(session, company.owner_user_id)
            members.append(
                MemberPublic(
                    id="owner",
                    user_id=company.owner_user_id,
                    email=owner_email or "",
                    role=CompanyRole.OWNER.value,
                    invited_by=None,
                    created_at=company.created_at,
                    updated_at=company.updated_at,
                )
            )
            # my_role is the CALLER's role (set above); appending the
            # owner row must not promote every caller to owner.

        return MemberListResponse(members=members, my_role=my_role)


# --- Invites Endpoints ---


@router.post("/{company_id}/invites", response_model=InviteCreateResponse, status_code=status.HTTP_201_CREATED)
async def create_invite(
    company_id: str,
    invite_in: InviteCreate,
    user: User = Depends(get_current_user),
):
    """Create a new invite. Requires admin+ role (admin invites
    included). Returns plaintext code ONCE.
    """
    async with db.async_session_factory() as session:
        # Verify admin+ role
        await require_company_role(session, company_id, user, CompanyRole.ADMIN)

        # Only owner can create admin invites
        if invite_in.role == CompanyRole.ADMIN.value:
            can_manage = await can_manage_admins(session, company_id, user.id)
            if not can_manage:
                raise PermissionDeniedError("Requires admin role or higher to create admin invites")

        # Generate code and hash
        plaintext_code = generate_invite_code()
        code_hash = hash_code(plaintext_code)

        # Create invite
        expires_at = datetime.now(UTC) + timedelta(hours=invite_in.expiry_hours)
        invite = CompanyInvite(
            company_id=company_id,
            code_hash=code_hash,
            role=invite_in.role,
            created_by=user.id,
            expires_at=expires_at,
            max_uses=invite_in.max_uses,
        )
        session.add(invite)
        await session.commit()
        await session.refresh(invite)

        # Audit log
        await log_membership_event(
            session,
            company_id,
            user.id,
            "invite_created",
            target_user_id=None,
            detail=f"Created {invite_in.role} invite (expires {expires_at.isoformat()}, max_uses={invite_in.max_uses})",
        )
        await session.commit()

        logger.info("invite_created", company_id=company_id, invite_id=invite.id, role=invite_in.role, user_id=user.id)

        return InviteCreateResponse(
            invite=InvitePublic.model_validate(invite),
            code=plaintext_code,
        )


@router.get("/{company_id}/invites", response_model=list[InvitePublic])
async def list_invites(
    company_id: str,
    user: User = Depends(get_current_user),
):
    """List all invites for a company. Requires admin+ role. No codes returned."""
    async with db.async_session_factory() as session:
        # Verify admin+ role
        await require_company_role(session, company_id, user, CompanyRole.ADMIN)

        stmt = (
            select(CompanyInvite)
            .where(CompanyInvite.company_id == company_id)
            .order_by(CompanyInvite.created_at.desc())
        )
        result = await session.execute(stmt)
        invites = result.scalars().all()

        return [InvitePublic.model_validate(invite) for invite in invites]


@router.delete("/{company_id}/invites/{invite_id}", response_model=InvitePublic)
async def revoke_invite(
    company_id: str,
    invite_id: str,
    user: User = Depends(get_current_user),
):
    """Revoke an invite. Requires admin+ role."""
    async with db.async_session_factory() as session:
        # Verify admin+ role
        await require_company_role(session, company_id, user, CompanyRole.ADMIN)

        invite = await session.get(CompanyInvite, invite_id)
        if not invite or invite.company_id != company_id:
            raise NotFoundError("Invite not found")

        invite.revoked = True
        session.add(invite)

        # Audit log
        await log_membership_event(
            session, company_id, user.id, "invite_revoked", detail=f"Revoked invite {invite_id} (role: {invite.role})"
        )
        await session.commit()
        await session.refresh(invite)

        logger.info("invite_revoked", company_id=company_id, invite_id=invite_id, user_id=user.id)
        return InvitePublic.model_validate(invite)


@router.post("/invites/join", response_model=MemberPublic)
async def join_by_invite(
    join_in: JoinInviteRequest,
    user: User = Depends(get_current_user),
):
    """Join a company using an invite code. Authenticated user.
    Idempotent: if already a member, returns existing membership.
    Validates expiry, uses, revoked -> 400/410.
    """
    code_hash = hash_code(join_in.code)

    async with db.async_session_factory() as session:
        # Find invite by code hash
        stmt = select(CompanyInvite).where(CompanyInvite.code_hash == code_hash)
        result = await session.execute(stmt)
        invite = result.scalar_one_or_none()

        if not invite:
            raise NotFoundError("Invalid invite code")

        # Check if already a member first: joining is idempotent,
        # so an existing member gets their membership back even if
        # the invite has since been exhausted, revoked or expired.
        stmt = select(CompanyMembership).where(
            CompanyMembership.company_id == invite.company_id, CompanyMembership.user_id == user.id
        )
        existing = (await session.execute(stmt)).scalar_one_or_none()
        if existing:
            # Already a member - return existing membership
            user_email = await get_user_email(session, user.id)
            return MemberPublic(
                id=existing.id,
                user_id=existing.user_id,
                email=user_email or "",
                role=existing.role,
                invited_by=existing.invited_by,
                created_at=existing.created_at,
                updated_at=existing.updated_at,
            )

        # Validate invite (only non-members reach here)
        if invite.revoked:
            raise HTTPException(status_code=410, detail="Invite has been revoked")
        now = datetime.now(UTC)
        expires_at = invite.expires_at
        if expires_at.tzinfo is None:
            expires_at = expires_at.replace(tzinfo=UTC)
        if expires_at < now:
            raise HTTPException(status_code=410, detail="Invite has expired")

        # Atomically claim one use: a read-then-increment race let
        # concurrent joins exceed max_uses.
        from sqlalchemy import update as _update

        claimed = await session.execute(
            _update(CompanyInvite)
            .where(
                CompanyInvite.id == invite.id,
                CompanyInvite.use_count < CompanyInvite.max_uses,
                CompanyInvite.revoked == False,
            )
            .values(use_count=CompanyInvite.use_count + 1)
        )
        if claimed.rowcount != 1:
            # Same user racing themselves with max_uses=1: the
            # winner claimed the only use but may not have
            # committed the membership yet, so the losers got 410
            # instead of the idempotent membership (mega sweep
            # 2026-12-31, cycle B: 1x200 + 7x410). Poll briefly
            # for the winner's row before giving up.
            import asyncio

            invite_company_id = invite.company_id
            for _ in range(20):
                await session.rollback()
                existing = (
                    await session.execute(
                        select(CompanyMembership).where(
                            CompanyMembership.company_id == invite_company_id,
                            CompanyMembership.user_id == user.id,
                        )
                    )
                ).scalar_one_or_none()
                if existing is not None:
                    user_email = await get_user_email(session, user.id)
                    return MemberPublic(
                        id=existing.id,
                        user_id=existing.user_id,
                        email=user_email or "",
                        role=existing.role,
                        invited_by=existing.invited_by,
                        created_at=existing.created_at,
                        updated_at=existing.updated_at,
                    )
                await asyncio.sleep(0.05)
            raise HTTPException(status_code=410, detail="Invite has reached maximum uses")

        # Capture before commit: a rollback expires the invite row.
        invite_company_id = invite.company_id
        invite_role = invite.role

        # Create membership
        membership = CompanyMembership(
            company_id=invite_company_id,
            user_id=user.id,
            role=invite_role,
            invited_by=invite.created_by,
        )
        session.add(membership)

        try:
            # Audit log (its flush is where a concurrent duplicate
            # membership actually raises, not the commit).
            await log_membership_event(
                session,
                invite_company_id,
                user.id,
                "member_joined",
                target_user_id=user.id,
                detail=f"Joined via invite as {invite_role}",
            )
            await session.commit()
        except IntegrityError:
            # Same user joining concurrently: the winner created the
            # membership, so the documented idempotent answer is the
            # existing row, not a 409 conflict (cycle hunt
            # 2026-12-31 00:21). The rollback also undoes this
            # request's use_count claim.
            await session.rollback()
            existing = (
                await session.execute(
                    select(CompanyMembership).where(
                        CompanyMembership.company_id == invite_company_id,
                        CompanyMembership.user_id == user.id,
                    )
                )
            ).scalar_one_or_none()
            if existing is None:
                raise
            membership = existing
        else:
            await session.refresh(membership)

        user_email = await get_user_email(session, user.id)
        logger.info("member_joined", company_id=invite_company_id, user_id=user.id, role=invite_role)

        return MemberPublic(
            id=membership.id,
            user_id=membership.user_id,
            email=user_email or "",
            role=membership.role,
            invited_by=membership.invited_by,
            created_at=membership.created_at,
            updated_at=membership.updated_at,
        )


# --- Member Management Endpoints ---


@router.patch("/{company_id}/members/{user_id}", response_model=MemberPublic)
async def update_member_role(
    company_id: str,
    user_id: str,
    member_update: MemberUpdate,
    user: User = Depends(get_current_user),
):
    """Update a member's role. Admin+ (incl. granting/removing
    admin). Owner role cannot be changed/removed.
    """
    async with db.async_session_factory() as session:
        # Get company and verify permissions
        # Authorize first: a non-member gets the IDOR-safe 404 and
        # cannot probe whether user_id is the company owner.
        requester_membership = await require_company_role(session, company_id, user, CompanyRole.ADMIN)
        company = await session.get(Company, company_id)
        if not company:
            raise NotFoundError("Company not found")
        if user_id == company.owner_user_id:
            raise ValidationError("Cannot change owner's role")

        # Get target membership
        stmt = select(CompanyMembership).where(
            CompanyMembership.company_id == company_id, CompanyMembership.user_id == user_id
        )
        target_membership = (await session.execute(stmt)).scalar_one_or_none()
        if not target_membership:
            raise NotFoundError("Member not found")

        new_role = CompanyRole(member_update.role)
        old_role = parse_role(target_membership.role)

        if (
            old_role == CompanyRole.ADMIN
            and new_role != CompanyRole.ADMIN
            and not await can_manage_admins(session, company_id, user.id)
        ):
            raise PermissionDeniedError("Requires admin role or higher to demote an admin")
        # Admin can only set member/viewer
        if new_role in (CompanyRole.MEMBER, CompanyRole.VIEWER):
            # Check requester is at least admin
            if RoleRank.from_role(requester_membership.role) < RoleRank.ADMIN:
                raise PermissionDeniedError("Requires admin role or higher")
        # Only owner can grant/remove admin
        elif new_role == CompanyRole.ADMIN:
            can_manage = await can_manage_admins(session, company_id, user.id)
            if not can_manage:
                raise PermissionDeniedError("Requires admin role or higher to grant admin role")
        # Owner role cannot be assigned
        elif new_role == CompanyRole.OWNER:
            raise ValidationError("Cannot assign owner role via this endpoint")

        # Prevent demoting yourself if you're the only admin (edge case protection)
        if user_id == user.id and old_role == CompanyRole.ADMIN and new_role != CompanyRole.ADMIN:
            # Check if there are other admins
            admin_stmt = select(func.count(CompanyMembership.id)).where(
                CompanyMembership.company_id == company_id, CompanyMembership.role == CompanyRole.ADMIN.value
            )
            admin_count = await session.execute(admin_stmt)
            if admin_count.scalar() <= 1:
                raise ValidationError("Cannot demote the last admin")

        old_role_str = old_role.value
        target_membership.role = new_role.value
        session.add(target_membership)

        # Audit log
        await log_membership_event(
            session,
            company_id,
            user.id,
            "member_role_changed",
            target_user_id=user_id,
            detail=f"Role changed from {old_role_str} to {new_role.value}",
        )
        await session.commit()
        await session.refresh(target_membership)

        user_email = await get_user_email(session, user_id)

        logger.info(
            "member_role_changed",
            company_id=company_id,
            target_user_id=user_id,
            old_role=old_role_str,
            new_role=new_role.value,
            actor_id=user.id,
        )

        return MemberPublic(
            id=target_membership.id,
            user_id=target_membership.user_id,
            email=user_email or "",
            role=target_membership.role,
            invited_by=target_membership.invited_by,
            created_at=target_membership.created_at,
            updated_at=target_membership.updated_at,
        )


@router.delete("/{company_id}/members/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
async def remove_member(
    company_id: str,
    user_id: str,
    user: User = Depends(get_current_user),
):
    """Remove a member from the company. Admin+ can remove
    anyone except the owner (and themselves; use /leave).
    """
    async with db.async_session_factory() as session:
        requester_membership = await require_company_role(session, company_id, user, CompanyRole.ADMIN)
        company = await session.get(Company, company_id)
        if not company:
            raise NotFoundError("Company not found")
        if user_id == company.owner_user_id:
            raise ValidationError("Cannot remove company owner")

        # Get target membership
        stmt = select(CompanyMembership).where(
            CompanyMembership.company_id == company_id, CompanyMembership.user_id == user_id
        )
        target_membership = (await session.execute(stmt)).scalar_one_or_none()
        if not target_membership:
            raise NotFoundError("Member not found")

        target_role = parse_role(target_membership.role)

        # Admin can remove member/viewer
        if target_role in (CompanyRole.MEMBER, CompanyRole.VIEWER):
            if RoleRank.from_role(requester_membership.role) < RoleRank.ADMIN:
                raise PermissionDeniedError("Requires admin role or higher")
        # Only owner can remove admin
        elif target_role == CompanyRole.ADMIN:
            can_manage = await can_manage_admins(session, company_id, user.id)
            if not can_manage:
                raise PermissionDeniedError("Requires admin role or higher to remove admin")
        # Owner already checked above

        # Cannot remove yourself via this endpoint (use leave)
        if user_id == user.id:
            raise ValidationError("Use /leave endpoint to leave the company")

        # Delete membership (claim the row so concurrent removals
        # do not all report success / write duplicate audit rows)
        result = await session.execute(
            delete(CompanyMembership).where(
                CompanyMembership.company_id == company_id,
                CompanyMembership.user_id == user_id,
            )
        )
        if result.rowcount != 1:
            await session.rollback()
            raise NotFoundError("Member not found")

        # Audit log
        await log_membership_event(
            session,
            company_id,
            user.id,
            "member_removed",
            target_user_id=user_id,
            detail=f"Removed {target_role.value} from company",
        )
        await session.commit()

        logger.info(
            "member_removed",
            company_id=company_id,
            target_user_id=user_id,
            target_role=target_role.value,
            actor_id=user.id,
        )


@router.post("/{company_id}/leave", response_model=dict)
async def leave_company(
    company_id: str,
    user: User = Depends(get_current_user),
):
    """Leave a company. Non-owner members only."""
    async with db.async_session_factory() as session:
        company = await session.get(Company, company_id)
        if not company:
            raise NotFoundError("Company not found")

        # Owner cannot leave (must delete company or transfer ownership)
        if company.owner_user_id == user.id:
            raise ValidationError("Company owner cannot leave. Transfer ownership or delete company.")

        # Check membership exists
        stmt = select(CompanyMembership).where(
            CompanyMembership.company_id == company_id, CompanyMembership.user_id == user.id
        )
        membership = (await session.execute(stmt)).scalar_one_or_none()
        if not membership:
            raise NotFoundError("You are not a member of this company")

        # Delete membership (claim: concurrent leaves must not all
        # succeed / duplicate the audit row)
        result = await session.execute(
            delete(CompanyMembership).where(
                CompanyMembership.company_id == company_id,
                CompanyMembership.user_id == user.id,
            )
        )
        if result.rowcount != 1:
            await session.rollback()
            raise NotFoundError("You are not a member of this company")

        # Audit log
        await log_membership_event(
            session, company_id, user.id, "member_left", target_user_id=user.id, detail="Left company voluntarily"
        )
        await session.commit()

        logger.info("member_left", company_id=company_id, user_id=user.id)
        return {"success": True, "message": "Left company successfully"}


# --- Membership Events (Audit Log) ---


@router.get("/{company_id}/membership-events", response_model=list[MembershipEventPublic])
async def list_membership_events(
    company_id: str,
    limit: int = 100,
    offset: int = 0,
    user: User = Depends(get_current_user),
):
    """Get membership audit events for a company. Requires admin+."""
    async with db.async_session_factory() as session:
        # Verify admin+ role
        await require_company_role(session, company_id, user, CompanyRole.ADMIN)

        limit = max(1, min(limit, 500))
        offset = max(0, offset)
        stmt = (
            select(MembershipEvent)
            .where(MembershipEvent.company_id == company_id)
            .order_by(MembershipEvent.created_at.desc())
            .limit(limit)
            .offset(offset)
        )
        result = await session.execute(stmt)
        events = result.scalars().all()

        return [MembershipEventPublic.model_validate(event) for event in events]


# Update forward references
InviteCreateResponse.model_rebuild()
