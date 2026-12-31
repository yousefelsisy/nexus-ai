"""Cycle hunt 2026-12-30 22:56 backend regressions."""

import json
import uuid

from app.memory.service import contains_secret

VALUE = "x" * 20


def test_memory_secret_spaced_key_labels():
    assert contains_secret(f"api key is {VALUE}")
    assert contains_secret(f"secret key is {VALUE}")
    assert contains_secret(f"private key is {VALUE}")
    assert contains_secret(f"access key: {VALUE}")
    # Benign prose still passes.
    assert not contains_secret("the api key is required for this endpoint")
    assert not contains_secret("private key is in the vault")


def test_register_rejects_control_char_password(client):
    r = client.post(
        "/auth/register",
        json={"email": f"nul-{uuid.uuid4().hex[:8]}@example.com", "password": "pass\x00word123"},
    )
    assert r.status_code == 422


def test_register_rejects_overlong_email_local_part(client):
    r = client.post(
        "/auth/register",
        json={"email": "a" * 65 + "@example.com", "password": "password123"},
    )
    assert r.status_code == 422
    ok = client.post(
        "/auth/register",
        json={"email": "b" * 64 + "@example.com", "password": "password123"},
    )
    assert ok.status_code in (200, 201)


def test_office_assign_rejects_unknown_field(client):
    email = f"assign-{uuid.uuid4().hex[:8]}@example.com"
    client.post("/auth/register", json={"email": email, "password": "password123"})
    login = client.post("/auth/login", data={"username": email, "password": "password123"})
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
    company_id = client.post("/companies", json={"name": "Assign Co"}, headers=headers).json()["id"]
    provider_id = client.post(
        "/providers",
        json={"name": "P", "base_url": "https://provider.example.com/v1"},
        headers=headers,
    ).json()["id"]
    emp_id = client.post(
        f"/employees?company_id={company_id}",
        json={"name": "E", "role": "Assistant", "provider_connection_id": provider_id, "provider_model_id": "gpt-4"},
        headers=headers,
    ).json()["id"]
    desk_id = json.loads(client.get(f"/office/{company_id}", headers=headers).json()["layout"])["desks"][0]["id"]
    assert client.post(
        f"/office/{company_id}/assign", json={"employee_id": emp_id, "desk_id": desk_id}, headers=headers
    ).status_code == 200
    # Mistyped field must be rejected, not silently unassign.
    bad = client.post(
        f"/office/{company_id}/assign", json={"employee_id": emp_id, "seat_id": desk_id}, headers=headers
    )
    assert bad.status_code == 422
    layout = json.loads(client.get(f"/office/{company_id}", headers=headers).json()["layout"])
    assert layout["desks"][0]["employee_id"] == emp_id
