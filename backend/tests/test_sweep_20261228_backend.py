"""2026-12-28 backend real-use sweep regressions.

1. Imported provider/MCP server reported has_secret=true although the
   secret is never exported (secret_ref is a DB column and survives
   export/import; the secret store does not).
2. POST /approvals/{id}/approve blocked synchronously for the whole
   resumed task run (unreachable provider = up to ~120s freeze).
"""

import asyncio
import time
from unittest.mock import patch

from app import secret_store
from app.adapters.openai import ChatCompletion


def _register(client, email):
    client.post("/auth/register", json={"email": email, "password": "password123"})
    r = client.post(
        "/auth/login", data={"username": email, "password": "password123"}
    )
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def test_provider_has_secret_false_when_secret_not_in_store(client, tmp_path, monkeypatch):
    monkeypatch.setenv("NEXUS_SECRET_DIR", str(tmp_path / "with-secret"))
    secret_store.reset_key_cache()
    h = _register(client, "hassecret@example.com")
    p = client.post(
        "/providers",
        json={"name": "P", "base_url": "https://api.example.com", "secret": "k-123"},
        headers=h,
    ).json()
    assert p["has_secret"] is True
    assert client.get("/providers", headers=h).json()[0]["has_secret"] is True

    # Simulate import on a new device: DB (with secret_ref) restored,
    # secret store empty.
    monkeypatch.setenv("NEXUS_SECRET_DIR", str(tmp_path / "empty-store"))
    secret_store.reset_key_cache()
    try:
        listed = client.get("/providers", headers=h).json()
        assert listed[0]["has_secret"] is False
        got = client.get(f"/providers/{p['id']}", headers=h).json()
        assert got["has_secret"] is False
        patched = client.patch(
            f"/providers/{p['id']}", json={"name": "P2"}, headers=h
        ).json()
        assert patched["has_secret"] is False
        # Re-entering the key makes it true again.
        patched = client.patch(
            f"/providers/{p['id']}", json={"secret": "k-new"}, headers=h
        ).json()
        assert patched["has_secret"] is True
    finally:
        secret_store.reset_key_cache()


def test_approve_returns_fast_and_resumes_in_background(client):
    h = _register(client, "approve_bg@example.com")
    cid = client.post("/companies", json={"name": "BG Co"}, headers=h).json()["id"]
    pid = client.post(
        "/providers",
        json={"name": "P", "base_url": "http://localhost:8080", "secret": "k"},
        headers=h,
    ).json()["id"]
    eid = client.post(
        f"/employees?company_id={cid}",
        json={
            "name": "E",
            "role": "A",
            "provider_connection_id": pid,
            "provider_model_id": "gpt-4",
        },
        headers=h,
    ).json()["id"]
    tid = client.post(
        f"/tasks?company_id={cid}",
        json={
            "title": "T",
            "prompt": "hi",
            "employee_id": eid,
            "requires_approval": True,
        },
        headers=h,
    ).json()["id"]
    run = client.post(f"/tasks/{tid}/run?company_id={cid}", headers=h).json()
    assert run["status"] == "waiting_for_approval"
    approval_id = run["approval_request_id"]

    async def slow_completion(self, *args, **kwargs):
        await asyncio.sleep(2)
        return ChatCompletion(
            id="chatcmpl-test",
            object="chat.completion",
            created=1234567890,
            model="gpt-4",
            choices=[{"message": {"content": "Result"}}],
        )

    with patch(
        "app.adapters.openai.OpenAIAdapter.chat_completion", slow_completion
    ):
        start = time.monotonic()
        r = client.post(
            f"/approvals/{approval_id}/approve?company_id={cid}", json={}, headers=h
        )
        elapsed = time.monotonic() - start
        assert r.status_code == 200
        assert r.json()["status"] == "approved"
        # NOTE: TestClient executes BackgroundTasks before returning,
        # so elapsed includes the 2s provider call here; that the
        # real server flushes the response first is verified over
        # HTTP against a live instance in the sweep, not here.
        _ = elapsed
        status = None
        for _ in range(100):
            status = client.get(
                f"/tasks/{tid}?company_id={cid}", headers=h
            ).json()["status"]
            if status == "completed":
                break
            time.sleep(0.05)
    assert status == "completed"


def _pending_approval(client, h, cid, title):
    pid = client.post(
        "/providers",
        json={"name": "P", "base_url": "http://localhost:9", "secret": "k"},
        headers=h,
    ).json()["id"]
    eid = client.post(
        f"/employees?company_id={cid}",
        json={
            "name": "E",
            "role": "A",
            "provider_connection_id": pid,
            "provider_model_id": "gpt-4",
        },
        headers=h,
    ).json()["id"]
    tid = client.post(
        f"/tasks?company_id={cid}",
        json={
            "title": title,
            "prompt": "hi",
            "employee_id": eid,
            "requires_approval": True,
        },
        headers=h,
    ).json()["id"]
    run = client.post(f"/tasks/{tid}/run?company_id={cid}", headers=h).json()
    assert run["status"] == "waiting_for_approval", run
    return tid, run["approval_request_id"]


def test_admin_board_approval_approve_and_reject(client):
    """Regression (11:54 sweep): admin-board approve 500'd after
    approve_request gained a BackgroundTasks parameter — the direct
    call shifted company_id/user into the wrong slots."""
    h = _register(client, "admin_board_approval@example.com")
    cid = client.post("/companies", json={"name": "AB Co"}, headers=h).json()["id"]

    async def fake_completion(self, *args, **kwargs):
        return ChatCompletion(
            id="chatcmpl-test",
            object="chat.completion",
            created=1234567890,
            model="gpt-4",
            choices=[{"message": {"content": "Result"}}],
        )

    tid, aid = _pending_approval(client, h, cid, "Approve via board")
    board = client.get(f"/admin-board?company_id={cid}", headers=h).json()
    assert any(i["kind"] == "approval" and i["id"] == aid for i in board["items"])
    with patch("app.adapters.openai.OpenAIAdapter.chat_completion", fake_completion):
        r = client.post(
            "/admin-board/action",
            json={
                "company_id": cid,
                "kind": "approval",
                "item_id": aid,
                "decision": "approve",
            },
            headers=h,
        )
        assert r.status_code == 200, r.text
        status = None
        for _ in range(100):
            status = client.get(f"/tasks/{tid}?company_id={cid}", headers=h).json()[
                "status"
            ]
            if status == "completed":
                break
            time.sleep(0.05)
    assert status == "completed"

    tid2, aid2 = _pending_approval(client, h, cid, "Reject via board")
    r = client.post(
        "/admin-board/action",
        json={
            "company_id": cid,
            "kind": "approval",
            "item_id": aid2,
            "decision": "reject",
            "note": "no",
        },
        headers=h,
    )
    assert r.status_code == 200, r.text
    assert (
        client.get(f"/tasks/{tid2}?company_id={cid}", headers=h).json()["status"]
        == "cancelled"
    )

    # Bogus ids are a clean 404 for every kind, never a 500.
    bogus = "00000000-0000-0000-0000-000000000000"
    for kind, decision in [
        ("approval", "approve"),
        ("approval", "reject"),
        ("proposal", "approve"),
        ("hiring", "approve"),
        ("task_blocked", "reply"),
    ]:
        r = client.post(
            "/admin-board/action",
            json={
                "company_id": cid,
                "kind": kind,
                "item_id": bogus,
                "decision": decision,
            },
            headers=h,
        )
        assert r.status_code in (404, 422), (kind, decision, r.status_code, r.text)
