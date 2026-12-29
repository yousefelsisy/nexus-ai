"""Regressions from the 2026-12-29 17:54 real-use backend sweep.

1. Memory create with scope=employee and a company_id naming a
   different company than the employee's returned 201 and silently
   filed the memory under the employee's company. Other cross-company
   refs 404; this now does too (task scope likewise).
2. Budget PATCH with a typo'd field name (monthly_cap_usd instead of
   per_task_cap_usd) returned 200 and silently changed nothing, so a
   negative/huge cap looked accepted. The real fields were already
   validated (ge=0, le=1e9, bool rejected, numeric strings and
   explicit-null clear kept); unknown fields now 422.
3. Invite create with expires_in_hours (real field: expiry_hours)
   returned 201 using the 72h default. expiry_hours itself already
   rejected <=0; unknown fields now 422.
Minors: onboarding step=true coerced to 1; push subscribe stored
garbage keys ("!!!"/"") that could never work.
"""

import base64
import time

BOGUS = "00000000-0000-4000-8000-000000000000"


def _setup(client, companies=2):
    email = f"sweep1754_{time.time_ns()}@example.com"
    client.post("/auth/register", json={"email": email, "password": "password123"})
    login = client.post("/auth/login", data={"username": email, "password": "password123"})
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
    ids = [
        client.post("/companies", json={"name": f"Sweep1754 Co{i}"}, headers=headers).json()["id"]
        for i in range(companies)
    ]
    return headers, ids


def _employee(client, headers, company_id, name="Emp"):
    return client.post(
        f"/employees?company_id={company_id}",
        json={"name": name, "role": "Dev"},
        headers=headers,
    ).json()["id"]


# --- 1. memory cross-company ----------------------------------------------


def test_memory_employee_scope_mismatched_company_404(client):
    headers, (co1, co2) = _setup(client)
    emp2 = _employee(client, headers, co2)
    r = client.post(
        "/memory",
        json={
            "title": "x",
            "content": "y",
            "scope": "employee",
            "company_id": co1,
            "employee_id": emp2,
        },
        headers=headers,
    )
    assert r.status_code == 404


def test_memory_employee_scope_matching_or_omitted_company_ok(client):
    headers, (_co1, co2) = _setup(client)
    emp2 = _employee(client, headers, co2)
    for body_company in (co2, None):
        body = {"title": "x", "content": "y", "scope": "employee", "employee_id": emp2}
        if body_company:
            body["company_id"] = body_company
        r = client.post("/memory", json=body, headers=headers)
        assert r.status_code == 201
        assert r.json()["company_id"] == co2


def test_memory_bogus_employee_404(client):
    headers, (co1, _co2) = _setup(client)
    r = client.post(
        "/memory",
        json={
            "title": "x",
            "content": "y",
            "scope": "employee",
            "company_id": co1,
            "employee_id": BOGUS,
        },
        headers=headers,
    )
    assert r.status_code == 404


def test_memory_company_scope_cross_company_employee_404(client):
    headers, (co1, co2) = _setup(client)
    emp2 = _employee(client, headers, co2)
    r = client.post(
        "/memory",
        json={
            "title": "x",
            "content": "y",
            "scope": "company",
            "company_id": co1,
            "employee_id": emp2,
        },
        headers=headers,
    )
    assert r.status_code == 404


# --- 2. budgets -------------------------------------------------------------


def test_employee_budget_real_field_validation(client):
    headers, (co1, _co2) = _setup(client)
    emp = _employee(client, headers, co1)
    url = f"/budgets/employees/{emp}?company_id={co1}"
    for bad in (-5, 1e308, True):
        r = client.patch(url, json={"per_task_cap_usd": bad}, headers=headers)
        assert r.status_code == 422, bad
    # numeric string and explicit-null clear keep working
    r = client.patch(url, json={"per_task_cap_usd": "50"}, headers=headers)
    assert r.status_code == 200 and r.json()["per_task_cap_usd"] == 50.0
    r = client.patch(url, json={"per_task_cap_usd": None}, headers=headers)
    assert r.status_code == 200 and r.json()["per_task_cap_usd"] is None


def test_budget_unknown_field_422_not_silent_noop(client):
    headers, (co1, _co2) = _setup(client)
    emp = _employee(client, headers, co1)
    r = client.patch(
        f"/budgets/employees/{emp}?company_id={co1}",
        json={"monthly_cap_usd": -5},
        headers=headers,
    )
    assert r.status_code == 422
    r = client.patch(
        f"/budgets?company_id={co1}", json={"monthly_cap_usd": 5}, headers=headers
    )
    assert r.status_code == 422


def test_company_budget_real_field_validation(client):
    headers, (co1, _co2) = _setup(client)
    url = f"/budgets?company_id={co1}"
    for bad in (-100, 1e308, True):
        assert client.patch(url, json={"monthly_budget_usd": bad}, headers=headers).status_code == 422
    r = client.patch(url, json={"monthly_budget_usd": "50"}, headers=headers)
    assert r.status_code == 200 and r.json()["monthly_budget_usd"] == 50.0
    r = client.patch(url, json={"monthly_budget_usd": None}, headers=headers)
    assert r.status_code == 200 and r.json()["monthly_budget_usd"] is None


# --- 3. invites -------------------------------------------------------------


def test_invite_expiry_validation(client):
    headers, (co1, _co2) = _setup(client)
    url = f"/companies/{co1}/invites"
    for body in (
        {"role": "viewer", "expiry_hours": 0},
        {"role": "viewer", "expiry_hours": -1},
        {"role": "viewer", "max_uses": 0},
        {"role": "viewer", "max_uses": -3},
        # typo'd field must not silently fall back to defaults
        {"role": "viewer", "expires_in_hours": 0},
        {"role": "viewer", "expires_in_hours": -1},
    ):
        r = client.post(url, json=body, headers=headers)
        assert r.status_code == 422, body
    r = client.post(url, json={"role": "viewer", "expiry_hours": 1}, headers=headers)
    assert r.status_code in (200, 201)


# --- minors -----------------------------------------------------------------


def test_onboarding_step_bool_422(client):
    headers, _ids = _setup(client, companies=1)
    r = client.patch(
        "/auth/me/onboarding", json={"status": "in_progress", "step": True}, headers=headers
    )
    assert r.status_code == 422
    r = client.patch(
        "/auth/me/onboarding", json={"status": "in_progress", "step": 2}, headers=headers
    )
    assert r.status_code == 200


def test_push_subscribe_invalid_keys_422(client):
    headers, (co1, _co2) = _setup(client)
    url = f"/companies/{co1}/notifications/subscribe"
    r = client.post(
        url,
        json={"endpoint": "https://push.example.com/x", "keys": {"p256dh": "!!!", "auth": ""}},
        headers=headers,
    )
    assert r.status_code == 422
    good = {
        "p256dh": base64.urlsafe_b64encode(b"\x04" + b"\x01" * 64).decode().rstrip("="),
        "auth": base64.urlsafe_b64encode(b"\x02" * 16).decode().rstrip("="),
    }
    r = client.post(
        url, json={"endpoint": "https://push.example.com/y", "keys": good}, headers=headers
    )
    assert r.status_code == 201
    # empty keys dict remains allowed (keys optional in the API)
    r = client.post(
        url, json={"endpoint": "https://push.example.com/z", "keys": {}}, headers=headers
    )
    assert r.status_code == 201
