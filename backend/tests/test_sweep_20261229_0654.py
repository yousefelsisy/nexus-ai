"""Regressions from the 2026-12-29 06:54 real-use backend sweep.

Employee create/update accepted a 10,000-character ``provider_model_id``
(the column is String(255)), model ids containing NUL/bidi-override
characters, an unbounded ``action_permissions`` dict (500 entries), and
duplicate ``memory_scopes``. Model ids now follow the display-name
rules with a 255 cap, action permissions are capped at 32 entries with
sane keys, and memory scopes are de-duplicated.
"""

import pytest
from pydantic import ValidationError

from app.employees.router import EmployeeCreate, EmployeeUpdate


def test_model_id_length_capped():
    with pytest.raises(ValidationError):
        EmployeeCreate(name="A", role="Dev", provider_model_id="m" * 10_000)
    with pytest.raises(ValidationError):
        EmployeeUpdate(provider_model_id="m" * 256)
    assert EmployeeUpdate(provider_model_id="m" * 255).provider_model_id == "m" * 255


def test_model_id_control_and_bidi_rejected():
    for bad in ("gpt\x00-4", "gpt\u202e4", "gpt\n-4"):
        with pytest.raises(ValidationError):
            EmployeeCreate(name="A", role="Dev", provider_model_id=bad)
        with pytest.raises(ValidationError):
            EmployeeUpdate(provider_model_id=bad)


def test_model_id_normal_values_kept():
    for good in ("gpt-4", "meta-llama/Llama-3-70b-instruct", "claude-3-5-sonnet-20241022"):
        assert EmployeeCreate(
            name="A", role="Dev", provider_model_id=good
        ).provider_model_id == good
    # Blank dropdown value still means "none", surrounding space trimmed.
    assert EmployeeUpdate(provider_model_id="  ").provider_model_id is None
    assert EmployeeUpdate(provider_model_id=" gpt-4 ").provider_model_id == "gpt-4"
    assert EmployeeUpdate(provider_model_id=None).provider_model_id is None


def test_action_permissions_capped():
    with pytest.raises(ValidationError):
        EmployeeUpdate(action_permissions={f"k{i}": True for i in range(500)})
    with pytest.raises(ValidationError):
        EmployeeUpdate(action_permissions={"k" * 65: True})
    with pytest.raises(ValidationError):
        EmployeeUpdate(action_permissions={"bad\x00key": True})
    ok = {"can_hire": True, "can_fire": False}
    assert EmployeeUpdate(action_permissions=ok).action_permissions == ok


def test_memory_scopes_deduplicated():
    assert EmployeeCreate(
        name="A", role="Dev", memory_scopes=["company"] * 50
    ).memory_scopes == ["company"]
    assert EmployeeUpdate(
        memory_scopes=["employee", "company", "employee"]
    ).memory_scopes == ["employee", "company"]


def test_employee_api_rejects_bad_model_id(client):
    client.post(
        "/auth/register",
        json={"email": "sweep0654@example.com", "password": "password123"},
    )
    login = client.post(
        "/auth/login",
        data={"username": "sweep0654@example.com", "password": "password123"},
    )
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
    cid = client.post(
        "/companies", json={"name": "Sweep 0654 Co"}, headers=headers
    ).json()["id"]
    bad = client.post(
        f"/employees?company_id={cid}",
        json={"name": "Emp", "role": "Dev", "provider_model_id": "m" * 10_000},
        headers=headers,
    )
    assert bad.status_code == 422
    good = client.post(
        f"/employees?company_id={cid}",
        json={"name": "Emp", "role": "Dev", "provider_model_id": "gpt-4"},
        headers=headers,
    )
    assert good.status_code == 201
    eid = good.json()["id"]
    patched = client.patch(
        f"/employees/{eid}?company_id={cid}",
        json={"provider_model_id": "gpt\x00-4"},
        headers=headers,
    )
    assert patched.status_code == 422
    after = client.get(f"/employees/{eid}?company_id={cid}", headers=headers)
    assert after.json()["provider_model_id"] == "gpt-4"
