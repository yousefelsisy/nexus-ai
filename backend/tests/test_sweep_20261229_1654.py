"""Regressions from the 2026-12-29 16:54 real-use backend sweep.

1. Inactive/archived employees: the task gate already failed their
   tasks ("Employee is inactive"), but chat still produced provider
   replies and meetings still let them speak (and spend quota).
2. Bool-as-number: pydantic lax coercion turned JSON ``true`` into
   1.0/1, so ``{"monthly_budget_usd": true}`` silently set a $1
   budget (which pauses company work), an invite expiry of true
   meant 1 hour, a card position of true meant 1, etc.
3. Tag characters (U+E0000-U+E007F) in display names: deprecated,
   invisible, and only useful for making an indistinguishable twin
   of an existing entry ("Acme" vs "Acme<tag>").
"""

import time

import pytest

from app.number_validation import reject_bool
from app.text_validation import clean_display_name


def _setup(client):
    email = f"sweep1654_{time.time_ns()}@example.com"
    client.post("/auth/register", json={"email": email, "password": "password123"})
    login = client.post("/auth/login", data={"username": email, "password": "password123"})
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
    company_id = client.post(
        "/companies", json={"name": "Sweep 1654 Co"}, headers=headers
    ).json()["id"]
    return headers, company_id


def _employee(client, headers, company_id, name="Emp"):
    return client.post(
        f"/employees?company_id={company_id}",
        json={"name": name, "role": "Dev"},
        headers=headers,
    ).json()["id"]


# --- 1. inactive / archived employees -------------------------------------


@pytest.mark.parametrize("status", ["inactive", "archived"])
def test_chat_to_inactive_employee_conflicts(client, status):
    headers, company_id = _setup(client)
    emp = _employee(client, headers, company_id)
    thread = client.get(
        f"/chat/threads/{emp}?company_id={company_id}", headers=headers
    ).json()
    client.patch(
        f"/employees/{emp}?company_id={company_id}",
        json={"status": status},
        headers=headers,
    )
    r = client.post(
        f"/chat/threads/{thread['id']}/messages?company_id={company_id}",
        json={"content": "hello?"},
        headers=headers,
    )
    assert r.status_code == 409
    # The user message is not stored for a rejected chat.
    msgs = client.get(
        f"/chat/threads/{thread['id']}/messages?company_id={company_id}",
        headers=headers,
    ).json()
    items = msgs if isinstance(msgs, list) else msgs.get("items", msgs.get("messages", []))
    assert items == []


def test_meeting_skips_inactive_participants(client):
    headers, company_id = _setup(client)
    active = _employee(client, headers, company_id, "Active One")
    inactive = _employee(client, headers, company_id, "Inactive One")
    client.patch(
        f"/employees/{inactive}?company_id={company_id}",
        json={"status": "inactive"},
        headers=headers,
    )
    meeting = client.post(
        f"/companies/{company_id}/meetings",
        json={"title": "Sync", "agenda": "plan", "participant_ids": [active, inactive]},
        headers=headers,
    ).json()
    r = client.post(
        f"/companies/{company_id}/meetings/{meeting['id']}/run",
        json={},
        headers=headers,
    )
    assert r.status_code == 200
    speakers = [t["speaker_name"] for t in r.json()["transcript"]]
    assert speakers == ["Active One"]
    assert [a["employee_id"] for a in r.json()["action_items"]] == [active]


def test_meeting_all_inactive_conflicts(client):
    headers, company_id = _setup(client)
    emp = _employee(client, headers, company_id)
    client.patch(
        f"/employees/{emp}?company_id={company_id}",
        json={"status": "archived"},
        headers=headers,
    )
    meeting = client.post(
        f"/companies/{company_id}/meetings",
        json={"title": "Sync", "agenda": "plan", "participant_ids": [emp]},
        headers=headers,
    ).json()
    r = client.post(
        f"/companies/{company_id}/meetings/{meeting['id']}/run",
        json={},
        headers=headers,
    )
    assert r.status_code == 409


# --- 2. bool is not a number ----------------------------------------------


def test_reject_bool_unit():
    with pytest.raises(ValueError):
        reject_bool(True)
    assert reject_bool(1) == 1
    assert reject_bool(1.5) == 1.5
    assert reject_bool(None) is None


def test_bool_budget_rejected_everywhere(client):
    headers, company_id = _setup(client)
    emp = _employee(client, headers, company_id)
    cases = [
        client.patch(
            f"/budgets?company_id={company_id}",
            json={"monthly_budget_usd": True},
            headers=headers,
        ),
        client.patch(
            f"/budgets/employees/{emp}?company_id={company_id}",
            json={"per_task_cap_usd": True},
            headers=headers,
        ),
        client.patch(
            f"/companies/{company_id}",
            json={"monthly_budget_usd": False},
            headers=headers,
        ),
        client.post(
            f"/employees?company_id={company_id}",
            json={"name": "BoolCap", "role": "Dev", "per_task_cap_usd": True},
            headers=headers,
        ),
        client.patch(
            f"/employees/{emp}?company_id={company_id}",
            json={"per_task_cap_usd": True},
            headers=headers,
        ),
    ]
    assert [r.status_code for r in cases] == [422] * len(cases)
    # Ordinary numbers still work, including int JSON for a float field.
    ok = client.patch(
        f"/budgets?company_id={company_id}",
        json={"monthly_budget_usd": 50},
        headers=headers,
    )
    assert ok.status_code == 200 and ok.json()["monthly_budget_usd"] == 50.0


def test_bool_int_fields_rejected(client):
    headers, company_id = _setup(client)
    emp = _employee(client, headers, company_id)
    cases = [
        client.post(
            f"/tasks?company_id={company_id}",
            json={"title": "T", "prompt": "p", "employee_id": emp, "priority": True},
            headers=headers,
        ),
        client.post(
            f"/tasks?company_id={company_id}",
            json={"title": "T", "prompt": "p", "employee_id": emp, "max_retries": True},
            headers=headers,
        ),
        client.post(
            f"/tasks?company_id={company_id}",
            json={
                "title": "T",
                "prompt": "p",
                "employee_id": emp,
                "estimated_cost_usd": True,
            },
            headers=headers,
        ),
        client.post(
            f"/boards/{company_id}/cards",
            json={"board": "tasks", "column": "planned", "title": "C", "position": True},
            headers=headers,
        ),
        client.post(
            f"/companies/{company_id}/invites",
            json={"role": "viewer", "expiry_hours": True},
            headers=headers,
        ),
        client.post(
            f"/companies/{company_id}/invites",
            json={"role": "viewer", "max_uses": True},
            headers=headers,
        ),
    ]
    assert [r.status_code for r in cases] == [422] * len(cases)


# --- 3. tag characters in names -------------------------------------------


@pytest.mark.parametrize(
    "name",
    [
        "Acme\U000e0041",  # invisible twin of "Acme"
        "\U000e0041\U000e0042",  # only tags
        "A\U000e0001B",  # language tag
        "A\U000e007f",  # cancel tag
    ],
)
def test_tag_char_names_rejected(name):
    with pytest.raises(ValueError):
        clean_display_name(name)


def test_tag_char_company_name_rejected_via_api(client):
    headers, _ = _setup(client)
    r = client.post("/companies", json={"name": "Twin\U000e0041"}, headers=headers)
    assert r.status_code == 422
    ok = client.post("/companies", json={"name": "Twin"}, headers=headers)
    assert ok.status_code == 201


def test_money_explicit_null_still_clears(client):
    headers, company_id = _setup(client)
    client.patch(
        f"/budgets?company_id={company_id}",
        json={"monthly_budget_usd": 50},
        headers=headers,
    )
    r = client.patch(
        f"/budgets?company_id={company_id}",
        json={"monthly_budget_usd": None},
        headers=headers,
    )
    assert r.status_code == 200 and r.json()["monthly_budget_usd"] is None
