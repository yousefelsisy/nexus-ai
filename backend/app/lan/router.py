"""LAN server control endpoints. Instance-admin only (starting a
network listener and listing/revoking other devices' sessions are
host-level actions), auth required for every route."""
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictInt
from sqlalchemy import select

from app import db
from app.auth import decode_token, get_current_user
from app.db import RefreshToken, User
from app.lan import manager as lan_manager
from app.lan.devices import device_is_connected, device_public, is_host_address
from app.lan.manager import MAX_PORT, MIN_PORT, AlreadyRunningError, PortInUseError, manager

router = APIRouter(prefix="/lan", tags=["lan"])


def _admin(user: User = Depends(get_current_user)) -> User:
    if not getattr(user, "is_admin", False):
        raise HTTPException(403, "Instance admin only")
    return user


class StartRequest(BaseModel):
    # extra="forbid": a mistyped field name must 422, not be
    # silently ignored while a default takes its place
    # (cycle hunt 2026-12-30 23:33, backend).
    model_config = ConfigDict(protected_namespaces=(), extra="forbid")

    port: StrictInt | None = Field(default=None, ge=MIN_PORT, le=MAX_PORT)
    # None keeps the saved choice; True serves TLS with the stored
    # self-signed certificate, False plain HTTP.
    https: StrictBool | None = None


@router.get("/status")
async def lan_status(user: User = Depends(_admin)):
    return manager.status()


@router.post("/start")
async def lan_start(request: Request, body: StartRequest | None = None, user: User = Depends(_admin)):
    saved = lan_manager.load_settings()
    port = body.port if body and body.port is not None else saved["port"]
    https = body.https if body and body.https is not None else saved["https"]
    try:
        # Blocking wait-for-started (<=10s worst case, normally ms) runs
        # in a thread so the primary server's event loop stays free.
        import asyncio

        return await asyncio.to_thread(manager.start, request.app, port, https)
    except PortInUseError as exc:
        return JSONResponse(
            status_code=409,
            content={
                "detail": (
                    f"Port {exc.port} is already in use by another program. "
                    f"Try port {exc.suggested_free_port} instead."
                    if exc.suggested_free_port
                    else f"Port {exc.port} is already in use by another program."
                ),
                "error": "port_in_use",
                "port": exc.port,
                "suggested_free_port": exc.suggested_free_port,
            },
        )
    except AlreadyRunningError as exc:
        return JSONResponse(
            status_code=409,
            content={
                "detail": (
                    f"LAN server is already running on port {exc.port}. "
                    "Stop it before starting on a different port."
                ),
                "error": "already_running",
                "port": exc.port,
                "current_port": exc.port,
            },
        )
    except RuntimeError as exc:
        raise HTTPException(500, str(exc)) from exc


@router.post("/stop")
async def lan_stop(user: User = Depends(_admin)):
    import asyncio

    return await asyncio.to_thread(manager.stop)


@router.get("/devices")
async def lan_devices(
    request: Request,
    include_inactive: bool = Query(False),
    limit: int = Query(200, ge=1, le=1000),
    user: User = Depends(_admin),
):
    now = datetime.now(UTC).replace(tzinfo=None)
    async with db.async_session_factory() as session:
        stmt = (
            select(RefreshToken, User)
            .join(User, User.id == RefreshToken.user_id)
            .order_by(RefreshToken.created_at.desc())
        )
        if not include_inactive:
            stmt = stmt.where(
                RefreshToken.is_revoked == False,
                RefreshToken.expires_at > now,
            )
        rows = (await session.execute(stmt.limit(limit))).all()
    # Mark the caller's own session so the UI can label "this device".
    current_sid = None
    auth = request.headers.get("authorization") or ""
    if auth.lower().startswith("bearer "):
        try:
            current_sid = decode_token(auth[7:].strip()).get("sid")
        except Exception:
            current_sid = None
    # Connected devices only: hide the host computer itself (loopback
    # or its own LAN address) and sessions with no authenticated
    # activity in the expiry window, so a disconnected phone drops
    # off promptly instead of lingering for the remember-me lifetime.
    # include_inactive=true is the admin audit view and keeps both.
    host_ips = set(lan_manager.lan_ipv4_addresses())
    devices = []
    for row, owner in rows:
        if not include_inactive:
            if is_host_address(row.ip_address, host_ips):
                continue
            if not device_is_connected(row):
                continue
        devices.append(device_public(row, owner, current_sid))
    return {"devices": devices, "count": len(devices)}


@router.post("/heartbeat")
async def lan_heartbeat(request: Request, user: User = Depends(get_current_user)):
    """Presence ping for app clients. Any authenticated request already
    notes activity in memory; this gives a client with nothing else to
    fetch a cheap way to stay listed as connected. It also persists
    last_seen_at for the caller's own session."""
    auth = request.headers.get("authorization") or ""
    sid = None
    if auth.lower().startswith("bearer "):
        try:
            sid = decode_token(auth[7:].strip()).get("sid")
        except Exception:
            sid = None
    if sid:
        from app.auth import _note_session_activity

        _note_session_activity(str(sid))
        async with db.async_session_factory() as session:
            row = await session.get(RefreshToken, str(sid))
            if row is not None and str(row.user_id) == str(user.id):
                row.last_seen_at = datetime.now(UTC).replace(tzinfo=None)
                await session.commit()
    return {"ok": True}


@router.post("/devices/{device_id}/disconnect")
async def lan_disconnect_device(device_id: str, user: User = Depends(_admin)):
    now = datetime.now(UTC).replace(tzinfo=None)
    async with db.async_session_factory() as session:
        row = await session.get(RefreshToken, device_id)
        if row is None:
            raise HTTPException(404, "Device session not found")
        already = bool(row.is_revoked and row.disconnected_at is not None)
        if not already:
            row.is_revoked = True
            # Stamping disconnected_at also kills the device's current
            # access token (sid check in get_current_user), not just
            # its next refresh.
            row.disconnected_at = row.disconnected_at or now
            await session.commit()
        disconnected_at = row.disconnected_at
    return {
        "ok": True,
        "device_id": device_id,
        "disconnected_at": disconnected_at,
        "already_disconnected": already,
    }
