"""0.5.1 security fixes: registration roles, provider URL rules,
zip-bomb cap, SSRF CGNAT, sandbox output cap, refresh-token reuse."""

import io
import uuid
import zipfile

from app.config import settings


def _register(client, email=None):
    email = email or f"s51-{uuid.uuid4().hex[:10]}@example.com"
    return client.post("/auth/register", json={"email": email, "password": "password123"})


def test_registration_always_open_first_admin_rest_non_admin(client):
    # Unlimited accounts: even with the legacy OPEN_REGISTRATION=false
    # in an old .env, later users register as non-admin.
    first = _register(client)
    assert first.status_code == 200, first.text
    settings.OPEN_REGISTRATION = False
    try:
        second = _register(client)
        assert second.status_code == 200, second.text
        third = _register(client)
        assert third.status_code == 200, third.text
    finally:
        settings.OPEN_REGISTRATION = True
    for resp, want_admin in ((first, True), (second, False), (third, False)):
        me = client.get(
            "/auth/me",
            headers={"Authorization": f"Bearer {resp.json()['access_token']}"},
        )
        assert me.status_code == 200, me.text
        assert me.json()["is_admin"] is want_admin


def test_email_case_insensitive(client):
    email = f"Case-{uuid.uuid4().hex[:8]}@Example.com"
    assert _register(client, email).status_code == 200
    r = client.post(
        "/auth/login",
        data={"username": email.lower(), "password": "password123"},
    )
    assert r.status_code == 200, r.text


def test_refresh_reuse_revokes_family(client, test_session_factory):
    r = _register(client)
    refresh = r.json()["refresh_token"]
    r2 = client.post("/auth/refresh", json={"refresh_token": refresh})
    assert r2.status_code == 200, r2.text
    new_refresh = r2.json()["refresh_token"]
    # Immediate reuse is the concurrent-tab race loser (rotation is
    # claimed atomically, exactly one winner): plain 401, winner's
    # session survives. See test_sweep_20261228_1754.
    assert client.post("/auth/refresh", json={"refresh_token": refresh}).status_code == 401
    r3 = client.post("/auth/refresh", json={"refresh_token": new_refresh})
    assert r3.status_code == 200, r3.text
    newest_refresh = r3.json()["refresh_token"]
    # Reuse after the grace window revokes everything, incl. the new one.
    import asyncio
    from datetime import UTC, datetime, timedelta

    async def _backdate():
        from sqlalchemy import update

        from app.auth import hash_token
        from app.db import RefreshToken

        async with test_session_factory() as session:
            await session.execute(
                update(RefreshToken)
                .where(RefreshToken.token_hash == hash_token(refresh))
                .values(
                    last_seen_at=datetime.now(UTC).replace(tzinfo=None)
                    - timedelta(minutes=5)
                )
            )
            await session.commit()

    asyncio.run(_backdate())
    assert client.post("/auth/refresh", json={"refresh_token": refresh}).status_code == 401
    assert client.post("/auth/refresh", json={"refresh_token": newest_refresh}).status_code == 401


def test_provider_url_rules(client):
    headers = {"Authorization": f"Bearer {_register(client).json()['access_token']}"}
    for bad in (
        "http://api.example.com/v1",  # public http = plaintext key
        "https://api.openai.com@evil.example/v1",  # embedded credentials
        "ftp://example.com/v1",
        "not-a-url",
    ):
        r = client.post("/providers", json={"name": "x", "base_url": bad}, headers=headers)
        assert r.status_code in (400, 422), (bad, r.text)
    # First user is instance admin: local Ollama-style URL allowed.
    r = client.post(
        "/providers", json={"name": "local", "base_url": "http://127.0.0.1:11434/v1"}, headers=headers
    )
    assert r.status_code == 201, r.text
    # Second (non-admin) user cannot point a provider at private space.
    headers2 = {"Authorization": f"Bearer {_register(client).json()['access_token']}"}
    r = client.post(
        "/providers", json={"name": "sneaky", "base_url": "http://169.254.169.254/latest"}, headers=headers2
    )
    assert r.status_code in (400, 422), r.text


def test_zip_bomb_capped():
    from app.skills.service import extract_zip_skill

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("SKILL.md", "# x\n" + "A" * 2_000_000)
    try:
        extract_zip_skill(buf.getvalue())
        raise AssertionError("oversized SKILL.md accepted")
    except ValueError:
        pass


def test_ssrf_blocks_cgnat():
    from app.tools.builtins import _ssrf_blocked

    assert _ssrf_blocked("http://100.64.0.1/") is not None
    assert _ssrf_blocked("http://127.0.0.1:8000/") is not None
    assert _ssrf_blocked("http://169.254.169.254/") is not None


def test_sandbox_output_capped():
    from app.tools.sandbox import run_python_sandboxed

    result = run_python_sandboxed("print('x' * 1000000)")
    assert len(result["stdout"]) <= 200_000
