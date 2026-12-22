"""Regression tests for the 2026-12-22 audit fixes.

- /health reports the real app version (was hardcoded 0.1.0).
- Keyless local providers (e.g. Ollama, no API secret) can be probed
  and used for chat, matching the task runner.
"""
import itertools
import tomllib
from pathlib import Path
from types import SimpleNamespace

from app.version import APP_VERSION

_counter = itertools.count(1)


def _auth(client):
    email = f"audit_fix_{next(_counter)}@example.com"
    r = client.post("/auth/register", json={"email": email, "password": "password123"})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def test_health_version_matches_package(client):
    pyproject = tomllib.loads(
        (Path(__file__).parent.parent / "pyproject.toml").read_text()
    )
    assert pyproject["project"]["version"] == APP_VERSION
    data = client.get("/health").json()
    assert data["version"] == APP_VERSION


def test_probe_keyless_provider(client, monkeypatch):
    from app.adapters.openai import OpenAIAdapter

    async def fake_probe(self, secret_value=None):
        assert secret_value is None
        return [SimpleNamespace(id="m1", display_name="M1",
                                provider_model_id="m1", capabilities={})]

    monkeypatch.setattr(OpenAIAdapter, "probe_models", fake_probe)
    h = _auth(client)
    prov = client.post(
        "/providers",
        json={"name": "Local Ollama", "base_url": "http://127.0.0.1:11434"},
        headers=h,
    ).json()
    r = client.post(f"/providers/{prov['id']}/probe", headers=h)
    assert r.status_code == 200, r.text
    assert r.json()[0]["id"] == "m1"


def test_chat_keyless_provider(client, monkeypatch):
    from app.adapters.openai import OpenAIAdapter

    async def fake_chat(self, messages, tools, secret_value, model):
        assert secret_value is None
        return SimpleNamespace(content="رد محلي", choices=None)

    monkeypatch.setattr(OpenAIAdapter, "chat_completion_messages", fake_chat)
    h = _auth(client)
    cid = client.post("/companies", json={"name": "Audit Co"}, headers=h).json()["id"]
    prov = client.post(
        "/providers",
        json={"name": "Local Ollama", "base_url": "http://127.0.0.1:11434"},
        headers=h,
    ).json()
    emp = client.post(
        f"/employees?company_id={cid}",
        json={"name": "Bot", "role": "Assistant",
              "provider_connection_id": prov["id"],
              "provider_model_id": "llama-local"},
        headers=h,
    ).json()
    thread = client.get(f"/chat/threads/{emp['id']}?company_id={cid}", headers=h).json()
    r = client.post(
        f"/chat/threads/{thread['id']}/messages?company_id={cid}",
        json={"content": "مرحبا"},
        headers=h,
    )
    assert r.status_code == 200, r.text
    assert r.json()["role"] == "employee"
    assert r.json()["content"] == "رد محلي"
