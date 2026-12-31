"""Regressions from the 2026-12-29 19:54 real-use backend sweep.

1. Deeply nested JSON bodies 500'd: the lone-surrogate middleware
   scanned recursively (RecursionError at ~500 levels) and
   ``json.loads`` itself raises RecursionError past ~1000 levels,
   which escaped as a connection reset. The scan is now iterative,
   nesting past 100 levels is a clean 422, and the guard recognizes
   the same content types FastAPI parses (``+json`` suffix, any
   casing) so it cannot be bypassed with e.g.
   ``application/vnd.api+json``.
2. Provider completions with malformed/empty content silently
   "completed" tasks with an empty result, a choice without a
   ``message`` leaked a Python internal error ("cannot access local
   variable 'tool_calls'"), and chat stored blank employee messages.
   Empty completions now fail cleanly; content-parts are extracted.
"""

import time
from types import SimpleNamespace

SUR = b"\\ud800"


def _setup(client):
    email = f"sweep1954_{time.time_ns()}@example.com"
    client.post("/auth/register", json={"email": email, "password": "password123"})
    login = client.post("/auth/login", data={"username": email, "password": "password123"})
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
    cid = client.post("/companies", json={"name": "Sweep1954 Co"}, headers=headers).json()["id"]
    return headers, cid


def test_deeply_nested_dict_json_422_not_500(client):
    headers, _cid = _setup(client)
    body = b'{"name": ' + b'{"a":' * 500 + b"1" + b"}" * 500 + b"}"
    r = client.post(
        "/companies", content=body, headers={**headers, "Content-Type": "application/json"}
    )
    assert r.status_code == 422, r.text


def test_deeply_nested_list_json_422_not_500(client):
    headers, _cid = _setup(client)
    body = b'{"name": ' + b"[" * 2000 + b"]" * 2000 + b"}"
    r = client.post(
        "/companies", content=body, headers={**headers, "Content-Type": "application/json"}
    )
    assert r.status_code == 422, r.text


def test_moderately_nested_json_still_accepted(client):
    headers, cid = _setup(client)
    nested = current = {}
    for _ in range(20):
        current["a"] = {}
        current = current["a"]
    # Simulation options refuse unknown keys since cycle hunt
    # 2026-12-30 23:54, so nest inside the still free-form agent
    # action payload instead (no permission -> proposal created).
    employee_id = client.post(
        f"/employees?company_id={cid}",
        json={"name": "Nested", "role": "dev"},
        headers=headers,
    ).json()["id"]
    r = client.post(
        f"/actions?company_id={cid}",
        json={
            "employee_id": employee_id,
            "action": "manage_skills",
            "payload": nested,
        },
        headers=headers,
    )
    assert r.status_code in (200, 201), r.text


def test_surrogate_guard_covers_json_content_type_variants(client):
    headers, _cid = _setup(client)
    for ct in ("application/vnd.api+json", "Application/JSON", "application/json; charset=utf-8"):
        r = client.post(
            "/companies",
            content=b'{"name":"a' + SUR + b'b"}',
            headers={**headers, "Content-Type": ct},
        )
        assert r.status_code == 422, (ct, r.text)


def _employee_with_fake_provider(client, monkeypatch, choices):
    from app.adapters.openai import OpenAIAdapter

    holder = choices if isinstance(choices, dict) else {"choices": choices}

    async def fake_chat(self, *args, **kwargs):
        return SimpleNamespace(content="", choices=holder["choices"], usage={})

    monkeypatch.setattr(OpenAIAdapter, "chat_completion", fake_chat)
    monkeypatch.setattr(OpenAIAdapter, "chat_completion_messages", fake_chat)
    headers, cid = _setup(client)
    prov = client.post(
        "/providers",
        json={"name": "Fake", "base_url": "http://127.0.0.1:11434"},
        headers=headers,
    ).json()
    eid = client.post(
        f"/employees?company_id={cid}",
        json={
            "name": "Bot",
            "role": "Assistant",
            "provider_connection_id": prov["id"],
            "provider_model_id": "fake-model",
        },
        headers=headers,
    ).json()["id"]
    return headers, cid, eid


def _run_task(client, headers, cid, eid):
    tid = client.post(
        f"/tasks?company_id={cid}",
        json={"title": "T", "prompt": "hi", "employee_id": eid},
        headers=headers,
    ).json()["id"]
    client.post(f"/tasks/{tid}/run?company_id={cid}", headers=headers)
    return client.get(f"/tasks/{tid}?company_id={cid}", headers=headers).json()


def test_task_empty_content_completion_fails_cleanly(client, monkeypatch):
    holder = {"choices": []}
    headers, cid, eid = _employee_with_fake_provider(client, monkeypatch, holder)
    for choices in (
        [{"message": {"role": "assistant", "content": None}}],
        [{"message": {"role": "assistant", "content": 42}}],
        [{"message": {"role": "assistant", "content": {"text": "x"}}}],
        [{"finish_reason": "stop"}],  # no message at all
        [{"message": "not-a-dict"}],
    ):
        holder["choices"] = choices
        task = _run_task(client, headers, cid, eid)
        assert task["status"] == "failed", (choices, task)
        assert "empty content" in (task.get("error") or ""), (choices, task)
        assert "local variable" not in (task.get("error") or "")


def test_task_content_parts_completion_extracted(client, monkeypatch):
    choices = [
        {
            "message": {
                "role": "assistant",
                "content": [{"type": "text", "text": "hi "}, {"type": "text", "text": "parts"}],
            }
        }
    ]
    headers, cid, eid = _employee_with_fake_provider(client, monkeypatch, choices)
    task = _run_task(client, headers, cid, eid)
    assert task["status"] == "completed", task
    assert task["result_text"] == "hi parts"


def test_chat_content_parts_and_empty_completion(client, monkeypatch):
    choices = [
        {"message": {"role": "assistant", "content": [{"type": "text", "text": "chat parts"}]}}
    ]
    headers, cid, eid = _employee_with_fake_provider(client, monkeypatch, choices)
    thid = client.get(f"/chat/threads/{eid}?company_id={cid}", headers=headers).json()["id"]
    r = client.post(
        f"/chat/threads/{thid}/messages?company_id={cid}",
        json={"content": "hello"},
        headers=headers,
    )
    assert r.status_code in (200, 201), r.text
    assert r.json()["content"] == "chat parts"

    from app.adapters.openai import OpenAIAdapter

    async def empty_chat(self, *args, **kwargs):
        return SimpleNamespace(
            content="",
            choices=[{"message": {"role": "assistant", "content": None}}],
            usage={},
        )

    monkeypatch.setattr(OpenAIAdapter, "chat_completion", empty_chat)
    monkeypatch.setattr(OpenAIAdapter, "chat_completion_messages", empty_chat)
    r = client.post(
        f"/chat/threads/{thid}/messages?company_id={cid}",
        json={"content": "hello"},
        headers=headers,
    )
    assert r.status_code in (200, 201), r.text
    # Failure apology, not a blank employee message.
    assert r.json()["content"].strip(), r.text
    assert r.json()["role"] == "system"
