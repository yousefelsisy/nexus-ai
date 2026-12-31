"""Mega sweep 2026-12-31 backend regressions.

Cycle A (the five confirmed cycle-5 errors):
1. Memory secret scan missed short labeled passwords, many
   other-language labels, lowercase IBAN, totp/cvv/session/wifi
   labels, fullwidth/zero-width/spaced labels, arrow separators
   and Arabic-Indic digits.
2. SSRF: loopback wildcard-DNS domains (sslip/nip/xip/traefik.me/
   vcap.me/fuf.me), home.arpa/.lan/.home and octal embedded quads
   were classified public.
3. Proposal decide silently ignored action_payload.
4. Archived freeze bypass via POST /memory/retention/run without
   company_id.
5. MCP non-dict result crashed with AttributeError (500).
"""

import asyncio
import uuid
from datetime import UTC, datetime, timedelta

import pytest

from app.memory.service import contains_secret
from app.netenv import is_local_host, outbound_url_error
from app.tools.mcp_client import (
    HttpMcpSession,
    McpConnectionError,
    StdioMcpSession,
)


def _auth(client, email=None):
    email = email or f"mega-{uuid.uuid4().hex[:8]}@example.com"
    client.post("/auth/register", json={"email": email, "password": "password123"})
    login = client.post(
        "/auth/login", data={"username": email, "password": "password123"}
    )
    return {"Authorization": f"Bearer {login.json()['access_token']}"}


def _company_employee(client, headers):
    company_id = client.post(
        "/companies", json={"name": "Mega Co"}, headers=headers
    ).json()["id"]
    employee_id = client.post(
        f"/employees?company_id={company_id}",
        json={"name": "Alice", "role": "dev"},
        headers=headers,
    ).json()["id"]
    return company_id, employee_id


# --- A1. Secret scan ---------------------------------------------------


def test_short_and_multilingual_secret_labels_detected():
    for text in (
        "password: Hunter2",
        "password: abc123",
        "passwd=abc123",
        "pwd: hunter2",
        "my password is Hunter2",
        "senha: Hunter2",
        "пароль: Hunter2",
        "wachtwoord: Hunter2",
        "şifre: Hunter2",
        "hasło: Hunter2",
        "κωδικός: Hunter2",
        "סיסמה: Hunter2",
        "密码: Hunter2",
        "パスワード: Hunter2",
        "비밀번호: Hunter2",
        "kata sandi: Hunter2",
        "de89370400440532013000",
        "totp: 123456",
        "authenticator code: 123456",
        "2fa: 123456",
        "one-time code: 123456",
        "security code: 123",
        "cvv: 123",
        "card pin: 1234",
        "session_id=abc123xyz",
        "cookie: session=abc123xyz",
        "wifi key: Hunter2",
        "network key: Hunter2",
        "wifi password: abc123",
        "ｐａｓｓｗｏｒｄ：Ｈｕｎｔｅｒ２",
        "pass\u200bword: Hunter2",
        "p a s s w o r d: Hunter2",
        "password -> Hunter2",
        "كود التحقق: ٧٣١٩٠٥",
        "pin: ٤٨٢٩",
    ):
        assert contains_secret(text), text


def test_benign_prose_still_passes_after_short_label_rule():
    for text in (
        "password: required",
        "the password is in the vault",
        "A password is required for login",
        "the pin is required for entry",
        "mot de passe requis pour entrer",
        "api key is required for access",
        "secret answer: required",
        "network: office",
        "session: morning meeting",
        "cvv is required at checkout",
        "wifi is down in the office",
        "DE00 3704 0044 0532 0130 00",
    ):
        assert not contains_secret(text), text


def test_short_secret_memory_rejected(client):
    headers = _auth(client)
    company_id, _ = _company_employee(client, headers)
    rejected = client.post(
        "/memory",
        json={
            "company_id": company_id,
            "title": "note",
            "content": "password: Hunter2",
            "scope": "company",
        },
        headers=headers,
    )
    assert rejected.status_code == 400, rejected.text


# --- A2. SSRF loopback domains ------------------------------------------


def test_loopback_wildcard_and_home_hosts_are_local():
    for host in (
        "7f000001.sslip.io",
        "7f000001.nip.io",
        "2130706433.xip.io",
        "2130706433.traefik.me",
        "vcap.me",
        "app.vcap.me",
        "traefik.me",
        "app.traefik.me",
        "fuf.me",
        "nas.home.arpa",
        "router.lan",
        "printer.home",
        "0177.0.0.1.nip.io",
        "0x7f.0.0.1.nip.io",
    ):
        assert is_local_host(host), host
    for host in (
        "example.com",
        "api.openai.com",
        "8.8.8.8.nip.io",
        "home.example.com",
        "lan.example.com",
    ):
        assert not is_local_host(host), host
    for url in (
        "https://vcap.me/v1",
        "https://app.traefik.me/v1",
        "https://nas.home.arpa/v1",
        "https://7f000001.sslip.io/v1",
    ):
        assert outbound_url_error(url, allow_local=False, label="provider"), url


def test_non_admin_provider_loopback_domain_refused(client):
    _auth(client)  # first account is the instance admin
    headers = _auth(client)
    resp = client.post(
        "/providers",
        json={"name": "P", "base_url": "https://vcap.me/v1", "secret": "sk-test123456"},
        headers=headers,
    )
    assert resp.status_code == 422, resp.text


# --- A3. Proposal action_payload -----------------------------------------


def _proposal(client, headers, company_id, employee_id):
    action = client.post(
        f"/actions?company_id={company_id}",
        json={
            "employee_id": employee_id,
            "action": "create_department",
            "payload": {"dept_data": {"name": "OriginalDept"}},
        },
        headers=headers,
    )
    assert action.status_code == 200, action.text
    assert action.json()["proposal_id"], action.text
    return action.json()["proposal_id"]


def test_proposal_approve_uses_edited_action_payload(client):
    headers = _auth(client)
    company_id, employee_id = _company_employee(client, headers)
    proposal_id = _proposal(client, headers, company_id, employee_id)
    decided = client.post(
        f"/actions/proposals/{proposal_id}/decide?company_id={company_id}",
        json={
            "decision": "approve",
            "action_payload": {"dept_data": {"name": "EditedDept"}},
        },
        headers=headers,
    )
    assert decided.status_code == 200, decided.text
    assert decided.json()["status"] == "executed"
    depts = client.get(
        f"/org/departments?company_id={company_id}", headers=headers
    ).json()
    names = [d["name"] for d in depts]
    assert "EditedDept" in names
    assert "OriginalDept" not in names


def test_proposal_reject_with_action_payload_refused(client):
    headers = _auth(client)
    company_id, employee_id = _company_employee(client, headers)
    proposal_id = _proposal(client, headers, company_id, employee_id)
    decided = client.post(
        f"/actions/proposals/{proposal_id}/decide?company_id={company_id}",
        json={
            "decision": "reject",
            "action_payload": {"dept_data": {"name": "EditedDept"}},
        },
        headers=headers,
    )
    assert decided.status_code == 422, decided.text
    # Still pending: a plain reject then works.
    again = client.post(
        f"/actions/proposals/{proposal_id}/decide?company_id={company_id}",
        json={"decision": "reject"},
        headers=headers,
    )
    assert again.status_code == 200, again.text
    assert again.json()["status"] == "rejected"


def test_proposal_approve_bad_action_payload_stays_pending(client):
    headers = _auth(client)
    company_id, employee_id = _company_employee(client, headers)
    proposal_id = _proposal(client, headers, company_id, employee_id)
    decided = client.post(
        f"/actions/proposals/{proposal_id}/decide?company_id={company_id}",
        json={
            "decision": "approve",
            "action_payload": {"name": "FlatDept"},
        },
        headers=headers,
    )
    assert decided.status_code == 422, decided.text
    props = client.get(
        f"/actions/proposals?company_id={company_id}", headers=headers
    ).json()
    prop = next(p for p in props if p["id"] == proposal_id)
    assert prop["status"] == "pending"


# --- A4. Retention archived freeze ---------------------------------------


def test_retention_without_company_id_skips_archived_company(client):
    headers = _auth(client)
    company_id, _ = _company_employee(client, headers)
    created = client.post(
        "/memory",
        json={
            "company_id": company_id,
            "title": "Expired",
            "content": "frozen note",
            "scope": "company",
        },
        headers=headers,
    )
    assert created.status_code in (200, 201), created.text
    memory_id = created.json()["id"]

    from app import db
    from app.models.memory import Memory

    async def _expire():
        async with db.async_session_factory() as session:
            memory = await session.get(Memory, memory_id)
            memory.expires_at = datetime.now(UTC).replace(tzinfo=None) - timedelta(
                days=1
            )
            await session.commit()

    asyncio.run(_expire())
    archived = client.post(f"/companies/{company_id}/archive", headers=headers)
    assert archived.status_code == 200, archived.text

    run = client.post(
        "/memory/retention/run",
        json={"policy": "delete"},
        headers=headers,
    )
    assert run.status_code == 200, run.text
    assert run.json()["processed"] == 0
    still = client.get(f"/memory/{memory_id}", headers=headers)
    assert still.status_code == 200, still.text


# --- A5. MCP malformed result ---------------------------------------------


@pytest.mark.asyncio
async def test_mcp_http_non_dict_result_is_connection_error(monkeypatch):
    session = HttpMcpSession("https://example.com/mcp")

    async def fake_post(payload):
        return {"jsonrpc": "2.0", "id": payload.get("id"), "result": []}

    monkeypatch.setattr(session, "_post", fake_post)
    with pytest.raises(McpConnectionError):
        await session.list_tools()
    with pytest.raises(McpConnectionError):
        await session.call_tool("t", {})


@pytest.mark.asyncio
async def test_mcp_stdio_non_dict_result_is_connection_error(monkeypatch):
    session = StdioMcpSession("true", [])

    async def fake_send(method, params=None):
        return {"jsonrpc": "2.0", "id": 1, "result": "nope"}

    monkeypatch.setattr(session, "_send_request", fake_send)
    with pytest.raises(McpConnectionError):
        await session.list_tools()
    with pytest.raises(McpConnectionError):
        await session.call_tool("t", {})


@pytest.mark.asyncio
async def test_mcp_stdio_non_dict_line_is_connection_error():
    import sys

    session = StdioMcpSession(
        sys.executable,
        ["-c", "import sys; sys.stdin.readline(); print('[1,2,3]', flush=True)"],
    )
    with pytest.raises(McpConnectionError):
        await session.connect()
    await session.close()


# --- Cycle B (cycle 2) ---------------------------------------------------


def test_quoted_and_short_secret_labels_detected():
    for text in (
        "'password': 'hunter2'",
        '"password": "hunter2"',
        '{"client_secret": "abc123"}',
        "pass: hunter2",
        "secret: hunter2",
        "token: hunter2",
        "client_secret: hunter2",
        "client-secret: abcdef",
        "كلمة السرHunter2",
        "الباسوردHunter2",
        "كلمة المرورHunter2",
    ):
        assert contains_secret(text), text
    for text in (
        "token: expired",
        "secret: recipe",
        "pass: valid",
        "client_secret is required",
        "'password': 'required'",
        "كلمة السر مطلوبة للدخول",
    ):
        assert not contains_secret(text), text


def test_ssrf_hex_quad_single_label_and_svc_are_local():
    for host in (
        "7f.0.0.1.nip.io",
        "7f.0.0.1.sslip.io",
        "c0.a8.1.1.nip.io",
        "intranet",
        "metadata",
        "db",
        "redis",
        "api.svc",
        "api.default.svc",
    ):
        assert is_local_host(host), host
    for host in ("example.com", "a.b.c.d.example.com", "8.8.8.8.nip.io"):
        assert not is_local_host(host), host


def test_board_negative_position_refused(client):
    headers = _auth(client)
    company_id, _ = _company_employee(client, headers)
    created = client.post(
        f"/boards/{company_id}/cards",
        json={"board": "tasks", "column": "planned", "title": "C", "position": -5},
        headers=headers,
    )
    assert created.status_code == 422, created.text
    ok = client.post(
        f"/boards/{company_id}/cards",
        json={"board": "tasks", "column": "planned", "title": "C", "position": 0},
        headers=headers,
    )
    assert ok.status_code in (200, 201), ok.text
    card_id = ok.json()["id"]
    patched = client.patch(
        f"/boards/{company_id}/cards/{card_id}",
        json={"position": -1},
        headers=headers,
    )
    assert patched.status_code == 422, patched.text


def test_chat_system_role_refused(client):
    headers = _auth(client)
    company_id, employee_id = _company_employee(client, headers)
    thread_id = client.get(
        f"/chat/threads/{employee_id}?company_id={company_id}", headers=headers
    ).json()["id"]
    for role in ("system", "employee", "assistant"):
        resp = client.post(
            f"/chat/threads/{thread_id}/messages?company_id={company_id}",
            json={"content": "x", "role": role},
            headers=headers,
        )
        assert resp.status_code == 422, (role, resp.text)
    ok = client.post(
        f"/chat/threads/{thread_id}/messages?company_id={company_id}",
        json={"content": "hello", "role": "user"},
        headers=headers,
    )
    assert ok.status_code == 200, ok.text


def test_invite_rejoin_idempotent_after_revoke_and_exhausted(client):
    owner = _auth(client)
    company_id, _ = _company_employee(client, owner)
    invite = client.post(
        f"/companies/{company_id}/invites",
        json={"role": "member", "max_uses": 1},
        headers=owner,
    )
    assert invite.status_code == 201, invite.text
    code = invite.json()["code"]
    joiner = _auth(client)
    first = client.post(
        "/companies/invites/join", json={"code": code}, headers=joiner
    )
    assert first.status_code == 200, first.text
    # Exhausted (max_uses=1) re-join by same user: idempotent.
    again = client.post(
        "/companies/invites/join", json={"code": code}, headers=joiner
    )
    assert again.status_code == 200, again.text
    assert again.json()["id"] == first.json()["id"]
    # A different user still gets 410.
    other = _auth(client)
    denied = client.post(
        "/companies/invites/join", json={"code": code}, headers=other
    )
    assert denied.status_code == 410, denied.text


# --- Cycle C -------------------------------------------------------------


def test_entry_code_and_bearer_secrets_detected():
    for text in (
        "passcode: 1234",
        "door code: 1234",
        "alarm code is 9876",
        "safe combination: 12-34-56",
        "**password:** hunter2",
        "Authorization: Bearer abc123xyz",
        "الرقم السري: 1234",
        "account number: 123456789",
        "routing number: 021000021",
        "sort code: 12-34-56",
    ):
        assert contains_secret(text), text
    for text in (
        "passcode is required for entry",
        "the door code is on the notice board",
        "account number is required",
        "combination of factors",
    ):
        assert not contains_secret(text), text


def test_grant_wildcard_path_refused(client):
    headers = _auth(client)
    company_id, employee_id = _company_employee(client, headers)
    resp = client.post(
        f"/tools/grants?company_id={company_id}",
        json={
            "employee_id": employee_id,
            "tool_name": "filesystem.read",
            "constraints": {"access": "restricted", "paths": ["/tmp/*"]},
        },
        headers=headers,
    )
    assert resp.status_code == 422, resp.text
    ok = client.post(
        f"/tools/grants?company_id={company_id}",
        json={
            "employee_id": employee_id,
            "tool_name": "filesystem.read",
            "constraints": {"access": "restricted", "paths": ["/tmp"]},
        },
        headers=headers,
    )
    assert ok.status_code == 201, ok.text


def test_simulation_duplicate_option_names_refused(client):
    headers = _auth(client)
    company_id, _ = _company_employee(client, headers)
    resp = client.post(
        f"/companies/{company_id}/simulations",
        json={
            "title": "S",
            "options": [
                {"name": "a", "estimated_cost_usd": 1},
                {"name": "A", "estimated_cost_usd": 2},
            ],
        },
        headers=headers,
    )
    assert resp.status_code == 422, resp.text


def test_budget_cap_blocks_chat_and_meeting(client, monkeypatch):
    headers = _auth(client)
    company_id, employee_id = _company_employee(client, headers)
    provider = client.post(
        "/providers",
        json={"name": "P", "base_url": "https://api.example.com/v1",
              "secret": "sk-test123456"},
        headers=headers,
    ).json()
    client.patch(
        f"/employees/{employee_id}?company_id={company_id}",
        json={"provider_connection_id": provider["id"],
              "provider_model_id": "mock-1"},
        headers=headers,
    )
    cap = client.patch(
        f"/budgets?company_id={company_id}",
        json={"monthly_budget_usd": 0},
        headers=headers,
    )
    assert cap.status_code == 200, cap.text
    thread_id = client.get(
        f"/chat/threads/{employee_id}?company_id={company_id}", headers=headers
    ).json()["id"]
    chat = client.post(
        f"/chat/threads/{thread_id}/messages?company_id={company_id}",
        json={"content": "hi"},
        headers=headers,
    )
    assert chat.status_code == 409, chat.text
    meeting = client.post(
        f"/companies/{company_id}/meetings",
        json={"title": "M", "participant_ids": [employee_id]},
        headers=headers,
    ).json()
    run = client.post(
        f"/companies/{company_id}/meetings/{meeting['id']}/run",
        json={},
        headers=headers,
    )
    assert run.status_code == 409, run.text


@pytest.mark.asyncio
async def test_provider_200_error_payload_surfaces_message():
    from app.adapters.openai import OpenAIAdapter, OpenAIConfig, ProviderError

    adapter = OpenAIAdapter(OpenAIConfig(base_url="https://api.example.com/v1"))

    class _Resp:
        content = b"{}"

        def raise_for_status(self):
            return None

        def json(self):
            return {"error": {"message": "quota exceeded xyz", "code": 429}}

    class _Client:
        async def post(self, *a, **k):
            return _Resp()

        async def aclose(self):
            return None

    async def fake_client(secret_value=None):
        return _Client()

    adapter.get_client = fake_client
    with pytest.raises(ProviderError, match="quota exceeded"):
        await adapter.chat_completion("sys", "hi", secret_value="sk-x", model="m")


# --- Cycle D (cycle 4) ---------------------------------------------------


def test_board_hr_card_refused_not_silently_lost(client):
    headers = _auth(client)
    company_id, _ = _company_employee(client, headers)
    r = client.post(
        f"/boards/{company_id}/cards",
        json={"board": "hr", "column": "company", "title": "lost"},
        headers=headers,
    )
    assert r.status_code == 422, r.text
    ok = client.post(
        f"/boards/{company_id}/cards",
        json={"board": "tasks", "column": "planned", "title": "visible"},
        headers=headers,
    )
    assert ok.status_code == 201, ok.text


def test_license_and_recovery_key_secrets_detected():
    for text in (
        "license key: AB12-CD34",
        "activation key: XYZ123",
        "recovery key: ABCD-1234",
        "product key: ABCDE-12345",
        "serial number: 12345678",
        "redemption code: ABCD1234",
        "gift card code: ABCD-1234",
        "مفتاح الترخيص: AB12CD34",
        "كود الاسترداد: 123456",
    ):
        assert contains_secret(text), text
    for text in (
        "license key is required",
        "recovery key is in the vault",
        "coupon code: SAVE20",
    ):
        assert not contains_secret(text), text


def test_logout_with_rotated_refresh_kills_session(client):
    email = f"mega-{uuid.uuid4().hex[:8]}@example.com"
    client.post("/auth/register", json={"email": email, "password": "password123"})
    login = client.post(
        "/auth/login", data={"username": email, "password": "password123"}
    ).json()
    rotated = client.post(
        "/auth/refresh", json={"refresh_token": login["refresh_token"]}
    )
    assert rotated.status_code == 200, rotated.text
    new = rotated.json()
    # Logout presenting the rotated-out token must kill the session.
    out = client.post(
        "/auth/logout", json={"refresh_token": login["refresh_token"]}
    )
    assert out.status_code == 200, out.text
    me = client.get(
        "/auth/me", headers={"Authorization": f"Bearer {new['access_token']}"}
    )
    assert me.status_code == 401, me.text
    again = client.post(
        "/auth/refresh", json={"refresh_token": new["refresh_token"]}
    )
    assert again.status_code == 401, again.text


def test_archived_get_thread_and_office_do_not_write(client):
    headers = _auth(client)
    company_id, employee_id = _company_employee(client, headers)
    archived = client.post(f"/companies/{company_id}/archive", headers=headers)
    assert archived.status_code == 200, archived.text
    thread = client.get(
        f"/chat/threads/{employee_id}?company_id={company_id}", headers=headers
    )
    assert thread.status_code == 409, thread.text
    threads = client.get(f"/chat/threads?company_id={company_id}", headers=headers)
    assert threads.status_code == 200 and threads.json() == [], threads.text
    office = client.get(f"/office/{company_id}", headers=headers)
    assert office.status_code == 200, office.text
    # Unarchive: the office layout is created only now (fresh row),
    # proving the archived GET persisted nothing.
    client.patch(
        f"/companies/{company_id}", json={"status": "active"}, headers=headers
    )
    office2 = client.get(f"/office/{company_id}", headers=headers)
    assert office2.status_code == 200, office2.text
    assert office2.json()["id"] != office.json()["id"]


def test_skill_duplicate_name_unique_constraint(client):
    headers = _auth(client)
    company_id, _ = _company_employee(client, headers)
    body = {
        "company_id": company_id,
        "name": "dup-skill",
        "display_name": "S",
        "description": "d",
        "instructions": "do x",
    }
    first = client.post("/skills", json=body, headers=headers)
    assert first.status_code == 201, first.text
    second = client.post("/skills", json=body, headers=headers)
    assert second.status_code == 422, second.text
    # The DB-level guard that stops the concurrent-create race.
    from sqlalchemy import inspect as sa_inspect

    from app import db as app_db
    from app.models.skill import Skill

    constraints = {
        tuple(c.columns.keys())
        for c in Skill.__table__.constraints
        if c.__class__.__name__ == "UniqueConstraint"
    }
    assert ("company_id", "name") in constraints
    assert app_db.sync_skill_unique_index is not None
    assert sa_inspect is not None


# --- Cycle E (cycle 5) ---------------------------------------------------


def test_visual_memory_caption_secret_refused(client, monkeypatch, tmp_path):
    import base64

    monkeypatch.setenv("NEXUS_DATA_DIR", str(tmp_path))
    headers = _auth(client)
    company_id, _ = _company_employee(client, headers)
    png = base64.b64decode(
        "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8Xw8AAwMCAO+ip1sAAAAASUVORK5CYII="
    )
    data_url = "data:image/png;base64," + base64.b64encode(png).decode()
    bad = client.post(
        f"/companies/{company_id}/visual-memories",
        json={"caption": "password: Hunter2", "image_data_url": data_url},
        headers=headers,
    )
    assert bad.status_code == 422, bad.text
    good = client.post(
        f"/companies/{company_id}/visual-memories",
        json={"caption": "desk screenshot", "image_data_url": data_url},
        headers=headers,
    )
    assert good.status_code == 201, good.text


def test_simulation_blank_and_single_option_refused(client):
    headers = _auth(client)
    company_id, _ = _company_employee(client, headers)
    for options in (
        ["only one"],
        ["", "b"],
        ["   ", "b"],
        [{"name": " "}, {"name": "b"}],
        [{}, {"name": "b"}],
    ):
        resp = client.post(
            f"/companies/{company_id}/simulations",
            json={"title": "S", "options": options},
            headers=headers,
        )
        assert resp.status_code == 422, (options, resp.text)
    good = client.post(
        f"/companies/{company_id}/simulations",
        json={"title": "S", "options": ["a", "b"]},
        headers=headers,
    )
    assert good.status_code == 201, good.text


def test_office_desk_unknown_room_refused(client):
    import json as _json

    headers = _auth(client)
    company_id, _ = _company_employee(client, headers)
    got = client.get(f"/office/{company_id}", headers=headers)
    assert got.status_code == 200, got.text
    layout = _json.loads(got.json()["layout"])
    version = got.json()["version"]
    layout["desks"][0]["room_id"] = "room_does_not_exist"
    bad = client.put(
        f"/office/{company_id}",
        json={"layout": _json.dumps(layout), "version": version},
        headers=headers,
    )
    assert bad.status_code == 422, bad.text
    layout["desks"][0]["room_id"] = None
    good = client.put(
        f"/office/{company_id}",
        json={"layout": _json.dumps(layout), "version": version},
        headers=headers,
    )
    assert good.status_code == 200, good.text


def test_identity_and_leetspeak_secrets_detected():
    for text in (
        "ssn: 123-45-6789",
        "passport: A1234567",
        "passport number: X12345678",
        "الرقم القومي: 29001011234567",
        "tax id: 123-45-6789",
        "bank account: 123456789",
        "signing key: abc123xyz",
        "dckr_pat_abc123xyzABC123",
        "p@ssw0rd: Hunter2",
        "p455w0rd: Hunter2",
        "passw0rd: Hunter2",
    ):
        assert contains_secret(text), text
    for text in (
        "passport is required for travel",
        "bank account is required",
        "signing key is in the vault",
        "tax id is required",
    ):
        assert not contains_secret(text), text


def test_schedule_template_non_string_refused(client):
    headers = _auth(client)
    company_id, employee_id = _company_employee(client, headers)
    for template in (
        {"title": 123, "prompt": "x"},
        {"title": "x", "prompt": True},
        {"title": ["x"], "prompt": "y"},
        {"prompt": {"a": 1}},
    ):
        resp = client.post(
            f"/companies/{company_id}/schedules",
            json={
                "name": "S",
                "cron_or_time": "0 9 * * *",
                "employee_id": employee_id,
                "task_template": template,
            },
            headers=headers,
        )
        assert resp.status_code == 422, (template, resp.text)
    good = client.post(
        f"/companies/{company_id}/schedules",
        json={
            "name": "S",
            "cron_or_time": "0 9 * * *",
            "employee_id": employee_id,
            "task_template": {"title": "T", "prompt": "P"},
        },
        headers=headers,
    )
    assert good.status_code == 201, good.text


# --- Cycle F (cycle 6) ---------------------------------------------------


def test_meeting_intervene_blank_refused(client):
    headers = _auth(client)
    company_id, employee_id = _company_employee(client, headers)
    meeting = client.post(
        f"/companies/{company_id}/meetings",
        json={"title": "M", "participant_ids": [employee_id]},
        headers=headers,
    ).json()
    bad = client.post(
        f"/companies/{company_id}/meetings/{meeting['id']}/intervene",
        json={"message": "   "},
        headers=headers,
    )
    assert bad.status_code == 422, bad.text
    good = client.post(
        f"/companies/{company_id}/meetings/{meeting['id']}/intervene",
        json={"message": "focus on pricing"},
        headers=headers,
    )
    assert good.status_code == 200, good.text


def test_visual_memory_file_name_secret_refused(client, monkeypatch, tmp_path):
    import base64

    monkeypatch.setenv("NEXUS_DATA_DIR", str(tmp_path))
    headers = _auth(client)
    company_id, _ = _company_employee(client, headers)
    png = base64.b64decode(
        "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8Xw8AAwMCAO+ip1sAAAAASUVORK5CYII="
    )
    data_url = "data:image/png;base64," + base64.b64encode(png).decode()
    bad = client.post(
        f"/companies/{company_id}/visual-memories",
        json={
            "caption": "x",
            "file_name": "password: Hunter2.png",
            "image_data_url": data_url,
        },
        headers=headers,
    )
    assert bad.status_code == 422, bad.text


def test_schedule_blank_template_refused(client):
    headers = _auth(client)
    company_id, employee_id = _company_employee(client, headers)
    for template in ({"title": "  ", "prompt": "x"}, {"prompt": "   "}, "   "):
        resp = client.post(
            f"/companies/{company_id}/schedules",
            json={
                "name": "S",
                "cron_or_time": "0 9 * * *",
                "employee_id": employee_id,
                "task_template": template,
            },
            headers=headers,
        )
        assert resp.status_code == 422, (template, resp.text)


def test_office_assign_inactive_employee_conflicts(client):
    headers = _auth(client)
    company_id, employee_id = _company_employee(client, headers)
    client.patch(
        f"/employees/{employee_id}?company_id={company_id}",
        json={"status": "inactive"},
        headers=headers,
    )
    bad = client.post(
        f"/office/{company_id}/assign",
        json={"employee_id": employee_id, "desk_id": "desk_1"},
        headers=headers,
    )
    assert bad.status_code == 409, bad.text
    unassign = client.post(
        f"/office/{company_id}/assign",
        json={"employee_id": employee_id, "desk_id": None},
        headers=headers,
    )
    assert unassign.status_code == 200, unassign.text


def test_project_data_file_viewer_cannot_write(client):
    headers = _auth(client)
    company_id, _ = _company_employee(client, headers)
    project_id = client.post(
        "/projects",
        json={"name": "P", "company_id": company_id},
        headers=headers,
    ).json()["id"]
    invite = client.post(
        f"/companies/{company_id}/invites",
        json={"role": "viewer", "max_uses": 5},
        headers=headers,
    ).json()
    viewer_headers = _auth(client)
    joined = client.post(
        "/companies/invites/join",
        json={"code": invite["code"]},
        headers=viewer_headers,
    )
    assert joined.status_code == 200, joined.text
    assert client.get(f"/projects/{project_id}", headers=viewer_headers).status_code == 200
    bad = client.post(f"/projects/{project_id}/data-file", json={}, headers=viewer_headers)
    assert bad.status_code == 403, bad.text
    good = client.post(f"/projects/{project_id}/data-file", json={}, headers=headers)
    assert good.status_code == 200, good.text


def test_corrupt_import_reports_file_error_not_archive_freeze(client, tmp_path):
    # Admin (first account) + archived company: a corrupt upload used
    # to return 409 "archived and frozen" because the guard ran
    # before backup validation. The file error must win; a VALID
    # backup stays refused 409 (whole-instance restore would rewrite
    # the frozen company); non-admins still get 403, no freeze hint.
    import io
    import json
    import sqlite3
    import zipfile

    headers = _auth(client)
    company_id, _ = _company_employee(client, headers)
    assert (
        client.post(f"/companies/{company_id}/archive", headers=headers).status_code
        == 200
    )

    corrupt = client.post(
        "/updates/import",
        files={"file": ("x.zip", b"junk-not-zip", "application/zip")},
        headers=headers,
    )
    assert corrupt.status_code == 422, corrupt.text
    assert "Not a valid zip" in corrupt.text
    assert "archived" not in corrupt.text.lower()

    db_path = tmp_path / "nexus.db"
    con = sqlite3.connect(db_path)
    con.execute("CREATE TABLE users (id TEXT PRIMARY KEY)")
    con.commit()
    con.close()
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr(
            "manifest.json",
            json.dumps(
                {
                    "app": "nexus-ai",
                    "format": 1,
                    "files": ["manifest.json", "database/nexus.db"],
                }
            ),
        )
        z.write(db_path, "database/nexus.db")
    valid = client.post(
        "/updates/import",
        files={"file": ("x.zip", buf.getvalue(), "application/zip")},
        headers=headers,
    )
    assert valid.status_code == 409, valid.text
    assert "archived and frozen" in valid.text

    missing = client.post(
        "/updates/restore-local",
        json={"name": "nexus-backup-nope.zip"},
        headers=headers,
    )
    assert missing.status_code == 422, missing.text
    assert "not found" in missing.text.lower()
    assert "archived" not in missing.text.lower()

    outsider = _auth(client)
    denied = client.post(
        "/updates/import",
        files={"file": ("x.zip", b"junk", "application/zip")},
        headers=outsider,
    )
    assert denied.status_code == 403, denied.text
    assert "archived" not in denied.text.lower()
