"""Regressions from the 2026-12-30 04:54 real-use backend sweep.

1. Concurrent deletes of the same row all reported success: the
   endpoints checked existence, then deleted without verifying they
   were the request that actually removed the row, so 6 parallel
   DELETEs of one employee/task/company/board-card/skill/MCP-server/
   tool-grant/notification returned 200 for (almost) every caller —
   and side effects tied to "I deleted it" (task tombstone, MCP/company
   secret purge, member-removal audit rows) ran per caller. Exactly
   one caller may succeed; the rest get 404.
2. Memory secret detection missed the empty-user URL password form
   (``redis://:password@host``) and Sentry DSNs, while rejecting a
   benign git commit SHA (40-char hex) as a generic long token.
"""

import asyncio
import itertools

import httpx

from app.main import app
from app.memory.service import contains_secret

_counter = itertools.count(1)


def _setup(client):
    n = next(_counter)
    client.post(
        "/auth/register",
        json={"email": f"delrace{n}@example.com", "password": "password123"},
    )
    login = client.post(
        "/auth/login",
        data={"username": f"delrace{n}@example.com", "password": "password123"},
    )
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
    cid = client.post("/companies", json={"name": f"DelRace{n}"}, headers=headers).json()["id"]
    return headers, cid


def _race_delete(headers, url, n=6):
    async def run():
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(
            transport=transport, base_url="http://127.0.0.1"
        ) as ac:
            async def delete():
                r = await ac.delete(url, headers=headers)
                return r.status_code

            return await asyncio.gather(*(delete() for _ in range(n)))

    return asyncio.run(run())


def _assert_exactly_one(codes):
    assert sum(1 for c in codes if c in (200, 204)) == 1, codes
    assert all(c == 404 for c in codes if c not in (200, 204)), codes


def test_concurrent_employee_delete_exactly_one(client):
    headers, cid = _setup(client)
    eid = client.post(
        f"/employees?company_id={cid}",
        json={"name": "Race", "role": "Dev"},
        headers=headers,
    ).json()["id"]
    _assert_exactly_one(_race_delete(headers, f"/employees/{eid}?company_id={cid}"))


def test_concurrent_task_delete_exactly_one(client):
    headers, cid = _setup(client)
    eid = client.post(
        f"/employees?company_id={cid}",
        json={"name": "Race", "role": "Dev"},
        headers=headers,
    ).json()["id"]
    tid = client.post(
        f"/tasks?company_id={cid}",
        json={"title": "Race", "prompt": "x", "employee_id": eid},
        headers=headers,
    ).json()["id"]
    _assert_exactly_one(_race_delete(headers, f"/tasks/{tid}?company_id={cid}"))


def test_concurrent_company_delete_exactly_one(client):
    headers, _cid = _setup(client)
    cid = client.post(
        "/companies", json={"name": "DelRaceCo"}, headers=headers
    ).json()["id"]
    _assert_exactly_one(_race_delete(headers, f"/companies/{cid}"))


def test_concurrent_board_card_delete_exactly_one(client):
    headers, cid = _setup(client)
    card = client.post(
        f"/boards/{cid}/cards",
        json={"board": "tasks", "title": "Race", "column": "planned"},
        headers=headers,
    ).json()["id"]
    _assert_exactly_one(_race_delete(headers, f"/boards/{cid}/cards/{card}"))


def test_concurrent_skill_delete_exactly_one(client):
    headers, cid = _setup(client)
    n = next(_counter)
    sid = client.post(
        f"/skills?company_id={cid}",
        json={
            "company_id": cid,
            "name": f"raceskill{n}",
            "description": "d",
            "instructions": "do x",
        },
        headers=headers,
    ).json()["id"]
    _assert_exactly_one(_race_delete(headers, f"/skills/{sid}?company_id={cid}"))


def test_concurrent_grant_delete_exactly_one(client):
    headers, cid = _setup(client)
    eid = client.post(
        f"/employees?company_id={cid}",
        json={"name": "Race", "role": "Dev"},
        headers=headers,
    ).json()["id"]
    gid = client.post(
        f"/tools/grants?company_id={cid}",
        json={
            "employee_id": eid,
            "tool_name": "filesystem.read",
            "constraints": {"access": "restricted", "paths": ["/tmp"]},
        },
        headers=headers,
    ).json()["id"]
    _assert_exactly_one(_race_delete(headers, f"/tools/grants/{gid}?company_id={cid}"))


def test_concurrent_mcp_server_delete_exactly_one(client):
    headers, cid = _setup(client)
    n = next(_counter)
    mid = client.post(
        f"/tools/mcp-servers?company_id={cid}",
        json={"name": f"racemcp{n}", "transport": "stdio", "command": "echo", "args": ["hi"]},
        headers=headers,
    ).json()["id"]
    _assert_exactly_one(
        _race_delete(headers, f"/tools/mcp-servers/{mid}?company_id={cid}")
    )


def test_concurrent_notification_delete_exactly_one(client):
    headers, cid = _setup(client)
    client.post(f"/companies/{cid}/notifications/test", json={}, headers=headers)
    items = client.get(f"/companies/{cid}/notifications", headers=headers).json()
    if isinstance(items, dict):
        items = items.get("items", items.get("notifications", []))
    assert items, "test notification should exist"
    nid = items[0]["id"]
    _assert_exactly_one(
        _race_delete(headers, f"/companies/{cid}/notifications/{nid}")
    )


def test_memory_empty_user_url_password_and_sentry_dsn():
    assert contains_secret("redis://:Sup3rPass@cache.example.com:6379/0")
    assert contains_secret(
        "https://abcdef0123456789abcdef0123456789@o123456.ingest.sentry.io/7654321"
    )
    # Ordinary URLs with ports/paths still pass.
    assert not contains_secret("see https://example.com:8080/some/path")
    assert not contains_secret("docs at https://docs.sentry.io/platforms/python/")


def test_memory_git_sha_allowed_longer_hex_still_secret():
    assert not contains_secret(
        "commit 9fceb02d0ae598e95dc970b74767f19372d61af8 fixed it"
    )
    # 64-char hex (private-key shaped) is still refused.
    assert contains_secret("ab" * 32)


def test_linked_manual_card_delete_keeps_task(client):
    # Frontend sweep 04:54 flagged this; its seed task never existed
    # (405), so pin the real behavior: deleting a manual card that
    # links to a task must not touch the task.
    headers, cid = _setup(client)
    eid = client.post(
        f"/employees?company_id={cid}",
        json={"name": "Linked", "role": "Dev"},
        headers=headers,
    ).json()["id"]
    tid = client.post(
        f"/tasks?company_id={cid}",
        json={"title": "Keep me", "prompt": "x", "employee_id": eid},
        headers=headers,
    ).json()["id"]
    card_id = client.post(
        f"/boards/{cid}/cards",
        json={
            "board": "tasks",
            "column": "planned",
            "title": "Linked card",
            "task_id": tid,
        },
        headers=headers,
    ).json()["id"]
    r = client.delete(f"/boards/{cid}/cards/{card_id}", headers=headers)
    assert r.status_code == 200, r.text
    r = client.get(f"/tasks/{tid}?company_id={cid}", headers=headers)
    assert r.status_code == 200 and r.json()["title"] == "Keep me"
