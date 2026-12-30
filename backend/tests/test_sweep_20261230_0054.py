"""Hourly real-use backend sweep regressions (2026-12-30 00:54).

Live HTTP sweep (~2,200 checks, 2 isolated instances + mock provider)
found: POST /auth/logout with an empty JSON body ({}) or
{"refresh_token": null} answered 422, contradicting its always-ok /
no-oracle contract — a client that already cleared its tokens (or
holds only an access token) must still get {"ok": True}. The frontend
worked around it by omitting the body; the endpoint now accepts an
optional refresh_token.
"""

import uuid


def _user(client, tag):
    email = f"{tag}-{uuid.uuid4().hex[:8]}@example.com"
    r = client.post("/auth/register", json={"email": email, "password": "password123"})
    assert r.status_code == 200, r.text
    return r.json()


def test_logout_empty_body_object_is_ok(client):
    r = client.post("/auth/logout", json={})
    assert r.status_code == 200 and r.json() == {"ok": True}, r.text


def test_logout_null_refresh_token_is_ok(client):
    r = client.post("/auth/logout", json={"refresh_token": None})
    assert r.status_code == 200 and r.json() == {"ok": True}, r.text


def test_logout_empty_body_with_access_token_still_revokes(client):
    tokens = _user(client, "logout-empty")
    h = {"Authorization": f"Bearer {tokens['access_token']}"}
    r = client.post("/auth/logout", json={}, headers=h)
    assert r.status_code == 200 and r.json() == {"ok": True}, r.text
    assert client.get("/auth/me", headers=h).status_code == 401
    r = client.post("/auth/refresh", json={"refresh_token": tokens["refresh_token"]})
    assert r.status_code == 401, r.text


def test_logout_malformed_refresh_token_type_still_422(client):
    r = client.post("/auth/logout", json={"refresh_token": 12345})
    assert r.status_code == 422, r.text
