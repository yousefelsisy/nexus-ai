"""Regressions from the 2026-12-28 17:54 real-use backend sweep.

1. Refresh-token rotation was check-then-act: 8 concurrent
   refreshes with the same token ALL succeeded live, each minting
   a fresh session, so reuse/theft detection never fired. The old
   token is now claimed atomically (exactly one winner), and a
   loser landing within a short grace window gets a plain 401
   instead of triggering the theft response that would kill the
   winner's session. Reuse after the grace window still revokes
   every session for the user.

2. Provider base_url validation only checked literal IPs/local
   names: a non-admin could create a provider at a public hostname
   resolving to loopback (127.0.0.1.nip.io) and the server would
   send the stored API key to that local service on probe/task
   calls. Non-admin provider URLs now get the same resolved-host
   check MCP URLs already had, at create/patch and at probe time.
   The instance admin keeps local targets (Ollama etc.).
"""

import asyncio
from datetime import UTC, datetime, timedelta


def _register(client, email):
    r = client.post("/auth/register", json={"email": email, "password": "password123"})
    assert r.status_code in (200, 201), r.text
    return r.json()


def test_refresh_rotation_grace_then_theft(client, test_session_factory):
    data = _register(client, "refresh1754@example.com")
    old_refresh = data["refresh_token"]

    rotated = client.post("/auth/refresh", json={"refresh_token": old_refresh})
    assert rotated.status_code == 200, rotated.text
    new_refresh = rotated.json()["refresh_token"]

    # Immediate reuse (the concurrent-tab loser): plain 401, and
    # the winner's session must NOT be killed by theft response.
    reuse = client.post("/auth/refresh", json={"refresh_token": old_refresh})
    assert reuse.status_code == 401, reuse.text
    winner = client.post("/auth/refresh", json={"refresh_token": new_refresh})
    assert winner.status_code == 200, winner.text
    newest_refresh = winner.json()["refresh_token"]

    # Backdate the rotation stamp past the grace window: reuse of
    # the long-rotated token is theft again and kills all sessions.
    async def _backdate():
        from sqlalchemy import update

        from app.auth import hash_token
        from app.db import RefreshToken

        async with test_session_factory() as session:
            await session.execute(
                update(RefreshToken)
                .where(RefreshToken.token_hash == hash_token(old_refresh))
                .values(
                    last_seen_at=datetime.now(UTC).replace(tzinfo=None)
                    - timedelta(minutes=5)
                )
            )
            await session.commit()

    asyncio.run(_backdate())
    theft = client.post("/auth/refresh", json={"refresh_token": old_refresh})
    assert theft.status_code == 401, theft.text
    killed = client.post("/auth/refresh", json={"refresh_token": newest_refresh})
    assert killed.status_code == 401, killed.text


def test_provider_url_resolved_private_rejected_for_non_admin(client, monkeypatch):
    admin = _register(client, "provadmin1754@example.com")  # first = instance admin
    member = _register(client, "provmember1754@example.com")
    h_admin = {"Authorization": f"Bearer {admin['access_token']}"}
    h_member = {"Authorization": f"Bearer {member['access_token']}"}

    async def _resolves_private(url):
        return True

    async def _resolves_public(url):
        return False

    # Public name resolving to loopback: non-admin rejected...
    monkeypatch.setattr("app.netenv.resolved_host_is_nonpublic", _resolves_private)
    r = client.post(
        "/providers",
        json={"name": "Sneaky", "base_url": "https://127.0.0.1.nip.io/v1", "secret": "k"},
        headers=h_member,
    )
    assert r.status_code == 422, r.text

    # ...instance admin keeps local targets.
    r = client.post(
        "/providers",
        json={"name": "LocalOk", "base_url": "https://127.0.0.1.nip.io/v1", "secret": "k"},
        headers=h_admin,
    )
    assert r.status_code == 201, r.text

    # Genuinely public host: non-admin fine at create...
    monkeypatch.setattr("app.netenv.resolved_host_is_nonpublic", _resolves_public)
    r = client.post(
        "/providers",
        json={"name": "Public", "base_url": "https://api.example.com/v1", "secret": "k"},
        headers=h_member,
    )
    assert r.status_code == 201, r.text
    pid = r.json()["id"]

    # ...but if DNS later points it at loopback, probe is blocked
    # before the stored key is sent anywhere.
    monkeypatch.setattr("app.netenv.resolved_host_is_nonpublic", _resolves_private)
    r = client.post(f"/providers/{pid}/probe", headers=h_member)
    assert r.status_code == 422, r.text

    # Patching onto a private-resolving host is rejected too.
    r = client.patch(
        f"/providers/{pid}",
        json={"base_url": "https://127.0.0.1.nip.io/v1"},
        headers=h_member,
    )
    assert r.status_code == 422, r.text
