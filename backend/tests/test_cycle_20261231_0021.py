"""Cycle hunt 2026-12-31 00:21 backend regressions (cycle 4).

1. Company memory secret scan: symbol/dotted values after a label
   ("password: Abc!def#12345", "api_key: abc.def.ghi.jkl"), PIN/OTP/
   verification/recovery codes, French/Spanish/German and
   transliterated-Arabic labels, Arabic labels with diacritics or
   tatweel, and «باسورد الحساب: …» were all stored.
2. Loopback-alias wildcard DNS (lvh.me, localtest.me) and the
   single-label decimal form 2130706433.nip.io were classified
   public, so a non-admin could point a provider/MCP server at
   loopback (fake-IP proxy DNS masks the resolved-host check).
3. Agent-action payloads with flat/typo keys were silently ignored
   while defaults took their place ({"name": "DeptX"} created a
   department literally named "New Department").
4. The same user joining via invite concurrently got 409 conflicts
   instead of the documented idempotent membership.
5. HTTP MCP accepted a JSON-RPC response with the wrong id and
   silently turned a batch-array reply into "no tools" (stdio
   already matched ids).
"""

import uuid

import pytest

from app.memory.service import contains_secret
from app.netenv import is_local_host, outbound_url_error
from app.tools.mcp_client import HttpMcpSession, McpConnectionError


def _auth(client, email=None):
    email = email or f"cycle4-{uuid.uuid4().hex[:8]}@example.com"
    client.post("/auth/register", json={"email": email, "password": "password123"})
    login = client.post(
        "/auth/login", data={"username": email, "password": "password123"}
    )
    return {"Authorization": f"Bearer {login.json()['access_token']}"}


def _company_employee(client, headers):
    company_id = client.post(
        "/companies", json={"name": "Cycle4 Co"}, headers=headers
    ).json()["id"]
    employee_id = client.post(
        f"/employees?company_id={company_id}",
        json={"name": "Alice", "role": "dev"},
        headers=headers,
    ).json()["id"]
    return company_id, employee_id


# --- 1. Secret scan ---------------------------------------------------


def test_symbol_and_dotted_secret_values_detected():
    for text in (
        "password: Abc!def#12345",
        "password is Abc!def#12345",
        "api_key: abc.def.ghi.jkl.mno",
        "token: abc.def.ghi",
    ):
        assert contains_secret(text), text


def test_pin_otp_and_recovery_codes_detected():
    for text in (
        "pin: 482916",
        "my pin is 482916",
        "otp: 731905",
        "verification code: 731905",
        "recovery code: ABCD-EFGH-IJKL",
        "backup codes: 1234-5678-9012",
        "secret answer: Hunter2Hunter2",
        "كود التحقق: 731905",
        "الرمز السري: 482916",
    ):
        assert contains_secret(text), text


def test_other_language_and_transliterated_labels_detected():
    for text in (
        "mot de passe: Hunter2Hunter2",
        "contrasena: Hunter2Hunter2",
        "Passwort: Hunter2Hunter2",
        "kalemat el ser hiya Hunter2Hunter2",
        "el password beta3 el hesab Hunter2Hunter2",
        "كلمة السرّ هي Hunter2Hunter2",
        "كلمةـ السر هي Hunter2Hunter2",
        "باسورد الحساب: Hunter2Hunter2",
    ):
        assert contains_secret(text), text


def test_benign_secret_prose_still_passes():
    for text in (
        "the pin is required for entry",
        "كود التحقق مطلوب للدخول",
        "mot de passe requis pour entrer",
        "password: required",
        "api key is required for access",
        "the password is in the vault",
        "secret answer: required",
    ):
        assert not contains_secret(text), text


def test_symbol_secret_memory_rejected(client):
    headers = _auth(client)
    company_id, _ = _company_employee(client, headers)
    rejected = client.post(
        "/memory",
        json={
            "company_id": company_id,
            "title": "wifi",
            "content": "password: Abc!def#12345",
            "scope": "company",
        },
        headers=headers,
    )
    assert rejected.status_code == 400, rejected.text


# --- 2. Loopback-alias hosts ------------------------------------------


def test_loopback_alias_hosts_are_local():
    for host in (
        "lvh.me",
        "foo.lvh.me",
        "localtest.me",
        "app.localtest.me",
        "2130706433.nip.io",
        "0x7f000001.sslip.io",
        "127.0.0.1.nip.io",
        "192-168-1-1.sslip.io",
    ):
        assert is_local_host(host), host
    for host in ("example.com", "api.openai.com", "8.8.8.8.nip.io"):
        assert not is_local_host(host), host


def test_non_admin_provider_loopback_alias_refused(client):
    _auth(client)  # first account is the instance admin
    headers = _auth(client)
    for url in (
        "https://lvh.me/v1",
        "https://foo.localtest.me/v1",
        "https://2130706433.nip.io/v1",
    ):
        resp = client.post(
            "/providers",
            json={"name": "P", "base_url": url, "secret": "sk-test123456"},
            headers=headers,
        )
        assert resp.status_code == 422, (url, resp.text)
    assert outbound_url_error(
        "https://lvh.me/mcp", allow_local=False, label="MCP server"
    )


# --- 3. Agent-action payload keys -------------------------------------


def test_action_payload_unknown_keys_refused(client):
    headers = _auth(client)
    company_id, employee_id = _company_employee(client, headers)
    flat = client.post(
        f"/actions?company_id={company_id}",
        json={
            "employee_id": employee_id,
            "action": "create_department",
            "payload": {"name": "DeptX", "colour": "#ffffff"},
        },
        headers=headers,
    )
    assert flat.status_code == 422, flat.text
    nested_typo = client.post(
        f"/actions?company_id={company_id}",
        json={
            "employee_id": employee_id,
            "action": "create_department",
            "payload": {"dept_data": {"name": "DeptX", "colour": "#ffffff"}},
        },
        headers=headers,
    )
    assert nested_typo.status_code == 422, nested_typo.text
    task_typo = client.post(
        f"/actions?company_id={company_id}",
        json={
            "employee_id": employee_id,
            "action": "create_task",
            "payload": {"task_data": {"titel": "T", "prompt": "p"}},
        },
        headers=headers,
    )
    assert task_typo.status_code == 422, task_typo.text
    # No department was created by the refused payloads.
    depts = client.get(
        f"/org/departments?company_id={company_id}", headers=headers
    ).json()
    assert depts == [], depts


def test_action_payload_valid_shape_still_works(client):
    headers = _auth(client)
    company_id, employee_id = _company_employee(client, headers)
    resp = client.post(
        f"/actions?company_id={company_id}",
        json={
            "employee_id": employee_id,
            "action": "create_department",
            "payload": {"dept_data": {"name": "Real Dept"}},
        },
        headers=headers,
    )
    assert resp.status_code == 200, resp.text


# --- 4. Invite join idempotence ---------------------------------------


def test_invite_join_twice_is_idempotent(client):
    owner = _auth(client)
    company_id, _ = _company_employee(client, owner)
    invite = client.post(
        f"/companies/{company_id}/invites",
        json={"role": "member", "max_uses": 5, "expiry_hours": 24},
        headers=owner,
    ).json()
    joiner = _auth(client)
    first = client.post(
        "/companies/invites/join", json={"code": invite["code"]}, headers=joiner
    )
    second = client.post(
        "/companies/invites/join", json={"code": invite["code"]}, headers=joiner
    )
    assert first.status_code == 200, first.text
    assert second.status_code == 200, second.text
    assert first.json()["id"] == second.json()["id"]


# --- 5. MCP HTTP response id / batch ----------------------------------


def test_mcp_http_wrong_id_refused():
    with pytest.raises(McpConnectionError):
        HttpMcpSession._parse_body(
            '{"jsonrpc":"2.0","id":99999,"result":{"tools":[]}}',
            expected_id=2,
        )


def test_mcp_http_batch_picks_matching_id():
    parsed = HttpMcpSession._parse_body(
        '[{"jsonrpc":"2.0","id":1,"result":{}},'
        '{"jsonrpc":"2.0","id":2,"result":{"tools":[{"name":"echo"}]}}]',
        expected_id=2,
    )
    assert parsed["result"]["tools"][0]["name"] == "echo"
    with pytest.raises(McpConnectionError):
        HttpMcpSession._parse_body(
            '[{"jsonrpc":"2.0","id":1,"result":{}}]', expected_id=2
        )


def test_mcp_http_sse_skips_notifications_picks_id():
    body = (
        'data: {"jsonrpc":"2.0","method":"notifications/progress"}\n\n'
        'data: {"jsonrpc":"2.0","id":2,"result":{"tools":[]}}\n\n'
    )
    parsed = HttpMcpSession._parse_body(body, expected_id=2)
    assert parsed["id"] == 2
    with pytest.raises(McpConnectionError):
        HttpMcpSession._parse_body(
            'data: {"jsonrpc":"2.0","id":7,"result":{}}\n\n', expected_id=2
        )
