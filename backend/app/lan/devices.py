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
import ipaddress
import json
import re
import time
import uuid
from datetime import UTC, datetime

import structlog
from sqlalchemy import select

from app import db
from app.auth import create_access_token, create_refresh_token, hash_token, refresh_token_lifetime
from app.db import RefreshToken, User

logger = structlog.get_logger()

MAX_USER_AGENT = 512
# A device counts as connected only while it has made an authenticated
# request recently. Authenticated requests note activity in memory at
# no DB cost (app.auth._note_session_activity); the durable
# last_seen_at is the fallback after a restart. A closed browser or a
# phone that left the Wi-Fi stops making requests and drops off the
# list within this window instead of lingering for the 30-day
# remember-me lifetime. An open but completely idle page also drops
# off and reappears on its next request; that is the honest limit of
# request-based presence without a client heartbeat.
DEVICE_ACTIVE_WINDOW_SECONDS = 180
_MAX_NOTIFY_COMPANIES = 50


def _now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def request_meta(request) -> tuple[str | None, str | None]:
    if request is None:
        return None, None
    # A forwarded header means client.host may be client-asserted
    # (uvicorn proxy defaults); never record it as the session IP or
    # let it satisfy new-device detection.
    from app.netenv import has_forwarded_headers

    ip = None
    if getattr(request, "client", None) and not has_forwarded_headers(request):
        ip = request.client.host
    ua = (request.headers.get("user-agent") or "").strip()[:MAX_USER_AGENT] or None
    return ip, ua


def clean_device_name(value: str | None) -> str | None:
    if not value:
        return None
    cleaned = "".join(ch for ch in str(value).strip() if ch.isprintable())[:80].strip()
    return cleaned or None


async def issue_tokens(
    user: User,
    request=None,
    *,
    notify_new_device: bool = True,
    remember_me: bool = True,
    device_name: str | None = None,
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
        device_name=clean_device_name(device_name),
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


def parse_user_agent(user_agent: str | None) -> tuple[str, str]:
    """(os, browser) display labels from a user-agent string.

    Only the OS family and browser family, never the full string:
    the devices list shows "Android · Chrome", not a fingerprint.
    """
    ua = user_agent or ""
    if re.search(r"iPhone|iPad|iPod", ua):
        os_name = "iOS"
    elif "Android" in ua:
        os_name = "Android"
    elif "Windows" in ua:
        os_name = "Windows"
    elif re.search(r"Macintosh|Mac OS X", ua):
        os_name = "macOS"
    elif "Linux" in ua or "X11" in ua:
        os_name = "Linux"
    else:
        os_name = "Unknown OS"
    if re.search(r"Edg/|Edge/", ua):
        browser = "Edge"
    elif "OPR/" in ua or "Opera" in ua:
        browser = "Opera"
    elif "Firefox/" in ua or "FxiOS/" in ua:
        browser = "Firefox"
    elif "CriOS/" in ua or "Chrome/" in ua or "Chromium/" in ua:
        browser = "Chrome"
    elif "Safari/" in ua:
        browser = "Safari"
    else:
        browser = "Browser"
    return os_name, browser


def is_host_address(ip: str | None, host_ips: set[str] | None = None) -> bool:
    """True for sessions from the host computer itself (loopback, or
    one of this machine's own LAN addresses). The host is not a
    connected device and stays out of the list."""
    if not ip:
        return False
    if host_ips and ip in host_ips:
        return True
    try:
        return ipaddress.ip_address(ip).is_loopback
    except ValueError:
        return ip.lower() in ("localhost",)


def last_activity_epoch(row: RefreshToken) -> float | None:
    """Most recent known activity: in-memory note, else DB last_seen."""
    from app.auth import session_last_activity

    noted = session_last_activity(str(row.id))
    seen = row.last_seen_at or row.created_at
    db_epoch = None
    if seen is not None:
        aware = seen if seen.tzinfo else seen.replace(tzinfo=UTC)
        db_epoch = aware.timestamp()
    candidates = [v for v in (noted, db_epoch) if v is not None]
    return max(candidates) if candidates else None


def device_is_connected(row: RefreshToken, now_epoch: float | None = None) -> bool:
    if row.is_revoked or row.disconnected_at is not None:
        return False
    now_epoch = time.time() if now_epoch is None else now_epoch
    if row.expires_at is not None:
        expires = row.expires_at if row.expires_at.tzinfo else row.expires_at.replace(tzinfo=UTC)
        if expires.timestamp() <= now_epoch:
            return False
    last = last_activity_epoch(row)
    return last is not None and now_epoch - last <= DEVICE_ACTIVE_WINDOW_SECONDS


def device_public(row: RefreshToken, user: User | None = None, current_session_id: str | None = None) -> dict:
    now = _now()
    expires = row.expires_at.replace(tzinfo=None) if row.expires_at else None
    os_name, browser = parse_user_agent(row.user_agent)
    app_name = clean_device_name(getattr(row, "device_name", None))
    last_epoch = last_activity_epoch(row)
    last_seen = (
        datetime.fromtimestamp(last_epoch, UTC).replace(tzinfo=None)
        if last_epoch is not None
        else (row.last_seen_at or row.created_at)
    )
    return {
        "id": row.id,
        "user_id": row.user_id,
        "user_email": user.email if user else None,
        # App clients send a device name; browsers get OS + browser.
        "name": app_name or f"{os_name} · {browser}",
        "device_name": app_name,
        "os": os_name,
        "browser": browser,
        "ip_address": row.ip_address,
        "user_agent": row.user_agent,
        "created_at": row.created_at,
        "last_seen_at": last_seen,
        "expires_at": row.expires_at,
        "is_revoked": bool(row.is_revoked),
        "disconnected_at": row.disconnected_at,
        "remember_me": row.remember_me,
        "active": not row.is_revoked and expires is not None and expires > now,
        "connected": device_is_connected(row),
        "current": current_session_id is not None and str(row.id) == str(current_session_id),
    }
