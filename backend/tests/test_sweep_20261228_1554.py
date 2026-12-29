"""Regressions from the 2026-12-28 15:54 real-use backend sweep.

1. Two concurrent meeting runs both returned 200 and each called every
   participant's provider (double spend, last transcript wins). The run
   must be claimed atomically; the loser gets a conflict. Sequential
   re-runs of a completed meeting stay allowed.
2. Display names accepted NUL/control and bidi-override characters
   (e.g. a company named "Bad\\x00Name" or with U+202E), which render
   spoofed in lists/exports. They are now rejected on create/rename
   for companies, departments, employees (name+role) and providers,
   while Arabic and emoji ZWJ names stay valid.
"""

import asyncio
from unittest.mock import patch

import httpx

from app.adapters.openai import ChatCompletion
from app.main import app


def _register(client, email):
    client.post("/auth/register", json={"email": email, "password": "password123"})
    r = client.post("/auth/login", data={"username": email, "password": "password123"})
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def test_concurrent_meeting_run_exactly_one_wins(client):
    h = _register(client, "meeting_race@example.com")
    cid = client.post("/companies", json={"name": "MeetCo"}, headers=h).json()["id"]
    pid = client.post(
        "/providers",
        json={"name": "P", "base_url": "http://localhost:9", "secret": "k"},
        headers=h,
    ).json()["id"]
    eid = client.post(
        f"/employees?company_id={cid}",
        json={"name": "E", "role": "A", "provider_connection_id": pid, "provider_model_id": "gpt-4"},
        headers=h,
    ).json()["id"]
    mid = client.post(
        f"/companies/{cid}/meetings",
        json={"title": "Sync", "agenda": "x", "participant_ids": [eid]},
        headers=h,
    ).json()["id"]

    calls = {"n": 0}

    async def counting_completion(self, *args, **kwargs):
        calls["n"] += 1
        await asyncio.sleep(0.3)
        return ChatCompletion(
            id="chatcmpl-test",
            object="chat.completion",
            created=1234567890,
            model="gpt-4",
            choices=[{"message": {"content": "Opinion"}}],
        )

    async def run_twice():
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://127.0.0.1") as ac:
            return await asyncio.gather(
                *(
                    ac.post(f"/companies/{cid}/meetings/{mid}/run", json={}, headers=h)
                    for _ in range(2)
                )
            )

    with patch("app.adapters.openai.OpenAIAdapter.chat_completion", counting_completion):
        results = asyncio.run(run_twice())
        assert sorted(r.status_code for r in results) == [200, 409], [r.text for r in results]
        assert calls["n"] == 1  # one participant, one provider call total

        meeting = client.get(f"/companies/{cid}/meetings/{mid}", headers=h).json()
        assert meeting["status"] == "completed"
        assert len(meeting["transcript"]) == 1

        # Sequential re-run of the completed meeting is still allowed.
        r = client.post(f"/companies/{cid}/meetings/{mid}/run", json={}, headers=h)
        assert r.status_code == 200, r.text
        assert calls["n"] == 2


def test_control_and_bidi_chars_rejected_in_names(client):
    h = _register(client, "name_chars@example.com")
    for bad in ("Bad\x00Name", "Line\nBreak", "Safe\u202etxt.exe", "Tab\tName"):
        r = client.post("/companies", json={"name": bad}, headers=h)
        assert r.status_code == 422, (bad, r.text)

    cid = client.post("/companies", json={"name": "شركة 👨‍👩‍👧‍👦"}, headers=h).json()["id"]
    assert client.patch(
        f"/companies/{cid}", json={"name": "Bad\x07Name"}, headers=h
    ).status_code == 422
    assert client.post(
        f"/org/departments?company_id={cid}", json={"name": "Dept\x00"}, headers=h
    ).status_code == 422
    assert client.post(
        f"/employees?company_id={cid}", json={"name": "Emp\u2066x", "role": "Dev"}, headers=h
    ).status_code == 422
    assert client.post(
        f"/employees?company_id={cid}", json={"name": "Emp", "role": "Dev\x1b[31m"}, headers=h
    ).status_code == 422
    pid = client.post(
        "/providers", json={"name": "Prov", "base_url": "https://api.example.com/v1"}, headers=h
    ).json()["id"]
    assert client.patch(
        f"/providers/{pid}", json={"name": "Prov\x00"}, headers=h
    ).status_code == 422
    assert client.patch(
        f"/providers/{pid}", json={"name": "  Renamed  "}, headers=h
    ).json()["name"] == "Renamed"
