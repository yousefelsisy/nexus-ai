"""Regressions from the 2026-12-28 23:54 real-use backend sweep.

A Web Push subscribe endpoint carrying embedded credentials
(https://user:pass@host/...) was accepted, stored, and echoed back in
the API response. Real push endpoints never contain credentials, so
they are now rejected like other disallowed endpoint shapes.
"""


def _register(client, email):
    r = client.post("/auth/register", json={"email": email, "password": "password123"})
    assert r.status_code in (200, 201), r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def test_push_subscribe_rejects_embedded_credentials(client):
    h = _register(client, "push_creds_2354@example.com")
    cid = client.post("/companies", json={"name": "PushCo2354"}, headers=h).json()["id"]
    for endpoint in (
        "https://user:pass@push.example.com/x",
        "https://user@push.example.com/x",
    ):
        r = client.post(
            f"/companies/{cid}/notifications/subscribe",
            json={"endpoint": endpoint, "keys": {"p256dh": "BAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA", "auth": "AAAAAAAAAAAAAAAAAAAAAA"}},
            headers=h,
        )
        assert r.status_code == 422, r.text
    r = client.post(
        f"/companies/{cid}/notifications/subscribe",
        json={
            "endpoint": "https://push.example.com/x",
            "keys": {"p256dh": "BAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA", "auth": "AAAAAAAAAAAAAAAAAAAAAA"},
        },
        headers=h,
    )
    assert r.status_code == 201, r.text
