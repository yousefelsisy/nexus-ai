"""Regressions from the 2026-12-30 16:54 real-use backend sweep.

- A *permitted* agent action whose payload failed validation (e.g.
  create_department with a non-hex color, the case the 15:54 sweep
  added validation for) returned 500 instead of 422: the failure path
  rolled back, expiring the actor row, then touched ``actor.id`` to
  write the audit log, triggering an async lazy-load
  (MissingGreenlet). The proposal-approval path was unaffected, which
  is why earlier sweeps (whose boss lacked the can_* permission keys,
  so actions always became proposals) never saw it.
- MCP tool discovery cleaned tool names/descriptions but kept the
  input schema verbatim, so terminal escapes / bidi overrides in
  schema property names and descriptions were stored and injected
  into employee prompts. Schemas are now cleaned recursively.
"""

import json
import time

from app.tools.mcp_client import sanitize_discovered_tools


def _setup(client):
    email = f"sweep1654_{time.time_ns()}@example.com"
    client.post("/auth/register", json={"email": email, "password": "password123"})
    login = client.post(
        "/auth/login", data={"username": email, "password": "password123"}
    )
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
    cid = client.post(
        "/companies", json={"name": "Sweep1654 Co"}, headers=headers
    ).json()["id"]
    boss = client.post(
        f"/employees?company_id={cid}",
        json={
            "name": "Boss",
            "role": "CEO",
            "rank": "ceo",
            "action_permissions": {
                "can_create_department": True,
                "can_manage_tasks": True,
                "can_fire": True,
            },
        },
        headers=headers,
    ).json()["id"]
    return headers, cid, boss


def _act(client, headers, cid, boss, action, payload):
    return client.post(
        f"/actions?company_id={cid}",
        json={"employee_id": boss, "action": action, "payload": payload},
        headers=headers,
    )


def test_permitted_department_bad_color_is_422_not_500(client):
    headers, cid, boss = _setup(client)
    r = _act(
        client, headers, cid, boss, "create_department",
        {"dept_data": {"name": "X", "color": "#GGGGGG"}},
    )
    assert r.status_code == 422, r.text
    # Nothing poisoned, and a valid department still executes.
    r = _act(
        client, headers, cid, boss, "create_department",
        {"dept_data": {"name": "Good", "color": "#112233"}},
    )
    assert r.status_code == 200, r.text
    depts = client.get(f"/org/departments?company_id={cid}", headers=headers)
    assert depts.status_code == 200
    assert [d["name"] for d in depts.json()] == ["Good"]


def test_permitted_action_validation_failures_are_422(client):
    headers, cid, boss = _setup(client)
    cases = [
        ("create_department", {"dept_data": {"name": "X", "description": "x" * 5001}}),
        ("create_department", {"dept_data": {"name": "\u200b\u200d"}}),
        ("create_task", {"task_data": {"title": "  ", "prompt": "p"}}),
        ("create_task", {"task_data": {"title": "T", "prompt": ""}}),
        ("fire_employee", {"employee_id": "00000000-0000-0000-0000-000000000000"}),
        ("fire_employee", {}),
    ]
    for action, payload in cases:
        r = _act(client, headers, cid, boss, action, payload)
        assert r.status_code in (400, 404, 422), (action, r.status_code, r.text)


def test_mcp_schema_control_chars_stripped_recursively():
    tools = sanitize_discovered_tools(
        [
            {
                "name": "t",
                "description": "d",
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "k\x1b[31m": {"description": "v\u202e" * 10},
                        "nested": {"items": [{"title": "a\x00b"}]},
                    },
                },
            }
        ]
    )
    blob = json.dumps(tools)
    assert "\x1b" not in blob
    assert "\u202e" not in blob
    assert "\\u0000" not in blob
    props = tools[0]["inputSchema"]["properties"]
    assert "k[31m" in props


def test_mcp_schema_deep_nesting_bounded():
    schema = {"type": "object"}
    node = schema
    for _ in range(200):
        node["properties"] = {"a": {"type": "object"}}
        node = node["properties"]["a"]
    tools = sanitize_discovered_tools([{"name": "t", "inputSchema": schema}])
    assert tools and tools[0]["name"] == "t"
    json.dumps(tools)  # still serializable
