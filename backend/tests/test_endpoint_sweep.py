"""Endpoint sweep regressions: FK-on deletes, NaN money, error shape,
authz-before-existence, memory link normalization."""

import uuid


def _user(client, tag):
    email = f"{tag}-{uuid.uuid4().hex[:8]}@example.com"
    r = client.post("/auth/register", json={"email": email, "password": "password123"})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def _company(client, h):
    r = client.post("/companies", json={"name": "Co"}, headers=h)
    assert r.status_code == 201, r.text
    return r.json()["id"]


def _employee(client, h, cid, **extra):
    r = client.post(f"/employees?company_id={cid}", json={"name": "Sara", "role": "Writer", **extra}, headers=h)
    assert r.status_code == 201, r.text
    return r.json()["id"]


def test_referenced_deletes_do_not_500(client):
    h = _user(client, "fk")
    cid = _company(client, h)
    prov = client.post(
        "/providers", json={"name": "P", "base_url": "https://example.com/v1"}, headers=h
    ).json()["id"]
    dept = client.post(f"/org/departments?company_id={cid}", json={"name": "D"}, headers=h).json()["id"]
    emp = _employee(client, h, cid, department_id=dept, provider_connection_id=prov)
    task = client.post(
        f"/tasks?company_id={cid}", json={"title": "t", "prompt": "p", "employee_id": emp}, headers=h
    ).json()["id"]
    card = client.post(
        f"/boards/{cid}/cards",
        json={"board": "tasks", "column": "planned", "title": "c", "task_id": task},
        headers=h,
    )
    assert card.status_code == 201, card.text

    assert client.delete(f"/providers/{prov}", headers=h).status_code == 200
    assert client.delete(f"/org/departments/{dept}?company_id={cid}", headers=h).status_code == 200
    assert client.delete(f"/tasks/{task}?company_id={cid}", headers=h).status_code == 200
    # Employee with history: clean 409 with guidance, never 500.
    r = client.delete(f"/employees/{emp}?company_id={cid}", headers=h)
    assert r.status_code in (200, 409), r.text
    if r.status_code == 409:
        assert "inactive" in r.json()["detail"]


def test_nan_and_infinity_money_rejected(client):
    h = _user(client, "nan")
    cid = _company(client, h)
    emp = _employee(client, h, cid)
    for raw in (b'{"monthly_budget_usd": NaN}', b'{"monthly_budget_usd": Infinity}'):
        r = client.patch(
            f"/budgets?company_id={cid}", content=raw, headers={**h, "Content-Type": "application/json"}
        )
        assert r.status_code == 422, r.text
    body = f'{{"title":"t","prompt":"p","employee_id":"{emp}","estimated_cost_usd": NaN}}'.encode()
    r = client.post(f"/tasks?company_id={cid}", content=body, headers={**h, "Content-Type": "application/json"})
    assert r.status_code == 422, r.text


def test_validation_error_does_not_echo_password(client):
    r = client.post("/auth/register", json={"email": "weak@example.com", "password": "shortpw"})
    assert r.status_code == 422
    assert "shortpw" not in r.text
    assert r.json()["error"]["code"] == "validation_failed"
    assert r.json()["detail"] == r.json()["error"]["message"]


def test_unknown_route_error_envelope(client):
    r = client.get("/no-such-route")
    assert r.status_code == 404
    assert r.json()["error"]["code"] == "not_found"
    assert r.json()["detail"] == "Not Found"


def test_non_member_cannot_probe_company_owner(client):
    owner = _user(client, "owner")
    cid = _company(client, owner)
    owner_id = client.get("/auth/me", headers=owner).json()["id"]
    outsider = _user(client, "outsider")
    r = client.patch(f"/companies/{cid}/members/{owner_id}", json={"role": "member"}, headers=outsider)
    assert r.status_code == 404, r.text
    r = client.delete(f"/companies/{cid}/members/{owner_id}", headers=outsider)
    assert r.status_code == 404, r.text


def test_memory_links_normalized_to_scope(client):
    h = _user(client, "mem")
    cid = _company(client, h)
    emp = _employee(client, h, cid)
    r = client.post(
        "/memory",
        json={"title": "t", "content": "hello", "scope": "user", "company_id": cid, "employee_id": emp},
        headers=h,
    )
    assert r.status_code == 201, r.text
    assert r.json()["company_id"] is None and r.json()["employee_id"] is None
    r = client.post(
        "/memory",
        json={"title": "t", "content": "hello", "scope": "employee", "employee_id": emp, "company_id": "bogus"},
        headers=h,
    )
    # 2026-12-29 17:54 sweep: a supplied company_id that contradicts
    # the employee's company is a cross-company ref (404, like other
    # areas), not silently normalized to the employee's company.
    assert r.status_code == 404, r.text
    r = client.post(
        "/memory",
        json={"title": "t", "content": "hello", "scope": "company", "company_id": cid, "employee_id": "bogus"},
        headers=h,
    )
    assert r.status_code == 404, r.text


def test_company_name_length_capped(client):
    h = _user(client, "long")
    r = client.post("/companies", json={"name": "x" * 256}, headers=h)
    assert r.status_code == 422, r.text
