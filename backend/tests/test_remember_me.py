"""Remember-me session durations, enforced server-side.

Checked = long refresh session (REFRESH_TOKEN_EXPIRE_DAYS, default 30d).
Unchecked = short session-only login (SESSION_REFRESH_TOKEN_EXPIRE_HOURS,
default 12h). The choice is stored on the refresh-token row, rotation
preserves it, and the lifetime is an absolute cap from session start.
"""

import asyncio
from datetime import UTC, datetime, timedelta

from sqlalchemy import select

from app import db
from app.auth import decode_token, hash_token, refresh_token_lifetime
from app.config import settings
from app.db import RefreshToken

PASSWORD = "password123"


def _register(client, email="owner@example.com", **extra):
    r = client.post("/auth/register", json={"email": email, "password": PASSWORD, **extra})
    assert r.status_code == 200, r.text
    return r.json()


def _login(client, email="owner@example.com", **extra):
    r = client.post(
        "/auth/login", data={"username": email, "password": PASSWORD, **extra}
    )
    assert r.status_code == 200, r.text
    return r.json()


def _jwt_lifetime_hours(token: str) -> float:
    payload = decode_token(token)
    return (payload["exp"] - datetime.now(UTC).timestamp()) / 3600


def _rows():
    async def _load():
        async with db.async_session_factory() as session:
            rows = (await session.execute(select(RefreshToken))).scalars().all()
            return [
                {
                    "id": r.id,
                    "remember_me": r.remember_me,
                    "expires_at": r.expires_at,
                    "created_at": r.created_at,
                    "is_revoked": r.is_revoked,
                    "token_hash": r.token_hash,
                }
                for r in rows
            ]

    return asyncio.run(_load())


def _patch_row(token: str, **values):
    async def _patch():
        async with db.async_session_factory() as session:
            row = (
                await session.execute(
                    select(RefreshToken).where(
                        RefreshToken.token_hash == hash_token(token)
                    )
                )
            ).scalar_one()
            for key, value in values.items():
                setattr(row, key, value)
            await session.commit()

    asyncio.run(_patch())


def test_lifetime_helper():
    assert refresh_token_lifetime(True) == timedelta(
        days=settings.REFRESH_TOKEN_EXPIRE_DAYS
    )
    assert refresh_token_lifetime(None) == timedelta(
        days=settings.REFRESH_TOKEN_EXPIRE_DAYS
    )
    assert refresh_token_lifetime(False) == timedelta(
        hours=settings.SESSION_REFRESH_TOKEN_EXPIRE_HOURS
    )
    assert refresh_token_lifetime(False) < refresh_token_lifetime(True)


def test_register_unchecked_is_short_session(client):
    data = _register(client, remember_me=False)
    assert data["remember_me"] is False
    hours = _jwt_lifetime_hours(data["refresh_token"])
    assert hours <= settings.SESSION_REFRESH_TOKEN_EXPIRE_HOURS
    assert hours > settings.SESSION_REFRESH_TOKEN_EXPIRE_HOURS - 1
    assert decode_token(data["refresh_token"])["remember_me"] is False
    (row,) = _rows()
    assert row["remember_me"] is False
    expires = datetime.fromisoformat(data["refresh_expires_at"])
    assert abs((expires - row["expires_at"]).total_seconds()) < 2


def test_register_checked_and_default_are_long(client):
    data = _register(client, remember_me=True)
    assert data["remember_me"] is True
    assert _jwt_lifetime_hours(data["refresh_token"]) > 24 * (
        settings.REFRESH_TOKEN_EXPIRE_DAYS - 1
    )
    # Omitting the field keeps the historical long session.
    data = _login(client)
    assert data["remember_me"] is True
    assert _jwt_lifetime_hours(data["refresh_token"]) > 24 * (
        settings.REFRESH_TOKEN_EXPIRE_DAYS - 1
    )


def test_login_unchecked_is_short_session(client):
    _register(client)
    data = _login(client, remember_me="false")
    assert data["remember_me"] is False
    assert _jwt_lifetime_hours(data["refresh_token"]) <= (
        settings.SESSION_REFRESH_TOKEN_EXPIRE_HOURS
    )
    data = _login(client, remember_me="true")
    assert data["remember_me"] is True
    assert _jwt_lifetime_hours(data["refresh_token"]) > 24 * 7


def test_rotation_preserves_short_session_and_absolute_cap(client):
    data = _register(client, remember_me=False)
    now = datetime.now(UTC).replace(tzinfo=None)
    started = now - timedelta(hours=settings.SESSION_REFRESH_TOKEN_EXPIRE_HOURS - 1)
    # Session started 11h ago (of 12h): refreshing must not grant a
    # fresh 12h, only the remaining hour.
    _patch_row(
        data["refresh_token"],
        created_at=started,
        expires_at=started + timedelta(hours=settings.SESSION_REFRESH_TOKEN_EXPIRE_HOURS),
    )
    r = client.post("/auth/refresh", json={"refresh_token": data["refresh_token"]})
    assert r.status_code == 200, r.text
    rotated = r.json()
    assert rotated["remember_me"] is False
    assert _jwt_lifetime_hours(rotated["refresh_token"]) <= 1.1
    active = [row for row in _rows() if not row["is_revoked"]]
    assert len(active) == 1
    assert active[0]["remember_me"] is False
    assert active[0]["created_at"] == started


def test_rotation_past_absolute_cap_is_rejected(client):
    data = _register(client, remember_me=False)
    now = datetime.now(UTC).replace(tzinfo=None)
    # Stored expiry still in the future, but the session started past
    # its absolute cap: refresh must fail, not extend.
    _patch_row(
        data["refresh_token"],
        created_at=now - timedelta(hours=settings.SESSION_REFRESH_TOKEN_EXPIRE_HOURS + 1),
        expires_at=now + timedelta(hours=1),
    )
    r = client.post("/auth/refresh", json={"refresh_token": data["refresh_token"]})
    assert r.status_code == 401


def test_access_token_bounded_by_session_expiry(client):
    data = _register(client, remember_me=False)
    headers = {"Authorization": f"Bearer {data['access_token']}"}
    assert client.get("/auth/me", headers=headers).status_code == 200
    _patch_row(
        data["refresh_token"],
        expires_at=datetime.now(UTC).replace(tzinfo=None) - timedelta(minutes=1),
    )
    assert client.get("/auth/me", headers=headers).status_code == 401


def test_legacy_session_without_choice_rotates_as_long(client):
    data = _register(client)
    now = datetime.now(UTC).replace(tzinfo=None)
    # Pre-feature row: remember_me NULL and created long ago (it slid
    # forward on refresh). First rotation starts a fresh long window
    # instead of expiring immediately.
    _patch_row(
        data["refresh_token"],
        remember_me=None,
        created_at=now - timedelta(days=90),
        expires_at=now + timedelta(days=1),
    )
    r = client.post("/auth/refresh", json={"refresh_token": data["refresh_token"]})
    assert r.status_code == 200, r.text
    assert r.json()["remember_me"] is True
    assert _jwt_lifetime_hours(r.json()["refresh_token"]) > 24 * (
        settings.REFRESH_TOKEN_EXPIRE_DAYS - 1
    )
