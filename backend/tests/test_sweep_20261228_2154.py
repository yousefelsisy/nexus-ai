"""Real-use sweep 2026-12-28 21:54 regressions (tool-access priority).

Live probes found: (1) a full filesystem grant could read
credentials.json/.npmrc/.netrc/app-secret.txt -- the credential-file
blocklist was narrower than the promise ("secret/password files
always stay blocked") and than the export/project filters;
(2) concurrent duplicate grant creates inserted twin rows and then
500'd every later create/execute for that employee+tool;
(3) restricted web domains pasted as URLs ("https://example.com",
"*.example.com", "example.com:443") were stored raw and silently
never matched; (4) relative restricted folders silently resolved
against the server working directory.
"""

import asyncio
import json


def _setup(client, email):
    r = client.post("/auth/register", json={"email": email, "password": "password123"})
    assert r.status_code in (200, 201), r.text
    h = {"Authorization": f"Bearer {r.json()['access_token']}"}
    cid = client.post("/companies", json={"name": "Sweep2154"}, headers=h).json()["id"]
    eid = client.post(
        f"/employees?company_id={cid}", json={"name": "E", "role": "A"}, headers=h
    ).json()["id"]
    return h, cid, eid


def _grant(client, h, cid, eid, tool, constraints):
    return client.post(
        f"/tools/grants?company_id={cid}",
        headers=h,
        json={"employee_id": eid, "tool_name": tool, "constraints": constraints},
    )


def _execute(client, h, cid, eid, tool, args):
    return client.post(
        f"/tools/execute?company_id={cid}",
        headers=h,
        json={"employee_id": eid, "tool_name": tool, "args": args},
    )


def test_full_grant_still_blocks_credential_files(client, tmp_path):
    h, cid, eid = _setup(client, "s2154_cred@example.com")
    assert _grant(client, h, cid, eid, "filesystem.read", {"access": "full"}).status_code == 201
    for name in (
        "credentials.json", "credentials", ".npmrc", ".netrc", ".pypirc",
        ".git-credentials", "app-secret.txt", "secrets.yaml", "passwords.json",
        "my-password.txt",
    ):
        f = tmp_path / name
        f.write_text("x")
        r = _execute(client, h, cid, eid, "filesystem.read", {"path": str(f)})
        assert r.status_code == 403, (name, r.text)
    # Innocent lookalikes stay readable.
    for name in ("secretary-notes.txt", "normal.txt"):
        f = tmp_path / name
        f.write_text("ok")
        r = _execute(client, h, cid, eid, "filesystem.read", {"path": str(f)})
        assert r.status_code == 200, (name, r.text)


def test_restricted_domains_normalized_and_validated(client):
    h, cid, eid = _setup(client, "s2154_dom@example.com")
    r = _grant(
        client, h, cid, eid, "web.fetch",
        {"domains": ["https://Example.COM/some/path", "*.example.org", "example.net:443",
                     ".example.io", "example.com"]},
    )
    assert r.status_code == 201, r.text
    assert json.loads(r.json()["constraints"])["domains"] == [
        "example.com", "example.org", "example.net", "example.io",
    ]
    # Normalized domain actually matches at check time (fetch itself
    # may fail on network/SSRF, but it must not be grant-denied).
    r = _execute(client, h, cid, eid, "web.fetch", {"url": "https://example.com/"})
    assert r.status_code == 200, r.text
    r = _grant(client, h, cid, eid, "web.search", {"domains": ["not a domain!!"]})
    assert r.status_code == 422, r.text
    r = _grant(client, h, cid, eid, "web.search", {"domains": ["under_score.com"]})
    assert r.status_code == 422, r.text


def test_restricted_folder_must_be_absolute(client, tmp_path):
    h, cid, eid = _setup(client, "s2154_rel@example.com")
    r = _grant(client, h, cid, eid, "filesystem.read", {"paths": ["relative/docs"]})
    assert r.status_code == 422, r.text
    r = _grant(client, h, cid, eid, "filesystem.read", {"paths": [str(tmp_path)]})
    assert r.status_code == 201, r.text


def test_duplicate_grant_rejected_and_legacy_duplicates_tolerated(client, tmp_path):
    h, cid, eid = _setup(client, "s2154_dup@example.com")
    assert _grant(client, h, cid, eid, "filesystem.read", {"access": "full"}).status_code == 201
    r = _grant(client, h, cid, eid, "filesystem.read", {"access": "full"})
    assert r.status_code == 422, r.text

    # Simulate a pre-index database holding twin rows: execute and
    # create must not 500 (earliest grant wins).
    from sqlalchemy import text

    from app import db

    async def _plant_duplicate():
        async with db.async_session_factory() as session:
            await session.execute(
                text(
                    "INSERT INTO tool_grants (id, employee_id, company_id, owner_user_id,"
                    " tool_name, constraints, created_at)"
                    " SELECT 'dup2154dup2154dup2154dup2154du', employee_id, company_id,"
                    " owner_user_id, tool_name, constraints, created_at FROM tool_grants"
                    " WHERE employee_id = :eid"
                ),
                {"eid": eid},
            )
            await session.commit()

    # The unique constraint would reject the plant on a fresh DB;
    # rebuild the table without it to reproduce the legacy state.
    async def _drop_constraint():
        async with db.engine.begin() as conn:
            await conn.execute(text("ALTER TABLE tool_grants RENAME TO tg_old2154"))
            await conn.execute(text(
                "CREATE TABLE tool_grants (id VARCHAR(36) PRIMARY KEY,"
                " employee_id VARCHAR(36) NOT NULL, company_id VARCHAR(36) NOT NULL,"
                " owner_user_id VARCHAR(36) NOT NULL, tool_name VARCHAR(100) NOT NULL,"
                " constraints TEXT, created_at DATETIME NOT NULL)"
            ))
            await conn.execute(text("INSERT INTO tool_grants SELECT * FROM tg_old2154"))
            await conn.execute(text("DROP TABLE tg_old2154"))

    asyncio.run(_drop_constraint())
    asyncio.run(_plant_duplicate())
    f = tmp_path / "a.txt"
    f.write_text("hi")
    r = _execute(client, h, cid, eid, "filesystem.read", {"path": str(f)})
    assert r.status_code == 200, r.text
    r = _grant(client, h, cid, eid, "filesystem.read", {"access": "full"})
    assert r.status_code == 422, r.text

    async def _sync_index():
        async with db.engine.begin() as conn:
            return await conn.run_sync(db.sync_tool_grant_unique_index)

    assert asyncio.run(_sync_index()) is False  # duplicates block it, no crash


def test_web_fetch_redirect_to_private_blocked(monkeypatch):
    """Redirect hops re-run the SSRF guard (live DNS here maps public
    names to a fake-ip range, so this hop logic is unit-verified)."""
    import httpx

    from app.tools import builtins

    monkeypatch.setattr(builtins, "proxy_kwargs", lambda url: {})
    monkeypatch.setattr(
        builtins, "_ssrf_blocked",
        lambda url: "Blocked non-public" if "127.0.0.1" in url else None,
    )

    def handler(request):
        if "redirect" in str(request.url):
            return httpx.Response(302, headers={"Location": "http://127.0.0.1:9/secret"})
        return httpx.Response(200, text="public", headers={"content-type": "text/html"})

    real_client = httpx.AsyncClient

    def fake_client(*args, **kwargs):
        kwargs["transport"] = httpx.MockTransport(handler)
        return real_client(*args, **kwargs)

    monkeypatch.setattr(builtins.httpx, "AsyncClient", fake_client)
    result = asyncio.run(
        builtins.execute_web_fetch({"url": "https://public.example/redirect"})
    )
    assert result["ok"] is False
    assert "Blocked" in result["error"]
    result = asyncio.run(builtins.execute_web_fetch({"url": "https://public.example/ok"}))
    assert result["ok"] is True
