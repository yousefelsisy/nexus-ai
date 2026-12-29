"""Regressions from the 2026-12-29 18:54 real-use backend sweep.

Lone-surrogate escapes (``\\ud800``) in JSON bodies: pydantic rejects
them in plain ``str`` fields, but they slipped through dict/Any
fields and ``mode="before"`` validators, then 500'd on insert
(chat content, schedule task_template) or were stored as JSON text
and poisoned every later read of the row (employee
action_permissions/memory_scopes broke GET /employees entirely,
simulation options 500'd). A middleware now rejects lone surrogates
anywhere in a JSON body with 422, and employee JSON fields strip
surrogates on read so pre-fix rows serialize again.
"""

import time

SUR = b"\\ud800"
JSON = {"Content-Type": "application/json"}


def _setup(client):
    email = f"sweep1854_{time.time_ns()}@example.com"
    client.post("/auth/register", json={"email": email, "password": "password123"})
    login = client.post("/auth/login", data={"username": email, "password": "password123"})
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
    cid = client.post("/companies", json={"name": "Sweep1854 Co"}, headers=headers).json()["id"]
    eid = client.post(
        f"/employees?company_id={cid}", json={"name": "Emp", "role": "Dev"}, headers=headers
    ).json()["id"]
    return headers, cid, eid


def test_chat_content_lone_surrogate_422(client):
    headers, cid, eid = _setup(client)
    thid = client.get(f"/chat/threads/{eid}?company_id={cid}", headers=headers).json()["id"]
    r = client.post(
        f"/chat/threads/{thid}/messages?company_id={cid}",
        content=b'{"content":"a' + SUR + b'b"}',
        headers={**headers, **JSON},
    )
    assert r.status_code == 422, r.text


def test_schedule_task_template_lone_surrogate_422(client):
    headers, cid, eid = _setup(client)
    r = client.post(
        f"/companies/{cid}/schedules",
        content=(
            b'{"name":"s","cron_or_time":"0 9 * * *","task_template":{"title":"a'
            + SUR
            + b'b","prompt":"p"},"employee_id":"'
            + eid.encode()
            + b'"}'
        ),
        headers={**headers, **JSON},
    )
    assert r.status_code == 422, r.text


def test_simulation_options_lone_surrogate_422(client):
    headers, cid, _eid = _setup(client)
    r = client.post(
        f"/companies/{cid}/simulations",
        content=b'{"title":"s","scenario":"x","options":["a' + SUR + b'b"]}',
        headers={**headers, **JSON},
    )
    assert r.status_code == 422, r.text


def test_employee_dict_fields_lone_surrogate_422_and_list_stays_healthy(client):
    headers, cid, _eid = _setup(client)
    r = client.post(
        f"/employees?company_id={cid}",
        content=b'{"name":"AP","role":"Dev","action_permissions":{"a' + SUR + b'b":true}}',
        headers={**headers, **JSON},
    )
    assert r.status_code == 422, r.text
    r = client.post(
        f"/employees?company_id={cid}",
        content=b'{"name":"MS","role":"Dev","memory_scopes":["a' + SUR + b'b"]}',
        headers={**headers, **JSON},
    )
    assert r.status_code == 422, r.text
    # The poisoned-row failure mode: listing employees must stay 200.
    assert client.get("/employees", headers=headers).status_code == 200
    assert client.get(f"/employees?company_id={cid}", headers=headers).status_code == 200


def test_legit_unicode_and_escaped_literal_still_accepted(client):
    headers, cid, eid = _setup(client)
    thid = client.get(f"/chat/threads/{eid}?company_id={cid}", headers=headers).json()["id"]
    # Arabic + emoji (proper surrogate PAIRS in UTF-16 terms) are fine.
    r = client.post(
        f"/chat/threads/{thid}/messages?company_id={cid}",
        json={"content": "مرحبا 👨‍👩‍👧‍👦"},
        headers=headers,
    )
    assert r.status_code in (200, 201), r.text
    # A literal backslash-u sequence as text (double-escaped in JSON)
    # is ordinary text, not a surrogate.
    r = client.post(
        f"/chat/threads/{thid}/messages?company_id={cid}",
        content=b'{"content":"literal \\\\ud800 text"}',
        headers={**headers, **JSON},
    )
    assert r.status_code in (200, 201), r.text


def test_malformed_json_still_422_not_500(client):
    headers, _cid, _eid = _setup(client)
    r = client.post("/companies", content=b"{bad", headers={**headers, **JSON})
    assert r.status_code == 422, r.text


def test_employee_json_field_read_strips_surrogates():
    from app.employees.router import _parse_json_field

    assert _parse_json_field('{"a\\ud800b": true}') == {"a\ufffdb": True}
    assert _parse_json_field('["x\\udfffy"]') == ["x\ufffdy"]
    assert _parse_json_field('{"ok": [1, "مرحبا"]}') == {"ok": [1, "مرحبا"]}
