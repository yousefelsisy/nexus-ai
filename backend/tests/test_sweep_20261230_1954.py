"""Regressions from the 2026-12-30 19:54 real-use backend sweep.

- Login, backup export and every other API response carried no
  Cache-Control header at all, so a browser or LAN proxy could
  heuristically cache token-bearing and backup responses. API
  responses now default to ``Cache-Control: no-store`` (routes with
  their own policy, e.g. visual-memory images, keep it).
- A short OpenAI-style key (``sk-`` + 26 chars) was accepted into
  company memory: the ``sk-`` rule required 32+ chars after the
  prefix and the whole token was under the generic 32-char
  long-token rule. The prefix rule now needs 20+ chars and a word
  boundary, so words ending in "sk-" do not false-positive.
"""

import time

from app.memory.service import contains_secret


def _auth(client):
    email = f"sweep1954_{time.time_ns()}@example.com"
    r = client.post(
        "/auth/register", json={"email": email, "password": "password123"}
    )
    assert r.status_code in (200, 201), r.text
    assert "no-store" in r.headers.get("cache-control", "")
    login = client.post(
        "/auth/login", data={"username": email, "password": "password123"}
    )
    assert login.status_code == 200, login.text
    assert "no-store" in login.headers.get("cache-control", "")
    return {"Authorization": f"Bearer {login.json()['access_token']}"}


def test_api_responses_default_to_no_store(client):
    headers = _auth(client)
    me = client.get("/auth/me", headers=headers)
    assert me.status_code == 200
    assert "no-store" in me.headers.get("cache-control", "")
    companies = client.get("/companies", headers=headers)
    assert companies.status_code == 200
    assert "no-store" in companies.headers.get("cache-control", "")
    health = client.get("/health")
    assert health.status_code == 200
    assert "no-store" in health.headers.get("cache-control", "")


def test_short_sk_key_is_a_secret():
    assert contains_secret("the key is sk-" + "1234567890abcdefghij1954")
    assert contains_secret("sk-" + "a" * 20)
    # Words ending in "sk-" are not keys.
    assert not contains_secret("task-" + "a" * 24 + " is scheduled")
    assert not contains_secret("ask-" + "b" * 24 + " about the roadmap")
