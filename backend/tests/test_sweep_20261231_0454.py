"""Sweep 2026-12-31 04:54 backend regressions (cycle of five).

1. Multiline text fields (task prompt, company/employee/meeting/
   simulation/memory/skill/board/project/department/hiring/
   schedule-template/plan/visual-caption text) accepted and stored
   NUL/ESC/bidi-override characters, while chat already refused
   them (03:54 cycle).
2. Toggle fields silently coerced enabled/pinned/archived/
   requires_approval/include_system_prompt/https "yes"/"no"/1/0.
3. Office layout coordinates accepted bool/str (x:true stored as
   1, x:"3" stored as 3). Unknown layout keys stay lenient on
   purpose: they are stripped before storing (model_dump), so a
   newer client's extra keys cannot break an older server and
   never persist.
4. Percent-encoded outbound hosts (%31%32%37.0.0.1, 127.0.0.1%09)
   were accepted/stored for MCP/provider URLs while plain loopback
   is refused for non-admins; a proxy/other stack may decode them.
5. Integer request fields silently coerced numeric strings
   (board position "3", task priority, invite expiry, LAN port,
   plan token counts, memory search limit).
"""

import copy
import json
import uuid

import pytest

BAD = ["a\x00b", "safe\u202etxt", "a\x1b[31mb"]
GOOD = "مرحبا بالعالم 👋\nline2\ttabbed"


def _auth(client):
    email = f"sweep0454-{uuid.uuid4().hex[:8]}@example.com"
    client.post("/auth/register", json={"email": email, "password": "password123"})
    login = client.post(
        "/auth/login", data={"username": email, "password": "password123"}
    )
    return {"Authorization": f"Bearer {login.json()['access_token']}"}


def _company_employee(client, headers):
    company_id = client.post(
        "/companies", json={"name": "Sweep Co"}, headers=headers
    ).json()["id"]
    employee_id = client.post(
        f"/employees?company_id={company_id}",
        json={"name": "Alice", "role": "dev"},
        headers=headers,
    ).json()["id"]
    return company_id, employee_id


# --- 1. Multiline control/bidi characters -------------------------------


def test_multiline_fields_refuse_control_and_bidi(client):
    headers = _auth(client)
    cid, eid = _company_employee(client, headers)
    for bad in BAD:
        cases = [
            ("post", f"/tasks?company_id={cid}",
             {"title": "T", "prompt": bad, "employee_id": eid}),
            ("post", "/companies", {"name": "Desc Co", "description": bad}),
            ("post", f"/employees?company_id={cid}",
             {"name": "Eve", "role": "dev", "system_prompt": bad}),
            ("post", f"/companies/{cid}/meetings",
             {"title": "M", "agenda": bad, "participant_ids": [eid]}),
            ("post", f"/companies/{cid}/simulations",
             {"title": "S", "scenario": bad, "options": ["a", "b"]}),
            ("post", f"/companies/{cid}/simulations",
             {"title": "S", "scenario": "ok",
              "options": [{"name": "a", "description": bad}, {"name": "b"}]}),
            ("post", "/memory",
             {"title": "Mem", "content": bad, "scope": "company",
              "company_id": cid}),
            ("post", "/skills",
             {"company_id": cid, "name": "bad-skill", "instructions": bad}),
            ("post", "/skills",
             {"company_id": cid, "name": "bad-skill2", "description": bad,
              "instructions": "ok"}),
            ("post", "/skills/import",
             {"company_id": cid, "kind": "markdown",
              "content": f"# Skill\n{bad}"}),
            ("post", f"/boards/{cid}/cards",
             {"board": "tasks", "column": "planned", "title": "C",
              "body": bad}),
            ("post", "/projects", {"name": "Proj", "description": bad}),
            ("post", f"/org/departments?company_id={cid}",
             {"name": "Dept", "description": bad}),
            ("post", f"/hiring/requests?company_id={cid}",
             {"title": "H", "role_needed": "dev", "justification": bad}),
            ("post", f"/companies/{cid}/schedules",
             {"name": "Daily", "cron_or_time": "0 9 * * *",
              "employee_id": eid,
              "task_template": {"title": "T", "prompt": bad}}),
            ("post", f"/companies/{cid}/schedules",
             {"name": "Daily2", "cron_or_time": "0 9 * * *",
              "employee_id": eid, "task_template": bad}),
            ("post", f"/companies/{cid}/plan-preview", {"goal": bad}),
            ("post", f"/companies/{cid}/visual-memories",
             {"caption": bad}),
        ]
        for method, path, payload in cases:
            r = client.request(method, path, json=payload, headers=headers)
            assert r.status_code == 422, (path, payload, r.text)


def test_multiline_patch_fields_refuse_and_good_text_passes(client):
    headers = _auth(client)
    cid, eid = _company_employee(client, headers)
    task = client.post(
        f"/tasks?company_id={cid}",
        json={"title": "T", "prompt": GOOD, "employee_id": eid},
        headers=headers,
    )
    assert task.status_code == 201, task.text
    bad_patch = client.patch(
        f"/tasks/{task.json()['id']}?company_id={cid}",
        json={"prompt": "a\x00b"}, headers=headers,
    )
    assert bad_patch.status_code == 422, bad_patch.text
    for method, path, payload, expected in [
        ("patch", f"/companies/{cid}", {"description": "a\x00b"}, 422),
        ("patch", f"/employees/{eid}?company_id={cid}",
         {"system_prompt": "a\x00b"}, 422),
        ("patch", f"/companies/{cid}", {"description": GOOD}, 200),
        ("post", "/companies", {"name": "Good Co", "description": GOOD}, 201),
        ("post", f"/employees?company_id={cid}",
         {"name": "Good", "role": "dev", "system_prompt": GOOD}, 201),
        ("post", "/memory",
         {"title": "Good", "content": GOOD, "scope": "company",
          "company_id": cid}, 201),
    ]:
        r = client.request(method, path, json=payload, headers=headers)
        assert r.status_code == expected, (path, r.text)


# --- 2. Toggle coercion ---------------------------------------------------


def test_toggles_refuse_non_bool(client):
    headers = _auth(client)
    cid, eid = _company_employee(client, headers)
    skill = client.post(
        "/skills",
        json={"company_id": cid, "name": "toggle", "instructions": "x"},
        headers=headers,
    ).json()
    client.post(
        f"/skills/employees/{eid}",
        json={"company_id": cid, "skill_id": skill["id"]}, headers=headers,
    )
    schedule = client.post(
        f"/companies/{cid}/schedules",
        json={"name": "Daily", "cron_or_time": "0 9 * * *",
              "employee_id": eid, "task_template": {"title": "T", "prompt": "p"}},
        headers=headers,
    ).json()
    mcp = client.post(
        f"/tools/mcp-servers?company_id={cid}",
        json={"name": "mcp1", "transport": "http",
              "url": "https://example.com/mcp"},
        headers=headers,
    ).json()
    memory = client.post(
        "/memory",
        json={"title": "M", "content": "x", "scope": "company",
              "company_id": cid},
        headers=headers,
    ).json()
    for val in ("yes", "no", 1, 0, "true"):
        cases = [
            ("patch", f"/skills/{skill['id']}?company_id={cid}",
             {"enabled": val}),
            ("patch", f"/skills/employees/{eid}/{skill['id']}?company_id={cid}",
             {"enabled": val}),
            ("patch", f"/companies/{cid}/schedules/{schedule['id']}",
             {"enabled": val}),
            ("post", f"/companies/{cid}/schedules",
             {"name": "D2", "cron_or_time": "0 9 * * *", "employee_id": eid,
              "enabled": val}),
            ("patch", f"/tools/mcp-servers/{mcp['id']}?company_id={cid}",
             {"enabled": val}),
            ("post", f"/tools/mcp-servers?company_id={cid}",
             {"name": "mcp2", "transport": "http",
              "url": "https://example.com/mcp", "enabled": val}),
            ("post", "/memory",
             {"title": "M2", "content": "x", "scope": "company",
              "company_id": cid, "pinned": val}),
            ("patch", f"/memory/{memory['id']}", {"pinned": val}),
            ("patch", f"/memory/{memory['id']}", {"archived": val}),
            ("post", f"/tasks?company_id={cid}",
             {"title": "T", "prompt": "p", "employee_id": eid,
              "requires_approval": val}),
            ("post", f"/companies/{cid}/plan-preview",
             {"goal": "g", "include_system_prompt": val}),
        ]
        for method, path, payload in cases:
            r = client.request(method, path, json=payload, headers=headers)
            assert r.status_code == 422, (path, payload, r.text)
    # Real booleans still work.
    ok = client.patch(
        f"/skills/{skill['id']}?company_id={cid}",
        json={"enabled": False}, headers=headers,
    )
    assert ok.status_code == 200 and ok.json()["enabled"] is False


# --- 3. Office coordinates ------------------------------------------------


def test_office_coords_refuse_bool_and_str(client):
    headers = _auth(client)
    cid, _eid = _company_employee(client, headers)
    office = client.get(f"/office/{cid}", headers=headers).json()
    layout = json.loads(office["layout"])
    version = office["version"]
    for mutate in (
        lambda lay: lay["rooms"][0].update(x=True),
        lambda lay: lay["rooms"][0].update(x="3"),
        lambda lay: lay["desks"][0].update(y=False),
        lambda lay: lay["office_size"].update(width="32"),
        lambda lay: lay.update(schema_version="3"),
        lambda lay: lay["rooms"][0].update(w="32"),
    ):
        bad = copy.deepcopy(layout)
        mutate(bad)
        r = client.put(
            f"/office/{cid}",
            json={"layout": json.dumps(bad), "version": version},
            headers=headers,
        )
        assert r.status_code == 422, r.text
    # Unknown keys: lenient by design, stripped before storing.
    extra = copy.deepcopy(layout)
    extra["future_key"] = {"a": 1}
    extra["rooms"][0]["future_key"] = 1
    r = client.put(
        f"/office/{cid}",
        json={"layout": json.dumps(extra), "version": version},
        headers=headers,
    )
    assert r.status_code == 200, r.text
    stored = json.loads(client.get(f"/office/{cid}", headers=headers).json()["layout"])
    assert "future_key" not in stored
    assert "future_key" not in stored["rooms"][0]
    # version as string/bool refused too.
    r = client.put(
        f"/office/{cid}",
        json={"layout": json.dumps(layout), "version": "1"},
        headers=headers,
    )
    assert r.status_code == 422, r.text


# --- 4. Percent-encoded outbound host -------------------------------------


@pytest.mark.parametrize(
    "url",
    [
        "https://%31%32%37.0.0.1/mcp",
        "https://127.0.0.1%09/mcp",
        "https://127.0.0.1%2e/mcp",
        "https://example%2ecom/mcp",
    ],
)
def test_percent_encoded_mcp_host_refused(client, url):
    headers = _auth(client)
    cid, _eid = _company_employee(client, headers)
    r = client.post(
        f"/tools/mcp-servers?company_id={cid}",
        json={"name": "pct", "transport": "http", "url": url},
        headers=headers,
    )
    assert r.status_code == 422, r.text


def test_outbound_url_error_percent_host_unit():
    from app.netenv import outbound_url_error

    assert outbound_url_error(
        "https://%31%32%37.0.0.1/v1", allow_local=True, label="provider"
    )
    assert outbound_url_error(
        "https://api.example.com/v1", allow_local=False, label="provider"
    ) is None


# --- 5. Integer coercion ----------------------------------------------------


def test_integer_fields_refuse_numeric_strings(client):
    headers = _auth(client)
    cid, eid = _company_employee(client, headers)
    cases = [
        ("post", f"/boards/{cid}/cards",
         {"board": "tasks", "column": "planned", "title": "C",
          "position": "3"}),
        ("post", f"/tasks?company_id={cid}",
         {"title": "T", "prompt": "p", "employee_id": eid, "priority": "1"}),
        ("post", f"/tasks?company_id={cid}",
         {"title": "T", "prompt": "p", "employee_id": eid,
          "max_retries": "2"}),
        ("post", f"/companies/{cid}/invites", {"expiry_hours": "72"}),
        ("post", f"/companies/{cid}/invites", {"max_uses": "1"}),
        ("post", f"/companies/{cid}/plan-preview",
         {"goal": "g", "context_chars_per_step": "10"}),
    ]
    for method, path, payload in cases:
        r = client.request(method, path, json=payload, headers=headers)
        assert r.status_code == 422, (path, payload, r.text)
    # Real integers still work.
    ok = client.post(
        f"/boards/{cid}/cards",
        json={"board": "tasks", "column": "planned", "title": "C",
              "position": 3},
        headers=headers,
    )
    assert ok.status_code == 201 and ok.json()["position"] == 3
