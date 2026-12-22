"""LAN security: an unpaired device on the same Wi-Fi can reach /health
only. Every private record requires an authenticated session; the pairing
token only starts that session. No blanket null-origin CORS allowance."""

import time

PRIVATE_GETS = [
    "/companies",
    "/employees",
    "/chat/threads",
    "/auth/me",
    "/pairing/token",  # wrong method too, must not leak
]

PRIVATE_POSTS = [
    ("/companies", {"name": "Nope"}),
    ("/employees", {"name": "Nope"}),
    ("/chat/threads/some-id/messages", {"content": "hi"}),
    ("/pairing/token", {}),
]


def test_health_reachable_without_auth(client):
    r = client.get("/health")
    assert r.status_code == 200


def test_unpaired_cannot_read_private(client):
    for path in PRIVATE_GETS[:-1]:
        r = client.get(path)
        assert r.status_code in (401, 403), (path, r.status_code, r.text)


def test_unpaired_cannot_change_private(client):
    for path, body in PRIVATE_POSTS:
        r = client.post(path, json=body)
        assert r.status_code in (401, 403), (path, r.status_code, r.text)
    r = client.delete("/companies/some-id")
    assert r.status_code in (401, 403)


def test_bad_token_rejected(client):
    r = client.get("/companies", headers={"Authorization": "Bearer not-a-real-token"})
    assert r.status_code in (401, 403)


def test_pairing_redeem_starts_session_then_private_works(client):
    email = f"lan{int(time.time() * 1000)}@example.com"
    r = client.post(
        "/auth/register",
        json={"email": email, "password": "Lan-Security-123!"},
    )
    assert r.status_code == 200, r.text
    auth = {"Authorization": f"Bearer {r.json()['access_token']}"}
    created = client.post("/companies", json={"name": "Mine"}, headers=auth)
    assert created.status_code in (200, 201), created.text

    token = client.post("/pairing/token", headers=auth).json()["token"]
    # Before redeeming, the pairing token itself grants nothing private.
    r = client.get("/companies", headers={"Authorization": f"Bearer {token}"})
    assert r.status_code in (401, 403)

    redeemed = client.post("/pairing/redeem", json={"token": token})
    assert redeemed.status_code == 200, redeemed.text
    session = {"Authorization": f"Bearer {redeemed.json()['access_token']}"}
    r = client.get("/companies", headers=session)
    assert r.status_code == 200
    assert any(c["name"] == "Mine" for c in r.json())
    r = client.get("/auth/me", headers=session)
    assert r.status_code == 200 and r.json()["email"] == email


def test_cors_null_origin_not_allowed(client):
    r = client.get("/health", headers={"Origin": "null"})
    assert "access-control-allow-origin" not in r.headers
    pre = client.options(
        "/companies",
        headers={
            "Origin": "null",
            "Access-Control-Request-Method": "GET",
            "Access-Control-Request-Headers": "authorization",
        },
    )
    assert pre.headers.get("access-control-allow-origin") != "null"
