"""Cycle hunt 2026-12-30 23:33 backend regressions.

1. Mistyped/unknown fields on mutating endpoints were silently
   ignored while a default took their place (company budget cap
   never set, task ran without its approval gate, provider secret
   paired with the old URL, schedule created enabled, ...).
2. Company memory accepted "credentials are user / password" and
   "login details: user / password" phrasings.
3. Memory with a past expires_at was created but immediately
   invisible in every list/search.
4. Schedule task_template typo keys were dropped and the schedule
   ran with title/prompt defaulted to its own name.
"""

import uuid

from app.memory.service import contains_secret


def _auth(client):
    email = f"cycle2-{uuid.uuid4().hex[:8]}@example.com"
    client.post("/auth/register", json={"email": email, "password": "password123"})
    login = client.post(
        "/auth/login", data={"username": email, "password": "password123"}
    )
    return {"Authorization": f"Bearer {login.json()['access_token']}"}


def _company_employee(client, headers):
    company_id = client.post(
        "/companies", json={"name": "Cycle2 Co"}, headers=headers
    ).json()["id"]
    provider_id = client.post(
        "/providers",
        json={"name": "P", "base_url": "https://provider.example.com/v1"},
        headers=headers,
    ).json()["id"]
    employee_id = client.post(
        f"/employees?company_id={company_id}",
        json={
            "name": "E",
            "role": "Assistant",
            "provider_connection_id": provider_id,
            "provider_model_id": "mock-1",
        },
        headers=headers,
    ).json()["id"]
    return company_id, provider_id, employee_id


def test_unknown_fields_rejected_on_mutating_endpoints(client):
    headers = _auth(client)
    company_id, provider_id, employee_id = _company_employee(client, headers)

    # Budget cap typo must not silently leave the company uncapped.
    bad = client.patch(
        f"/companies/{company_id}", json={"monthly_budget": 50}, headers=headers
    )
    assert bad.status_code == 422
    good = client.patch(
        f"/companies/{company_id}",
        json={"monthly_budget_usd": 50},
        headers=headers,
    )
    assert good.status_code == 200
    assert good.json()["monthly_budget_usd"] == 50

    # Approval-gate typo must not create a task that runs ungated.
    bad = client.post(
        f"/tasks?company_id={company_id}",
        json={
            "title": "T",
            "prompt": "p",
            "employee_id": employee_id,
            "require_approval": True,
        },
        headers=headers,
    )
    assert bad.status_code == 422

    # Provider URL typo alongside a new secret must not pair the new
    # secret with the old endpoint.
    bad = client.patch(
        f"/providers/{provider_id}",
        json={"baseURL": "https://example.com/v1", "secret": "newkey999999"},
        headers=headers,
    )
    assert bad.status_code == 422

    # Schedule enable typo must not create an enabled schedule.
    bad = client.post(
        f"/companies/{company_id}/schedules",
        json={
            "name": "S",
            "cron_or_time": "09:00",
            "employee_id": employee_id,
            "task_template": {"title": "t", "prompt": "p"},
            "enable": False,
        },
        headers=headers,
    )
    assert bad.status_code == 422

    # Employee model typo, skill enable typo, register extra field.
    assert (
        client.patch(
            f"/employees/{employee_id}?company_id={company_id}",
            json={"provider_model": "other"},
            headers=headers,
        ).status_code
        == 422
    )
    assert (
        client.post(
            "/auth/register",
            json={
                "email": f"x-{uuid.uuid4().hex[:8]}@example.com",
                "password": "password123",
                "is_admin": True,
            },
        ).status_code
        == 422
    )


def test_memory_secret_credentials_and_login_details():
    assert contains_secret("credentials are admin / hunter2hunter2")
    assert contains_secret("login details: user@example.com / hunter2hunter2")
    assert contains_secret("credentials: abcdefghijklmnopqrstuv")
    assert contains_secret("login info is abcdefghijklmnopqrstuv")
    # Benign prose still passes.
    assert not contains_secret("credentials are required for this endpoint")
    assert not contains_secret("login details are in the vault")
    assert not contains_secret("the credentials are stored in the password manager")


def test_memory_past_expiry_rejected(client):
    headers = _auth(client)
    company_id, _, _ = _company_employee(client, headers)
    bad = client.post(
        "/memory",
        json={
            "title": "expired",
            "content": "old notes",
            "scope": "company",
            "company_id": company_id,
            "expires_at": "2020-01-01T00:00:00Z",
        },
        headers=headers,
    )
    assert bad.status_code == 422
    good = client.post(
        "/memory",
        json={
            "title": "future",
            "content": "fresh notes",
            "scope": "company",
            "company_id": company_id,
            "expires_at": "2999-01-01T00:00:00Z",
        },
        headers=headers,
    )
    assert good.status_code == 201
    # Patching an existing memory into the past is rejected too.
    memory_id = good.json()["id"]
    assert (
        client.patch(
            f"/memory/{memory_id}",
            json={"expires_at": "2020-01-01T00:00:00Z"},
            headers=headers,
        ).status_code
        == 422
    )


def test_schedule_task_template_unknown_keys_rejected(client):
    headers = _auth(client)
    company_id, _, employee_id = _company_employee(client, headers)
    bad = client.post(
        f"/companies/{company_id}/schedules",
        json={
            "name": "TplTypo",
            "cron_or_time": "10:00",
            "employee_id": employee_id,
            "task_template": {"titel": "hello", "promt": "do it"},
        },
        headers=headers,
    )
    assert bad.status_code == 422
    good = client.post(
        f"/companies/{company_id}/schedules",
        json={
            "name": "TplGood",
            "cron_or_time": "10:00",
            "employee_id": employee_id,
            "task_template": {"title": "hello", "prompt": "do it"},
        },
        headers=headers,
    )
    assert good.status_code == 201
    assert good.json()["task_template"]["prompt"] == "do it"


def test_employee_flat_can_permissions_saved_and_returned(client):
    """The web UI sends flat can_* checkboxes; they were silently
    ignored, so permission toggles never saved or showed."""
    headers = _auth(client)
    company_id = client.post(
        "/companies", json={"name": "Perm Co"}, headers=headers
    ).json()["id"]
    created = client.post(
        f"/employees?company_id={company_id}",
        json={
            "name": "Boss",
            "role": "CEO",
            "can_hire": True,
            "can_edit_office": True,
            "can_fire": False,
        },
        headers=headers,
    )
    assert created.status_code == 201
    body = created.json()
    assert body["can_hire"] is True
    assert body["can_edit_office"] is True
    assert body["can_fire"] is False
    assert body["action_permissions"]["can_hire"] is True

    # Partial patch of one checkbox keeps the others.
    patched = client.patch(
        f"/employees/{body['id']}?company_id={company_id}",
        json={"can_fire": True},
        headers=headers,
    )
    assert patched.status_code == 200
    assert patched.json()["can_fire"] is True
    assert patched.json()["can_hire"] is True

    listed = client.get(
        f"/employees?company_id={company_id}", headers=headers
    ).json()
    assert listed[0]["can_hire"] is True
    assert listed[0]["can_manage_tasks"] is False
