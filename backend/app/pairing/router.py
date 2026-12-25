"""Mobile pairing: short-lived single-use tokens bound to the signed-in user.

Invite codes grant company membership, so they do not fit device pairing;
this is a separate 5-minute, single-use, server-bound token (in-memory,
hashed at rest, no schema change). Redeeming it issues normal auth tokens
for the user who created it. Loopback redemption is allowed (USB/adb).
"""
import hashlib
import io
import os
import secrets
import socket
import time
from datetime import UTC, datetime, timedelta

import segno
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel

from app import db
from app.auth import create_access_token, create_refresh_token, get_current_user, get_user_by_id, hash_token
from app.db import RefreshToken, User

router = APIRouter(prefix="/pairing", tags=["pairing"])


def _settings_days() -> int:
    from app.config import settings

    return settings.REFRESH_TOKEN_EXPIRE_DAYS
TTL_SECONDS = 300
_tokens: dict[str, tuple[str, float]] = {}


def lan_ipv4_addresses() -> list[str]:
    # Private LAN addresses only: a pairing QR must never point at a
    # public IP even if the hostname/outbound interface resolves to one.
    import ipaddress as _ipa

    def _is_lan(ip: str) -> bool:
        try:
            addr = _ipa.ip_address(ip)
        except ValueError:
            return False
        return addr.is_private and not addr.is_loopback

    found: list[str] = []
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ip = info[4][0]
            if _is_lan(ip) and ip not in found:
                found.append(ip)
    except OSError:
        pass
    try:  # primary outbound interface
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("8.8.8.8", 80))
            ip = s.getsockname()[0]
            if _is_lan(ip) and ip not in found:
                found.insert(0, ip)
    except OSError:
        pass
    return found


def _port(request: Request) -> int:
    try:
        port = int(os.environ.get("NEXUS_PORT") or request.url.port or 8000)
    except (TypeError, ValueError):
        return 8000
    return port if 1 <= port <= 65535 else 8000


class RedeemRequest(BaseModel):
    token: str


@router.post("/token")
async def create_pairing_token(request: Request, user: User = Depends(get_current_user)):
    now = time.time()
    for k in [k for k, (_, exp) in _tokens.items() if exp < now]:
        _tokens.pop(k, None)
    # Bound outstanding tokens per user (spam cannot grow the dict).
    mine = [k for k, (uid, _) in _tokens.items() if uid == str(user.id)]
    for k in mine[:-4]:
        _tokens.pop(k, None)
    token = secrets.token_urlsafe(24)
    _tokens[hashlib.sha256(token.encode()).hexdigest()] = (str(user.id), now + TTL_SECONDS)
    port = _port(request)
    addresses = lan_ipv4_addresses()
    hosts = addresses or ["127.0.0.1"]
    options = []
    for host in hosts:
        payload = f"nexus://pair?host={host}&port={port}&token={token}"
        buf = io.BytesIO()
        segno.make(payload, error="m").save(buf, kind="svg", scale=6, border=2)
        options.append({"host": host, "port": port, "payload": payload,
                        "qr_svg": buf.getvalue().decode()})
    return {"token": token, "expires_in": TTL_SECONDS, "port": port,
            "lan": os.environ.get("NEXUS_LAN") == "1",
            "addresses": addresses, "options": options}


@router.post("/redeem")
async def redeem_pairing_token(body: RedeemRequest, request: Request):
    # Loopback is explicitly allowed: USB pairing via `adb reverse`.
    entry = _tokens.pop(hashlib.sha256(body.token.encode()).hexdigest(), None)
    if not entry or entry[1] < time.time():
        raise HTTPException(status_code=401, detail="Invalid or expired pairing token")
    user = await get_user_by_id(entry[0])
    if not user or not user.is_active:
        raise HTTPException(status_code=401, detail="Invalid or expired pairing token")
    access = create_access_token(data={"sub": str(user.id)})
    refresh = create_refresh_token(data={"sub": str(user.id)})
    async with db.async_session_factory() as session:
        session.add(RefreshToken(
            user_id=str(user.id), token_hash=hash_token(refresh),
            expires_at=datetime.now(UTC) + timedelta(days=_settings_days())))
        await session.commit()
    return {"access_token": access, "refresh_token": refresh, "token_type": "bearer"}
