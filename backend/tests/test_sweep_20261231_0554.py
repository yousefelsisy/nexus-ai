"""Sweep 2026-12-31 05:54 backend regressions (cycle of five).

1. Percent-encoded hosts were still accepted/stored on provider
   create/PATCH and push-subscribe endpoints (%31%32%37.0.0.1 is
   127.0.0.1) while plain loopback is refused for non-admins; the
   04:54 fix covered MCP/outbound URLs but not these hand-rolled
   copies.
2. Register ``remember_me`` silently coerced "yes"/"no"/1/0,
   choosing a session lifetime instead of refusing like every
   other JSON toggle.
3. Memory secret scan stored sshpass inline passwords and
   htpasswd/crypt password hashes verbatim.
4. Decision note/reason fields (approval reason/reviewer_note,
   proposal-decide note, admin-board note) stored NUL/bidi
   characters (proposal note lands in the proposal result, an
   approval reject reason in task.error, an admin reply note is
   appended to the task prompt).
5. Agent-action execution bypassed the multiline text guard:
   executing a proposal stored a NUL department description, a
   NUL task prompt, and a NUL hire role verbatim.
"""

import base64
import uuid

BAD = ["a\x00b", "safe\u202etxt"]
GOOD = "مرحبا بالعالم 👋\nline2\ttabbed"


def _auth(client, tag="sweep0554"):
    email = f"{tag}-{uuid.uuid4().hex[:8]}@example.com"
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


# --- 1. Percent-encoded hosts -------------------------------------------


def test_provider_percent_host_refused_create_and_patch(client):
    headers = _auth(client)
    for url in (
        "https://%31%32%37.0.0.1/v1",
        "https://evil%2eexample.com/v1",
        "https://127.0.0.1%09/v1",
    ):
        r = client.post(
            "/providers", json={"name": "pct", "base_url": url}, headers=headers
        )
        assert r.status_code == 422, (url, r.text)
    good = client.post(
        "/providers",
        json={"name": "Good", "base_url": "https://api.example.com/v1"},
        headers=headers,
    )
    assert good.status_code == 201, good.text
    r = client.patch(
        f"/providers/{good.json()['id']}",
        json={"base_url": "https://%31%32%37.0.0.1/v1"},
        headers=headers,
    )
    assert r.status_code == 422, r.text


def test_push_subscribe_percent_host_refused(client):
    headers = _auth(client)
    cid, _eid = _company_employee(client, headers)
    keys = {
        "p256dh": base64.urlsafe_b64encode(b"\x04" + b"A" * 64).decode().rstrip("="),
        "auth": base64.urlsafe_b64encode(b"B" * 16).decode().rstrip("="),
    }
    r = client.post(
        f"/companies/{cid}/notifications/subscribe",
        json={"endpoint": "https://%31%32%37.0.0.1/push", "keys": keys},
        headers=headers,
    )
    assert r.status_code == 422, r.text
    r = client.post(
        f"/companies/{cid}/notifications/subscribe",
        json={"endpoint": "https://push.example.com/x", "keys": keys},
        headers=headers,
    )
    assert r.status_code == 201, r.text


# --- 2. remember_me strictness -------------------------------------------


def test_register_remember_me_must_be_bool(client):
    for val in ("yes", "no", 1, 0, "true"):
        email = f"rm-{uuid.uuid4().hex[:8]}@example.com"
        r = client.post(
            "/auth/register",
            json={"email": email, "password": "password123", "remember_me": val},
        )
        assert r.status_code == 422, (val, r.text)
    for val in (True, False):
        email = f"rm-{uuid.uuid4().hex[:8]}@example.com"
        r = client.post(
            "/auth/register",
            json={"email": email, "password": "password123", "remember_me": val},
        )
        assert r.status_code == 200, (val, r.text)
        assert r.json()["remember_me"] is val


# --- 3. Memory secret shapes ----------------------------------------------


def test_memory_refuses_sshpass_and_htpasswd_hashes(client):
    headers = _auth(client)
    cid, _eid = _company_employee(client, headers)
    for content in (
        "sshpass -p hunter2hunter2 ssh user@host",
        "admin:$apr1$xyz$abcdefghijklmnopqrstuv",
        "root:$6$rounds=5000$saltstring$abcdefghijklmnopqrstuvwx",
        "user:{SHA}W6ph5Mm5Pz8GgiULbPgzG37mj9g=",
    ):
        r = client.post(
            "/memory",
            json={
                "title": "M",
                "content": content,
                "scope": "company",
                "company_id": cid,
            },
            headers=headers,
        )
        assert r.status_code == 400, (content, r.text)
    for content in (
        "sshpass is a tool we avoid; use keys instead",
        "the htpasswd file format is documented in the wiki",
        GOOD,
    ):
        r = client.post(
            "/memory",
            json={
                "title": "M ok",
                "content": content,
                "scope": "company",
                "company_id": cid,
            },
            headers=headers,
        )
        assert r.status_code == 201, (content, r.text)


# --- 4. Decision note/reason fields ----------------------------------------


def test_proposal_decide_note_refuses_control_and_bidi(client):
    headers = _auth(client)
    cid, eid = _company_employee(client, headers)
    for bad in BAD:
        r = client.post(
            f"/actions?company_id={cid}",
            json={
                "employee_id": eid,
                "action": "create_department",
                "payload": {"dept_data": {"name": "Note Dept"}},
            },
            headers=headers,
        )
        pid = r.json()["proposal_id"]
        r = client.post(
            f"/actions/proposals/{pid}/decide?company_id={cid}",
            json={"decision": "reject", "note": bad},
            headers=headers,
        )
        assert r.status_code == 422, r.text
    # A clean note still decides.
    r = client.post(
        f"/actions?company_id={cid}",
        json={
            "employee_id": eid,
            "action": "create_department",
            "payload": {"dept_data": {"name": "Note Dept 2"}},
        },
        headers=headers,
    )
    pid = r.json()["proposal_id"]
    r = client.post(
        f"/actions/proposals/{pid}/decide?company_id={cid}",
        json={"decision": "reject", "note": GOOD},
        headers=headers,
    )
    assert r.status_code == 200, r.text


def test_approval_and_admin_board_notes_refuse_control(client):
    headers = _auth(client)
    cid, _eid = _company_employee(client, headers)
    # Schema-level: unknown ids 404 only after body validation, so a
    # 422 here proves the note guard runs first.
    for bad in BAD:
        r = client.post(
            f"/approvals/{uuid.uuid4()}/reject?company_id={cid}",
            json={"reason": bad},
            headers=headers,
        )
        assert r.status_code == 422, r.text
        r = client.post(
            f"/approvals/{uuid.uuid4()}/approve?company_id={cid}",
            json={"reviewer_note": bad},
            headers=headers,
        )
        assert r.status_code == 422, r.text
        r = client.post(
            "/admin-board/action",
            json={
                "company_id": cid,
                "kind": "hiring",
                "item_id": str(uuid.uuid4()),
                "decision": "reject",
                "note": bad,
            },
            headers=headers,
        )
        assert r.status_code == 422, r.text


# --- 5. Agent-action execution text guard ----------------------------------


def _propose_and_approve(client, headers, cid, eid, action, payload):
    r = client.post(
        f"/actions?company_id={cid}",
        json={"employee_id": eid, "action": action, "payload": payload},
        headers=headers,
    )
    assert r.status_code == 200, r.text
    pid = r.json().get("proposal_id")
    if pid:
        r = client.post(
            f"/actions/proposals/{pid}/decide?company_id={cid}",
            json={"decision": "approve"},
            headers=headers,
        )
        assert r.status_code == 200, r.text
        return r.json()
    return r.json()


def test_action_execution_refuses_control_text(client):
    headers = _auth(client)
    cid, eid = _company_employee(client, headers)
    # Department description with NUL must not execute/store.
    out = _propose_and_approve(
        client,
        headers,
        cid,
        eid,
        "create_department",
        {"dept_data": {"name": "Desc Dept", "description": "a\x00b"}},
    )
    assert out.get("status") != "executed", out
    depts = client.get(f"/org/departments?company_id={cid}", headers=headers).json()
    assert all("\x00" not in (d.get("description") or "") for d in depts)
    # Task prompt with NUL must not execute/store.
    out = _propose_and_approve(
        client,
        headers,
        cid,
        eid,
        "create_task",
        {"task_data": {"title": "Action Task", "prompt": "a\x00b"}},
    )
    assert out.get("status") != "executed", out
    tasks = client.get(f"/tasks?company_id={cid}", headers=headers).json()
    assert all("\x00" not in (t.get("prompt") or "") for t in tasks)
    # Clean action payloads still execute.
    out = _propose_and_approve(
        client,
        headers,
        cid,
        eid,
        "create_task",
        {"task_data": {"title": "Clean Task", "prompt": GOOD}},
    )
    assert out.get("status") == "executed", out


def test_action_hire_refuses_control_role(client):
    headers = _auth(client)
    cid, eid = _company_employee(client, headers)
    hire = client.post(
        f"/hiring/requests?company_id={cid}",
        json={"title": "Hire X", "role_needed": "dev"},
        headers=headers,
    ).json()
    r = client.post(
        f"/hiring/requests/{hire['id']}/propose?company_id={cid}",
        json={
            "proposed_name": "New Hire",
            "proposed_system_prompt": "work hard",
            "proposed_rank": "member",
        },
        headers=headers,
    )
    assert r.status_code == 200, r.text
    out = _propose_and_approve(
        client,
        headers,
        cid,
        eid,
        "hire_employee",
        {"hire_data": {"hiring_request_id": hire["id"], "role": "a\x00b"}},
    )
    assert out.get("status") != "executed", out
    employees = client.get(f"/employees?company_id={cid}", headers=headers).json()
    assert all("\x00" not in (e.get("role") or "") for e in employees)
