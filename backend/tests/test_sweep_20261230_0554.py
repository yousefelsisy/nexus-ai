"""Regressions from the 2026-12-30 05:54 real-use backend sweep.

1. Deleting a skill that is assigned to an employee always failed
   409: the 04:54 rowcount-claim delete ran its bulk DELETE before
   the pending EmployeeSkill/SkillUsage ORM deletes were flushed,
   so the FK constraint fired. Unassigned skills deleted fine,
   which is why the 04:54 tests passed.
2. A provider/MCP secret containing CR/LF was accepted, then httpx's
   ``Illegal header value b'Bearer <secret>...'`` error echoed the
   whole secret into stored task errors and MCP discover results
   (and therefore into database exports). Secrets with control
   characters are now refused, and transport error messages are
   redacted as defense in depth for legacy stored secrets.
3. Memory secret detection missed Square access tokens
   (the ``sq0atp`` prefix + hyphen + 22 chars, under the generic
   long-token length).
"""

import asyncio
import itertools

import httpx

from app.main import app
from app.memory.service import contains_secret
from app.text_validation import clean_secret_value, redact_secret

_counter = itertools.count(1)


def _setup(client):
    n = next(_counter)
    client.post(
        "/auth/register",
        json={"email": f"sweep0554-{n}@example.com", "password": "password123"},
    )
    login = client.post(
        "/auth/login",
        data={"username": f"sweep0554-{n}@example.com", "password": "password123"},
    )
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
    cid = client.post("/companies", json={"name": f"Sweep0554-{n}"}, headers=headers).json()["id"]
    return headers, cid


def _employee_with_skill(client, headers, cid):
    eid = client.post(
        f"/employees?company_id={cid}",
        json={"name": "Worker", "role": "Dev"},
        headers=headers,
    ).json()["id"]
    skid = client.post(
        f"/skills?company_id={cid}",
        json={"company_id": cid, "name": "Assigned", "instructions": "do x"},
        headers=headers,
    ).json()["id"]
    r = client.post(
        f"/skills/employees/{eid}?company_id={cid}",
        json={"company_id": cid, "skill_id": skid},
        headers=headers,
    )
    assert r.status_code in (200, 201), r.text
    return eid, skid


def test_delete_assigned_skill(client):
    headers, cid = _setup(client)
    eid, skid = _employee_with_skill(client, headers, cid)
    r = client.delete(f"/skills/{skid}?company_id={cid}", headers=headers)
    assert r.status_code == 200, r.text
    rows = client.get(f"/skills/employees/{eid}?company_id={cid}", headers=headers).json()
    assert all(row["skill_id"] != skid for row in rows)


def test_concurrent_delete_assigned_skill_exactly_one(client):
    headers, cid = _setup(client)
    _eid, skid = _employee_with_skill(client, headers, cid)

    async def run():
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(
            transport=transport, base_url="http://127.0.0.1"
        ) as ac:
            async def delete():
                r = await ac.delete(f"/skills/{skid}?company_id={cid}", headers=headers)
                return r.status_code

            return await asyncio.gather(*(delete() for _ in range(6)))

    codes = asyncio.run(run())
    assert codes.count(200) == 1, codes
    assert all(c == 404 for c in codes if c != 200), codes


def test_provider_secret_with_crlf_rejected(client):
    headers, _cid = _setup(client)
    r = client.post(
        "/providers",
        json={
            "name": "Inj",
            "base_url": "https://api.example.com/v1",
            "secret": "abc\r\nInjected-Header: evil",
        },
        headers=headers,
    )
    assert r.status_code == 422, r.text
    ok = client.post(
        "/providers",
        json={"name": "Clean", "base_url": "https://api.example.com/v1", "secret": "sk-clean"},
        headers=headers,
    )
    assert ok.status_code == 201, ok.text
    r = client.patch(
        f"/providers/{ok.json()['id']}",
        json={"secret": "xyz\nInjected: evil"},
        headers=headers,
    )
    assert r.status_code == 422, r.text


def test_mcp_secret_with_crlf_rejected(client):
    headers, cid = _setup(client)
    r = client.post(
        f"/tools/mcp-servers?company_id={cid}",
        json={
            "company_id": cid,
            "name": "McpInj",
            "transport": "http",
            "url": "https://mcp.example.com/mcp",
            "secret_value": "abc\r\nInjected: evil",
        },
        headers=headers,
    )
    assert r.status_code == 422, r.text


def test_clean_secret_value():
    assert clean_secret_value(None) is None
    assert clean_secret_value("sk-abc123") == "sk-abc123"
    for bad in ("a\r\nb", "a\nb", "a\x00b", "a\tb"):
        try:
            clean_secret_value(bad)
        except ValueError:
            pass
        else:  # pragma: no cover
            raise AssertionError(f"accepted {bad!r}")


def test_redact_secret_from_transport_errors():
    secret = "chatsecret\r\nInjected3: evil"
    msg = "Illegal header value b'Bearer chatsecret\\r\\nInjected3: evil'"
    out = redact_secret(msg, secret)
    assert "chatsecret" not in out
    assert "Injected3" not in out
    # Plain echo (provider error body quoting the key back).
    out = redact_secret("bad key sk-plainsecret123 provided", "sk-plainsecret123")
    assert "sk-plainsecret123" not in out
    # Unrelated messages pass through untouched.
    assert redact_secret("Connection refused", "sk-x") == "Connection refused"
    assert redact_secret("Connection refused", None) == "Connection refused"


def test_memory_square_tokens_refused():
    # Built dynamically so no literal provider-token pattern sits in
    # the repo (GitHub push protection flags even fake test tokens).
    access_token = "sq0" + "atp-" + "abcdefghijklmnopqrstuv"
    assert contains_secret(f"square {access_token} done")
    secret_token = "sq0" + "csp-" + "abcdefghijklmnopqrstuvwxyz0123456789ABCDEFG"
    assert contains_secret(secret_token)
    # Benign lookalikes still pass.
    assert not contains_secret("ticket AB12.CD34.EF56 was closed by support")
    assert not contains_secret("call the supplier on 01001234567 tomorrow")
