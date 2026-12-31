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
import time

import segno
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field

from app.auth import get_current_user, get_user_by_id
from app.db import User
from app.lan.devices import issue_tokens
from app.lan.manager import lan_ipv4_addresses
from app.lan.manager import manager as lan_manager
from app.netenv import rate_limit_host

router = APIRouter(prefix="/pairing", tags=["pairing"])


TTL_SECONDS = 300
_tokens: dict[str, tuple[str, float]] = {}
# Failed-redeem rate limit per source IP: the token is long, but an
# unauthenticated LAN endpoint that issues auth tokens should not
# accept unlimited guesses. A success clears the counter.
MAX_FAILED_REDEEMS = 10
FAILED_WINDOW_SECONDS = 300
_failed: dict[str, list[float]] = {}


def _failed_recent(ip: str, now: float) -> list[float]:
    recent = [t for t in _failed.get(ip, []) if now - t < FAILED_WINDOW_SECONDS]
    if recent:
        _failed[ip] = recent
    else:
        _failed.pop(ip, None)
    return recent


def _port(request: Request) -> int:
    # When the in-app LAN server is running, the phone must pair against
    # ITS port, not the primary (loopback) listener's.
    if lan_manager.running and lan_manager.port:
        return lan_manager.port
    try:
        port = int(os.environ.get("NEXUS_PORT") or request.url.port or 8000)
    except (TypeError, ValueError):
        return 8000
    return port if 1 <= port <= 65535 else 8000


class RedeemRequest(BaseModel):
    # extra="forbid": a mistyped field name must 422, not be
    # silently ignored while a default takes its place
    # (cycle hunt 2026-12-30 23:33, backend).
    model_config = ConfigDict(protected_namespaces=(), extra="forbid")

    token: str = Field(min_length=1, max_length=512)
    # Optional app/device label for the devices list.
    device_name: str | None = Field(default=None, max_length=80)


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
        payload = f"nexus://pair?host={host}&port={port}&scheme={lan_manager.scheme}&token={token}"
        buf = io.BytesIO()
        segno.make(payload, error="m").save(buf, kind="svg", scale=6, border=2)
        options.append({"host": host, "port": port, "payload": payload,
                        "qr_svg": buf.getvalue().decode()})
    return {"token": token, "expires_in": TTL_SECONDS, "port": port,
            "lan": lan_manager.running or os.environ.get("NEXUS_LAN") == "1",
            "addresses": addresses, "options": options}


@router.post("/redeem")
async def redeem_pairing_token(body: RedeemRequest, request: Request):
    # Loopback is explicitly allowed: USB pairing via `adb reverse`.
    ip = rate_limit_host(request)
    now = time.time()
    if len(_failed_recent(ip, now)) >= MAX_FAILED_REDEEMS:
        raise HTTPException(status_code=429, detail="Too many pairing attempts; try again later")
    entry = _tokens.pop(hashlib.sha256(body.token.encode()).hexdigest(), None)
    if not entry or entry[1] < now:
        _failed.setdefault(ip, []).append(now)
        raise HTTPException(status_code=401, detail="Invalid or expired pairing token")
    _failed.pop(ip, None)
    user = await get_user_by_id(entry[0])
    if not user or not user.is_active:
        raise HTTPException(status_code=401, detail="Invalid or expired pairing token")
    # Redeeming pairs a new device: record its session metadata and
    # notify the owner like any other new-device sign-in.
    access, refresh, _session = await issue_tokens(user, request, device_name=body.device_name)
    return {"access_token": access, "refresh_token": refresh, "token_type": "bearer"}
