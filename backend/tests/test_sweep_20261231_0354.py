"""Sweep 2026-12-31 03:54 backend regressions (cycle of five).

1. Chat content and meeting-intervention messages accepted and
   stored NUL/ESC/bidi-override characters verbatim.
2. Intervening in a meeting whose actions were already approved
   appended turns after the terminal state. (Intervening on a
   merely completed meeting stays allowed: run -> intervene ->
   approve-actions is the designed lifecycle.)
3. Onboarding used_before/step silently coerced "yes"/1/"2".
4. Office layout room/zone/desk/detected-room names accepted
   NUL/bidi-override/blank values.
5. A detected room's head_employee_id was never validated, so a
   bogus/cross-company head was stored.
"""

import copy
import json
import uuid

import pytest


def _auth(client):
    email = f"sweep0354-{uuid.uuid4().hex[:8]}@example.com"
    client.post("/auth/register", json={"email": email, "password": "password123"})
    login = client.post(
        "/auth/login", data={"username": email, "password": "password123"}
    )
    return {"Authorization": f"Bearer {login.json()['access_token']}"}


def _company_employee(client, headers, name="Sweep Co"):
    company_id = client.post(
        "/companies", json={"name": name}, headers=headers
    ).json()["id"]
    employee_id = client.post(
        f"/employees?company_id={company_id}",
        json={"name": "Alice", "role": "dev"},
        headers=headers,
    ).json()["id"]
    return company_id, employee_id


# --- 1. Chat / intervene control characters ----------------------------


@pytest.mark.parametrize(
    "content", ["a\x00b", "safe\u202etxt", "a\x1b[31mb", "a\u2066b"]
)
def test_chat_control_and_bidi_content_refused(client, content):
    headers = _auth(client)
    company_id, employee_id = _company_employee(client, headers)
    thread = client.get(
        f"/chat/threads/{employee_id}?company_id={company_id}", headers=headers
    ).json()
    bad = client.post(
        f"/chat/threads/{thread['id']}/messages?company_id={company_id}",
        json={"content": content},
        headers=headers,
    )
    assert bad.status_code == 422, bad.text
    messages = client.get(
        f"/chat/threads/{thread['id']}/messages?company_id={company_id}",
        headers=headers,
    ).json()
    assert all(m["role"] != "user" for m in messages)


def test_chat_multiline_and_arabic_still_allowed(client):
    headers = _auth(client)
    company_id, employee_id = _company_employee(client, headers)
    thread = client.get(
        f"/chat/threads/{employee_id}?company_id={company_id}", headers=headers
    ).json()
    good = client.post(
        f"/chat/threads/{thread['id']}/messages?company_id={company_id}",
        json={"content": "مرحبا\nline2\ttabbed"},
        headers=headers,
    )
    assert good.status_code == 200, good.text


def test_intervene_control_content_refused(client):
    headers = _auth(client)
    company_id, employee_id = _company_employee(client, headers)
    meeting = client.post(
        f"/companies/{company_id}/meetings",
        json={"title": "M", "participant_ids": [employee_id]},
        headers=headers,
    ).json()
    bad = client.post(
        f"/companies/{company_id}/meetings/{meeting['id']}/intervene",
        json={"message": "bad\x00note"},
        headers=headers,
    )
    assert bad.status_code == 422, bad.text


# --- 2. Intervene after actions approved -------------------------------


def test_intervene_after_actions_approved_conflicts(client):
    headers = _auth(client)
    company_id, employee_id = _company_employee(client, headers)
    base = f"/companies/{company_id}"
    meeting = client.post(
        f"{base}/meetings",
        json={"title": "M", "participant_ids": [employee_id]},
        headers=headers,
    ).json()
    # Draft intervene works.
    draft = client.post(
        f"{base}/meetings/{meeting['id']}/intervene",
        json={"message": "draft note"},
        headers=headers,
    )
    assert draft.status_code == 200, draft.text
    run = client.post(f"{base}/meetings/{meeting['id']}/run", headers=headers)
    assert run.status_code == 200 and run.json()["status"] == "completed"
    # Completed intervene is the designed lifecycle and stays allowed.
    done = client.post(
        f"{base}/meetings/{meeting['id']}/intervene",
        json={"message": "focus on pricing"},
        headers=headers,
    )
    assert done.status_code == 200, done.text
    approve = client.post(
        f"{base}/meetings/{meeting['id']}/approve-actions", headers=headers
    )
    assert approve.status_code == 200, approve.text
    transcript_before = client.get(
        f"{base}/meetings/{meeting['id']}", headers=headers
    ).json()["transcript"]
    late = client.post(
        f"{base}/meetings/{meeting['id']}/intervene",
        json={"message": "too late"},
        headers=headers,
    )
    assert late.status_code == 409, late.text
    transcript_after = client.get(
        f"{base}/meetings/{meeting['id']}", headers=headers
    ).json()["transcript"]
    assert transcript_after == transcript_before


# --- 3. Onboarding strict bool/int -------------------------------------


@pytest.mark.parametrize("value", ["yes", "true", 1, 0])
def test_onboarding_used_before_must_be_bool(client, value):
    headers = _auth(client)
    bad = client.patch(
        "/auth/me/onboarding", json={"used_before": value}, headers=headers
    )
    assert bad.status_code == 422, bad.text


@pytest.mark.parametrize("value", [True, False])
def test_onboarding_used_before_real_bool_ok(client, value):
    headers = _auth(client)
    good = client.patch(
        "/auth/me/onboarding", json={"used_before": value}, headers=headers
    )
    assert good.status_code == 200, good.text


@pytest.mark.parametrize("value", ["2", True, 1.5])
def test_onboarding_step_must_be_int(client, value):
    headers = _auth(client)
    bad = client.patch(
        "/auth/me/onboarding", json={"step": value}, headers=headers
    )
    assert bad.status_code == 422, bad.text


# --- 4 + 5. Office layout names and detected-room head -----------------


def _layout(client, headers, company_id):
    office = client.get(f"/office/{company_id}", headers=headers).json()
    return json.loads(office["layout"]), office["version"]


def _put_layout(client, headers, company_id, layout, version):
    return client.put(
        f"/office/{company_id}",
        json={"layout": json.dumps(layout), "version": version},
        headers=headers,
    )


@pytest.mark.parametrize(
    "mutate",
    [
        lambda lay: lay["rooms"][0].update({"name": "bad\u202eroom"}),
        lambda lay: lay["rooms"][0].update({"name": ""}),
        lambda lay: lay["rooms"][0].update({"name": "   "}),
        lambda lay: lay["desks"][0].update({"label": "a\x00b"}),
        lambda lay: lay["desks"][0].update({"label": ""}),
        lambda lay: lay["zones"].append(
            {"id": "z1", "name": "bad\u202ezone", "x": 0, "y": 0, "w": 2, "h": 2}
        ),
        lambda lay: lay["detected_rooms"].append(
            {"id": "dr1", "name": "bad\u202eroom", "x": 0, "y": 0, "w": 2, "h": 2}
        ),
    ],
)
def test_office_layout_names_reject_control_bidi_blank(client, mutate):
    headers = _auth(client)
    company_id, _ = _company_employee(client, headers)
    layout, version = _layout(client, headers, company_id)
    mutated = copy.deepcopy(layout)
    mutate(mutated)
    bad = _put_layout(client, headers, company_id, mutated, version)
    assert bad.status_code == 422, bad.text


def test_office_layout_unnamed_detected_room_still_allowed(client):
    headers = _auth(client)
    company_id, employee_id = _company_employee(client, headers)
    layout, version = _layout(client, headers, company_id)
    layout["detected_rooms"].append(
        {
            "id": "dr1",
            "name": "",
            "x": 0,
            "y": 0,
            "w": 2,
            "h": 2,
            "head_employee_id": employee_id,
        }
    )
    good = _put_layout(client, headers, company_id, layout, version)
    assert good.status_code == 200, good.text


def test_detected_room_bogus_head_refused(client):
    headers = _auth(client)
    company_id, _ = _company_employee(client, headers)
    layout, version = _layout(client, headers, company_id)
    layout["detected_rooms"].append(
        {
            "id": "dr1",
            "name": "Room",
            "x": 0,
            "y": 0,
            "w": 2,
            "h": 2,
            "head_employee_id": str(uuid.uuid4()),
        }
    )
    bad = _put_layout(client, headers, company_id, layout, version)
    assert bad.status_code == 422, bad.text


def test_detected_room_cross_company_head_refused(client):
    headers = _auth(client)
    company_id, _ = _company_employee(client, headers)
    _, other_employee_id = _company_employee(client, headers, name="Other Co")
    layout, version = _layout(client, headers, company_id)
    layout["detected_rooms"].append(
        {
            "id": "dr1",
            "name": "Room",
            "x": 0,
            "y": 0,
            "w": 2,
            "h": 2,
            "head_employee_id": other_employee_id,
        }
    )
    bad = _put_layout(client, headers, company_id, layout, version)
    assert bad.status_code == 422, bad.text
