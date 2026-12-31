"""Sweep 2026-12-31 06:54 backend regressions.

1. Future IP-literal hosts (https://[v7.a]/v1) were accepted and
   stored as public provider/MCP URLs (and push endpoints); no HTTP
   stack can connect to them, provider probe answered 503
   "Invalid IPv6 address". Bracketed hosts must be real IP literals.
2. Office layout item ids accepted empty/NUL/bidi-override values
   (decor id "", wall id with U+202E) while names/labels beside
   them were guarded.
3. Board cards accepted a link that does not match their board
   (memory-board card with task_id, tasks-board with memory_id),
   storing a link no board renders or follows.
"""

import json
import uuid


def _auth(client, tag="sweep0654"):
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


# --- 1. Future IP-literal hosts -----------------------------------------


def test_provider_future_ip_literal_refused_create_and_patch(client):
    headers = _auth(client)
    for url in ("https://[v7.a]/v1", "https://[v1.fe]/v1", "https://[v9.zz]/v1"):
        r = client.post(
            "/providers",
            json={"name": "u", "base_url": url, "secret": "canary123"},
            headers=headers,
        )
        assert r.status_code == 422, (url, r.text)
    ok = client.post(
        "/providers",
        json={"name": "u", "base_url": "https://example.com/v1", "secret": "canary123"},
        headers=headers,
    )
    assert ok.status_code == 201, ok.text
    r = client.patch(
        f"/providers/{ok.json()['id']}",
        json={"base_url": "https://[v7.a]/v1"},
        headers=headers,
    )
    assert r.status_code == 422, r.text


def test_mcp_future_ip_literal_refused(client):
    headers = _auth(client)
    company_id, _ = _company_employee(client, headers)
    r = client.post(
        f"/tools/mcp-servers?company_id={company_id}",
        json={"name": "m1", "transport": "http", "url": "https://[v7.a]/mcp"},
        headers=headers,
    )
    assert r.status_code == 422, r.text


def test_outbound_url_error_bracketed_hosts():
    from app.netenv import outbound_url_error

    assert outbound_url_error("https://[v7.a]/v1", allow_local=False)
    assert outbound_url_error("https://[v1.fe]/v1", allow_local=True)
    # Real IP literals keep their existing classification.
    # (A public IPv6 literal is still classified local by the
    # single-label rule, so it needs allow_local; that conservative
    # classification predates this sweep.)
    assert outbound_url_error("https://[2606:4700:4700::1111]/v1", allow_local=True) is None
    assert outbound_url_error("http://[::1]/v1", allow_local=True) is None
    assert outbound_url_error("https://example.com/v1", allow_local=False) is None


# --- 2. Office layout item ids ------------------------------------------


def test_office_layout_item_ids_guarded(client):
    headers = _auth(client)
    company_id, _ = _company_employee(client, headers)
    current = client.get(f"/office/{company_id}", headers=headers).json()
    layout = json.loads(current["layout"])
    version = current["version"]

    def put(mutated):
        return client.put(
            f"/office/{company_id}",
            json={"layout": json.dumps(mutated), "version": version},
            headers=headers,
        )

    for label, mutate in (
        ("decor empty id", lambda L: L.update(decor=[{"id": "", "kind": "plant", "x": 0, "y": 0, "w": 1, "h": 1}])),
        ("decor NUL id", lambda L: L.update(decor=[{"id": "d\x00x", "kind": "plant", "x": 0, "y": 0, "w": 1, "h": 1}])),
        ("wall bidi id", lambda L: L.update(walls=[{"id": "w\u202e1", "x": 0, "y": 0, "w": 2, "h": 1}])),
        ("door blank id", lambda L: L.update(doors=[{"id": "   ", "x": 0, "y": 0, "w": 1, "h": 1}])),
    ):
        mutated = json.loads(json.dumps(layout))
        mutate(mutated)
        r = put(mutated)
        assert r.status_code == 422, (label, r.text)

    # A normal layout still saves.
    r = put(layout)
    assert r.status_code == 200, r.text


# --- 3. Board card link must match its board ----------------------------


def test_board_card_cross_type_link_refused(client):
    headers = _auth(client)
    company_id, employee_id = _company_employee(client, headers)
    task_id = client.post(
        f"/tasks?company_id={company_id}",
        json={"title": "T", "prompt": "hi", "employee_id": employee_id},
        headers=headers,
    ).json()["id"]
    memory_id = client.post(
        "/memory",
        json={
            "title": "m",
            "company_id": company_id,
            "scope": "company",
            "content": "note here",
        },
        headers=headers,
    ).json()["id"]

    r = client.post(
        f"/boards/{company_id}/cards",
        json={"board": "memory", "column": "company", "title": "c", "task_id": task_id},
        headers=headers,
    )
    assert r.status_code == 422, r.text
    r = client.post(
        f"/boards/{company_id}/cards",
        json={"board": "tasks", "column": "planned", "title": "c", "memory_id": memory_id},
        headers=headers,
    )
    assert r.status_code == 422, r.text
    # Matching links still work.
    r = client.post(
        f"/boards/{company_id}/cards",
        json={"board": "tasks", "column": "planned", "title": "c", "task_id": task_id},
        headers=headers,
    )
    assert r.status_code == 201, r.text
    r = client.post(
        f"/boards/{company_id}/cards",
        json={"board": "memory", "column": "company", "title": "c", "memory_id": memory_id},
        headers=headers,
    )
    assert r.status_code == 201, r.text
