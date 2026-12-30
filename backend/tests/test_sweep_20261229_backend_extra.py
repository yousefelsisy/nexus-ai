"""Extra real-use backend sweep regressions (2026-12-29 late).

Live HTTP sweep (isolated DB + mock provider, ~410 checks) found:
1. A manual board card that links a task could never be edited or
   deleted ("Cannot delete task-generated cards") even though
   task-generated board entries are synthetic ids with no DB row.
2. Logout was client-only: no endpoint revoked the refresh session,
   so a copied refresh token stayed valid after sign-out.
"""

import uuid


def _user(client, tag):
    email = f"{tag}-{uuid.uuid4().hex[:8]}@example.com"
    r = client.post("/auth/register", json={"email": email, "password": "password123"})
    assert r.status_code == 200, r.text
    return r.json()


def test_manual_card_linked_to_task_can_be_edited_and_deleted(client):
    tokens = _user(client, "board")
    h = {"Authorization": f"Bearer {tokens['access_token']}"}
    cid = client.post("/companies", json={"name": "Co"}, headers=h).json()["id"]
    emp = client.post(
        f"/employees?company_id={cid}", json={"name": "Sara", "role": "Writer"}, headers=h
    ).json()["id"]
    task = client.post(
        f"/tasks?company_id={cid}",
        json={"title": "t", "prompt": "p", "employee_id": emp},
        headers=h,
    ).json()["id"]
    card = client.post(
        f"/boards/{cid}/cards",
        json={"board": "tasks", "column": "planned", "title": "linked", "task_id": task},
        headers=h,
    )
    assert card.status_code == 201, card.text
    card_id = card.json()["id"]

    r = client.patch(
        f"/boards/{cid}/cards/{card_id}", json={"column": "done", "title": "moved"}, headers=h
    )
    assert r.status_code == 200, r.text
    assert r.json()["column"] == "done" and r.json()["task_id"] == task

    r = client.delete(f"/boards/{cid}/cards/{card_id}", headers=h)
    assert r.status_code == 200, r.text
    # Deleting the card never touches the linked task.
    assert client.get(f"/tasks/{task}?company_id={cid}", headers=h).status_code == 200


def test_logout_revokes_refresh_session(client):
    tokens = _user(client, "logout")
    h = {"Authorization": f"Bearer {tokens['access_token']}"}
    assert client.get("/auth/me", headers=h).status_code == 200

    r = client.post("/auth/logout", json={"refresh_token": tokens["refresh_token"]})
    assert r.status_code == 200 and r.json() == {"ok": True}, r.text

    # The refresh token is dead, and using it is a plain 401 (the
    # disconnected stamp), not a theft response.
    r = client.post("/auth/refresh", json={"refresh_token": tokens["refresh_token"]})
    assert r.status_code == 401, r.text
    # The session's live access token dies with it (sid check).
    assert client.get("/auth/me", headers=h).status_code == 401


def test_logout_is_idempotent_and_no_oracle(client):
    tokens = _user(client, "logout2")
    for token in (tokens["refresh_token"], tokens["refresh_token"], "bogus-token"):
        r = client.post("/auth/logout", json={"refresh_token": token})
        assert r.status_code == 200 and r.json() == {"ok": True}, r.text


def test_logout_via_access_token_only(client):
    tokens = _user(client, "logout4")
    h = {"Authorization": f"Bearer {tokens['access_token']}"}
    r = client.post("/auth/logout", headers=h)
    assert r.status_code == 200 and r.json() == {"ok": True}, r.text
    assert client.get("/auth/me", headers=h).status_code == 401
    r = client.post("/auth/refresh", json={"refresh_token": tokens["refresh_token"]})
    assert r.status_code == 401, r.text


def test_logout_does_not_kill_other_sessions(client):
    tokens = _user(client, "logout3")
    # A second, independent session for the same account.
    email = client.get(
        "/auth/me", headers={"Authorization": f"Bearer {tokens['access_token']}"}
    ).json()["email"]
    other = client.post(
        "/auth/login", data={"username": email, "password": "password123"}
    ).json()

    client.post("/auth/logout", json={"refresh_token": tokens["refresh_token"]})

    r = client.post("/auth/refresh", json={"refresh_token": other["refresh_token"]})
    assert r.status_code == 200, r.text


def test_onboarding_step_past_company_not_auto_completed(client):
    tokens = _user(client, "wizard")
    h = {"Authorization": f"Bearer {tokens['access_token']}"}
    client.post("/companies", json={"name": "Wizard Co"}, headers=h)
    r = client.patch(
        "/auth/me/onboarding", json={"status": "in_progress", "step": 4}, headers=h
    )
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "in_progress" and r.json()["step"] == 4
    me = client.get("/auth/me", headers=h).json()
    assert me["onboarding"]["should_show"] is True
    assert me["onboarding"]["step"] == 4
