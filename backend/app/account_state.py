"""Account state contract: default company + per-account onboarding.

Two login-time questions the UI used to answer from device-local
storage alone, which broke in both directions:

1. "Which company is selected?" lived only in localStorage, so an
   account with an existing company on a fresh device/browser (or
   after storage was cleared) landed with every company page locked
   until the company was opened by hand. ``GET /auth/me`` (and the
   login/register token responses) now carry ``default_company_id``
   so company pages unlock immediately on login.

2. "Show Getting Started?" lived only in localStorage, so an
   existing account on a new device was shown the wizard again,
   and every brand-new account was asked "used before?" and
   offered the returning/restore branch. Onboarding state is now
   persisted per account on the user row:

   - Registration stamps ``pending`` with a path:
     ``returning_choice`` only for the very first account on the
     install (a reinstall/restore is plausible there), ``new`` for
     every later account (guided setup; never treated as
     returning, ``used_before`` is coerced to False server-side).
   - ``skipped`` / ``completed`` are terminal for auto-open: the
     wizard is a first-ever-per-account experience. A manual
     reopen from the sidebar stays a client-side affair and does
     not resurrect auto-open.
   - NULL status = account predates this feature (old database or
     old backup restore): treated as completed, never re-shown.
   - An account that already has a company but never got past the
     company step evidently set itself up outside the wizard; it
     is lazily marked completed instead of being nagged. A run
     that already passed the company step (step > 3) resumes.
"""

from datetime import UTC, datetime

import structlog
from sqlalchemy import or_, select, text

from app import db
from app.auth import DefaultCompanyPublic, OnboardingPublic, UserPublic
from app.db import User
from app.models.company import Company, CompanyStatus
from app.models.membership import CompanyMembership, CompanyRole

logger = structlog.get_logger()

ONBOARDING_PENDING = "pending"
ONBOARDING_IN_PROGRESS = "in_progress"
ONBOARDING_SKIPPED = "skipped"
ONBOARDING_COMPLETED = "completed"
ONBOARDING_STATUSES = (
    ONBOARDING_PENDING,
    ONBOARDING_IN_PROGRESS,
    ONBOARDING_SKIPPED,
    ONBOARDING_COMPLETED,
)
_TERMINAL = (ONBOARDING_SKIPPED, ONBOARDING_COMPLETED)

PATH_NEW = "new"
PATH_RETURNING_CHOICE = "returning_choice"
PATH_DONE = "done"

# Wizard step indexes (frontend contract): 0 used-before question,
# 1 language, 2 theme, 3 first company, 4 provider, 5 employee,
# 6 local network, 7 backup. Passing step 3 means the wizard itself
# created the company and the run should resume, not auto-complete.
_COMPANY_STEP = 3


def _now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


async def accessible_companies(session, user_id: str) -> list[tuple[Company, str]]:
    """(company, my_role) for every company the user can access,
    owned first then memberships, oldest first within each group,
    archived excluded. Stable order matches GET /companies. The
    instance (global) admin can access every company (as owner)."""
    caller = await session.get(User, user_id)
    is_global_admin = bool(caller and caller.is_admin)
    stmt = (
        select(Company, CompanyMembership.role)
        .outerjoin(
            CompanyMembership,
            (CompanyMembership.company_id == Company.id)
            & (CompanyMembership.user_id == user_id),
        )
        .where(
            or_(
                Company.owner_user_id == user_id,
                CompanyMembership.user_id == user_id,
                is_global_admin,
            ),
            Company.status != CompanyStatus.ARCHIVED.value,
        )
    )
    if session.bind is not None and session.bind.dialect.name == "sqlite":
        stmt = stmt.order_by(Company.created_at.asc(), text("companies.rowid ASC"))
    else:
        stmt = stmt.order_by(Company.created_at.asc(), Company.id.asc())
    rows = (await session.execute(stmt)).all()
    seen: set[str] = set()
    owned: list[tuple[Company, str]] = []
    member: list[tuple[Company, str]] = []
    for company, membership_role in rows:
        if company.id in seen:
            continue
        seen.add(company.id)
        if company.owner_user_id == user_id or is_global_admin:
            owned.append((company, CompanyRole.OWNER.value))
        else:
            role = membership_role
            if role not in (r.value for r in CompanyRole):
                role = CompanyRole.VIEWER.value
            member.append((company, role))
    return owned + member


def _onboarding_public(user: User, *, has_company: bool) -> OnboardingPublic:
    status = getattr(user, "onboarding_status", None)
    if status not in ONBOARDING_STATUSES:
        # Legacy account (predates the feature / old backup): it has
        # by definition already used the program. Never re-show.
        return OnboardingPublic(
            status=ONBOARDING_COMPLETED,
            should_show=False,
            path=PATH_DONE,
            step=getattr(user, "onboarding_step", None),
            used_before=getattr(user, "onboarding_used_before", None),
            completed_at=getattr(user, "onboarding_completed_at", None),
        )
    if status in _TERMINAL:
        return OnboardingPublic(
            status=status,
            should_show=False,
            path=PATH_DONE,
            step=user.onboarding_step,
            used_before=user.onboarding_used_before,
            completed_at=user.onboarding_completed_at,
        )
    # pending / in_progress: the one first-ever run for this account.
    path = user.onboarding_path if user.onboarding_path in (PATH_NEW, PATH_RETURNING_CHOICE) else PATH_NEW
    used_before = user.onboarding_used_before
    if path == PATH_NEW:
        # Unambiguous for the UI: guided setup, no used-before
        # question and no returning/restore branch.
        used_before = False
    return OnboardingPublic(
        status=status,
        should_show=True,
        path=path,
        step=user.onboarding_step,
        used_before=used_before,
        completed_at=None,
    )


async def _maybe_auto_complete(session, user: User, has_company: bool) -> None:
    """An account with a company that never passed the wizard's
    company step set itself up outside the wizard; do not nag it.
    Persisted so every device agrees."""
    if not has_company:
        return
    if getattr(user, "onboarding_status", None) not in (
        ONBOARDING_PENDING,
        ONBOARDING_IN_PROGRESS,
    ):
        return
    if (user.onboarding_step or 0) > _COMPANY_STEP:
        return
    user.onboarding_status = ONBOARDING_COMPLETED
    user.onboarding_completed_at = user.onboarding_completed_at or _now()
    session.add(user)
    await session.commit()
    logger.info("onboarding_auto_completed", user_id=str(user.id))


async def build_user_public(user: User) -> UserPublic:
    """UserPublic enriched with default company + onboarding state.

    One query for companies; onboarding is read off the user row
    (with the lazy auto-complete write above when it applies).
    """
    async with db.async_session_factory() as session:
        companies = await accessible_companies(session, str(user.id))
        # Re-read the row inside this session for the possible
        # auto-complete write; the caller's instance may be detached.
        fresh = await session.get(User, str(user.id)) or user
        await _maybe_auto_complete(session, fresh, bool(companies))
        onboarding = _onboarding_public(fresh, has_company=bool(companies))
    default = companies[0] if companies else None
    return UserPublic(
        id=str(user.id),
        email=user.email,
        is_active=bool(user.is_active),
        is_admin=bool(user.is_admin),
        created_at=user.created_at,
        updated_at=user.updated_at,
        default_company_id=default[0].id if default else None,
        default_company=(
            DefaultCompanyPublic(id=default[0].id, name=default[0].name, my_role=default[1])
            if default
            else None
        ),
        company_count=len(companies),
        has_company=bool(companies),
        onboarding=onboarding,
    )


async def update_onboarding(
    user: User,
    *,
    status: str | None = None,
    step: int | None = None,
    used_before: bool | None = None,
) -> OnboardingPublic:
    """Persist a wizard progress update for this account only.

    Terminal states are sticky for auto-open: once skipped or
    completed (including legacy accounts), a later in_progress /
    pending update — e.g. from a manual sidebar reopen — never
    makes the wizard auto-open again. ``used_before=True`` is only
    honoured on the first-ever account's returning_choice path;
    later accounts are coerced to the guided new path.
    """
    if status is not None and status not in ONBOARDING_STATUSES:
        from app.errors import ValidationError

        raise ValidationError("Invalid onboarding status")
    async with db.async_session_factory() as session:
        fresh = await session.get(User, str(user.id))
        if fresh is None:  # account deleted mid-session; report done
            return OnboardingPublic(status=ONBOARDING_COMPLETED, should_show=False, path=PATH_DONE)
        companies = await accessible_companies(session, str(user.id))
        # An explicit progress update past the company step means the
        # wizard itself created the company and is still running;
        # auto-completing before applying it would kill resume.
        if step is None or int(step) <= _COMPANY_STEP:
            await _maybe_auto_complete(session, fresh, bool(companies))

        current = getattr(fresh, "onboarding_status", None)
        legacy = current not in ONBOARDING_STATUSES
        if legacy or current in _TERMINAL:
            if status in _TERMINAL and legacy:
                # Record the explicit finish of a manual reopen.
                fresh.onboarding_status = status
                fresh.onboarding_completed_at = fresh.onboarding_completed_at or _now()
                session.add(fresh)
                await session.commit()
            return _onboarding_public(fresh, has_company=bool(companies))

        if status is not None:
            if status not in ONBOARDING_STATUSES:
                from app.errors import ValidationError

                raise ValidationError("Invalid onboarding status")
            fresh.onboarding_status = status
            if status in _TERMINAL:
                fresh.onboarding_completed_at = fresh.onboarding_completed_at or _now()
        if step is not None:
            fresh.onboarding_step = max(0, min(int(step), 64))
            if fresh.onboarding_status == ONBOARDING_PENDING:
                fresh.onboarding_status = ONBOARDING_IN_PROGRESS
        if used_before is not None:
            if fresh.onboarding_path == PATH_RETURNING_CHOICE and used_before:
                fresh.onboarding_used_before = True
            else:
                # New accounts are never returning: no restore branch.
                fresh.onboarding_used_before = False
                if fresh.onboarding_path == PATH_RETURNING_CHOICE:
                    fresh.onboarding_path = PATH_NEW
        session.add(fresh)
        await session.commit()
        return _onboarding_public(fresh, has_company=bool(companies))
