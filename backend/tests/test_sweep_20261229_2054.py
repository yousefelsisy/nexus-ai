"""Regressions from the 2026-12-29 20:54 real-use backend sweep.

Rotating ``X-Forwarded-For`` bypassed the login/register/pairing
rate limits: uvicorn's default proxy-header handling trusts the
header from a loopback peer and rewrites ``request.client.host`` to
the asserted value, so each guess minted a fresh bucket (12 wrong
passwords, no 429). NEXUS AI is never behind a reverse proxy, so
launch points now pass ``proxy_headers=False`` /
``--no-proxy-headers`` and the app collapses forwarded-header
requests into one rate-limit bucket as a backstop. Session IPs are
likewise never recorded from an asserted address.
"""

import pathlib
import time
import uuid

from app.netenv import has_forwarded_headers, rate_limit_host


def _email(tag):
    return f"{tag}-{uuid.uuid4().hex[:10]}@example.com"


class _Req:
    def __init__(self, headers=None, host="127.0.0.1"):
        self.headers = headers or {}
        self.client = type("C", (), {"host": host})()


def test_rate_limit_host_collapses_forwarded():
    assert rate_limit_host(_Req()) == "127.0.0.1"
    for name in ("x-forwarded-for", "x-real-ip", "forwarded"):
        req = _Req({name: "203.0.113.7"})
        assert has_forwarded_headers(req)
        assert rate_limit_host(req) == "forwarded"
    # Rotating the asserted address cannot change the bucket.
    buckets = {
        rate_limit_host(_Req({"x-forwarded-for": f"203.0.113.{i}"}))
        for i in range(20)
    }
    assert buckets == {"forwarded"}


def test_login_rotating_xff_still_rate_limited(client):
    email = _email("xfflogin")
    assert client.post(
        "/auth/register", json={"email": email, "password": "password123"}
    ).status_code == 200
    codes = [
        client.post(
            "/auth/login",
            data={"username": email, "password": "wrong-password"},
            headers={"X-Forwarded-For": f"203.0.113.{i}"},
        ).status_code
        for i in range(12)
    ]
    assert 429 in codes, codes


def test_register_rotating_xff_still_rate_limited(client, monkeypatch):
    from app.config import settings

    monkeypatch.setattr(settings, "MAX_REGISTER_ATTEMPTS", 3)
    email = _email("xffreg")
    assert client.post(
        "/auth/register", json={"email": email, "password": "password123"}
    ).status_code == 200
    codes = [
        client.post(
            "/auth/register",
            json={"email": email, "password": "password123"},
            headers={"X-Real-IP": f"198.51.100.{i}"},
        ).status_code
        for i in range(6)
    ]
    assert 429 in codes, codes


def test_pairing_rotating_xff_still_rate_limited(client):
    codes = [
        client.post(
            "/pairing/redeem",
            json={"token": f"wrong-{uuid.uuid4().hex}"},
            headers={"X-Forwarded-For": f"203.0.113.{i}"},
        ).status_code
        for i in range(14)
    ]
    assert 429 in codes, codes


def test_launch_points_disable_proxy_headers():
    root = pathlib.Path(__file__).resolve().parents[2]
    lan = (root / "backend/app/lan/manager.py").read_text()
    sidecar = (root / "packaging/backend/nexus_backend.py").read_text()
    makefile = (root / "Makefile").read_text()
    assert "proxy_headers=False" in lan
    assert "proxy_headers=False" in sidecar
    assert makefile.count("--no-proxy-headers") >= 3


def test_archived_chat_send_with_real_thread_409(client):
    email = _email("frozenchat")
    client.post("/auth/register", json={"email": email, "password": "password123"})
    login = client.post(
        "/auth/login", data={"username": email, "password": "password123"}
    )
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
    cid = client.post(
        "/companies", json={"name": f"FrozenChat {time.time_ns()}"}, headers=headers
    ).json()["id"]
    eid = client.post(
        f"/employees?company_id={cid}",
        json={"name": "Emp", "role": "Dev"},
        headers=headers,
    ).json()["id"]
    thread_id = client.get(
        f"/chat/threads/{eid}?company_id={cid}", headers=headers
    ).json()["id"]
    assert client.post(f"/companies/{cid}/archive", headers=headers).status_code == 200
    # With and without the company_id query param: the thread row
    # itself resolves to the frozen company.
    for suffix in (f"?company_id={cid}", ""):
        r = client.post(
            f"/chat/threads/{thread_id}/messages{suffix}",
            json={"content": "hi"},
            headers=headers,
        )
        assert r.status_code == 409, r.text
    # Unarchive restores writes (chat then fails only for no provider,
    # or succeeds — never 409).
    assert client.patch(
        f"/companies/{cid}", json={"status": "active"}, headers=headers
    ).status_code == 200
    r = client.post(
        f"/chat/threads/{thread_id}/messages?company_id={cid}",
        json={"content": "hi"},
        headers=headers,
    )
    assert r.status_code != 409, r.text
