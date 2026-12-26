"""Device sessions: a refresh-token row is one signed-in device.

Issuing tokens records ip/user_agent/last_seen on the row and links the
access token to it via a `sid` claim, so disconnecting a device (which
stamps disconnected_at) kills its access token immediately instead of
at expiry. Rotation revokes the old refresh row without stamping
disconnected_at, so in-flight access tokens survive a refresh.

New-device detection: a login/pairing whose (ip, user_agent) matches no
earlier session for that user — and is not their first ever session —
logs `new_device_login` and, best-effort, drops an in-app notification
into each company the user owns (notifications are company-scoped in
this codebase; a user with no company gets the log + the devices list,
there is no instance-level notification channel to use).
"""
import json
import uuid
from datetime import UTC, datetime

import structlog
from sqlalchemy import select

from app import db
from app.auth import create_access_token, create_refresh_token, hash_token, refresh_token_lifetime
from app.db import RefreshToken, User

logger = structlog.get_logger()

MAX_USER_AGENT = 512
_MAX_NOTIFY_COMPANIES = 50


def _now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def request_meta(request) -> tuple[str | None, str | None]:
    if request is None:
        return None, None
    ip = request.client.host if getattr(request, "client", None) else None
    ua = (request.headers.get("user-agent") or "").strip()[:MAX_USER_AGENT] or None
    return ip, ua


async def issue_tokens(
    user: User, request=None, *, notify_new_device: bool = True, remember_me: bool = True
):
    """Create access+refresh tokens and persist the device session.

    remember_me picks the server-enforced refresh lifetime (long vs
    short session-only); it is stored on the row so refresh rotation
    preserves it. Pairing and other legacy callers keep the long
    default. Returns (access_token, refresh_token, session_row).
    """
    ip, ua = request_meta(request)
    session_id = str(uuid.uuid4())
    lifetime = refresh_token_lifetime(remember_me)
    refresh = create_refresh_token(
        {"sub": str(user.id), "sid": session_id, "remember_me": remember_me},
        expires_delta=lifetime,
    )
    access = create_access_token({"sub": str(user.id), "sid": session_id})
    now = _now()
    row = RefreshToken(
        id=session_id,
        user_id=str(user.id),
        token_hash=hash_token(refresh),
        expires_at=now + lifetime,
        ip_address=ip,
        user_agent=ua,
        last_seen_at=now,
        remember_me=remember_me,
    )
    is_new_device = False
    async with db.async_session_factory() as session:
        if notify_new_device:
            prior = (
                await session.execute(
                    select(RefreshToken.ip_address, RefreshToken.user_agent)
                    .where(RefreshToken.user_id == str(user.id))
                    .distinct()
                )
            ).all()
            is_new_device = bool(prior) and (ip, ua) not in {(p[0], p[1]) for p in prior}
        session.add(row)
        await session.commit()
    if is_new_device:
        logger.warning(
            "new_device_login", user_id=str(user.id), ip=ip, user_agent=ua, session_id=session_id
        )
        await _notify_new_device(user, row)
    return access, refresh, row


async def _notify_new_device(user: User, row: RefreshToken) -> None:
    """Best-effort in-app notification; never blocks or fails a login."""
    try:
        from app.features7.models import Notification
        from app.models.company import Company

        where = row.ip_address or "unknown address"
        agent = (row.user_agent or "unknown device")[:200]
        async with db.async_session_factory() as session:
            company_ids = (
                (
                    await session.execute(
                        select(Company.id)
                        .where(Company.owner_user_id == str(user.id))
                        .limit(_MAX_NOTIFY_COMPANIES)
                    )
                )
                .scalars()
                .all()
            )
            for company_id in company_ids:
                session.add(
                    Notification(
                        company_id=company_id,
                        user_id=str(user.id),
                        kind="new_device",
                        title="New device signed in",
                        body=(
                            f"A new device signed in to your account from {where} "
                            f"({agent}). If this was not you, disconnect it from "
                            "the LAN/devices settings and change your password."
                        ),
                        related_type="refresh_token",
                        related_id=row.id,
                        data=json.dumps({"device_id": row.id}),
                        action=json.dumps({
                            "type": "open_devices",
                            "label": "Review devices",
                            "route": "lan_devices",
                            "params": {"company_id": company_id, "device_id": row.id},
                        }),
                    )
                )
            if company_ids:
                await session.commit()
    except Exception:
        logger.exception("new_device_notification_failed", user_id=str(user.id))


def device_public(row: RefreshToken, user: User | None = None, current_session_id: str | None = None) -> dict:
    now = _now()
    expires = row.expires_at.replace(tzinfo=None) if row.expires_at else None
    return {
        "id": row.id,
        "user_id": row.user_id,
        "user_email": user.email if user else None,
        "ip_address": row.ip_address,
        "user_agent": row.user_agent,
        "created_at": row.created_at,
        "last_seen_at": row.last_seen_at or row.created_at,
        "expires_at": row.expires_at,
        "is_revoked": bool(row.is_revoked),
        "disconnected_at": row.disconnected_at,
        "remember_me": row.remember_me,
        "active": not row.is_revoked and expires is not None and expires > now,
        "current": current_session_id is not None and str(row.id) == str(current_session_id),
    }
