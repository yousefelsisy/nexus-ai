"""Regressions from the 2026-12-28 19:54 real-use backend sweep.

1. Concurrent meeting approve-actions each created a full duplicate
   set of tasks (4 calls -> 4x tasks): the status check was not an
   atomic claim. Exactly one caller now creates the tasks; losers
   return the winner's task ids (documented idempotency).
2. Names made only of invisible format characters (zero-width
   space/joiner, word joiner, BOM, soft hyphen) were accepted and
   rendered as blank, indistinguishable rows. They are rejected;
   emoji ZWJ / Arabic names stay valid.
3. A provider returning megabytes of completion text had it stored
   verbatim as the task result / chat message and re-served on
   every list call. Provider responses and extracted text are
   capped in the adapter (max_tokens is 4000, far below the caps).
4. An invalid onboarding status was silently accepted (200) for
   terminal/legacy accounts while fresh accounts got a 422.
"""

import asyncio

import httpx

from app.adapters.openai import MAX_COMPLETION_TEXT_CHARS, ChatCompletion, OpenAIAdapter
from app.main import app


def _register(client, email):
    r = client.post("/auth/register", json={"email": email, "password": "password123"})
    assert r.status_code in (200, 201), r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def test_concurrent_approve_actions_creates_one_task_set(client):
    h = _register(client, "approve_actions_race@example.com")
    cid = client.post("/companies", json={"name": "MeetCo"}, headers=h).json()["id"]
    eid = client.post(
        f"/employees?company_id={cid}", json={"name": "E", "role": "A"}, headers=h
    ).json()["id"]
    mid = client.post(
        f"/companies/{cid}/meetings",
        json={"title": "Sync", "agenda": "x", "participant_ids": [eid]},
        headers=h,
    ).json()["id"]
    assert client.post(f"/companies/{cid}/meetings/{mid}/run", json={}, headers=h).status_code == 200

    async def approve_four_times():
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://127.0.0.1") as ac:
            return await asyncio.gather(
                *(
                    ac.post(f"/companies/{cid}/meetings/{mid}/approve-actions", json={}, headers=h)
                    for _ in range(4)
                )
            )

    results = asyncio.run(approve_four_times())
    assert [r.status_code for r in results] == [200] * 4, [r.text for r in results]
    task_id_sets = {tuple(sorted(r.json()["task_ids"])) for r in results}
    assert len(task_id_sets) == 1, task_id_sets
    tasks = client.get(f"/tasks?company_id={cid}", headers=h).json()
    meeting_tasks = [t for t in tasks if t["title"].startswith("[Sync]")]
    assert len(meeting_tasks) == 1, [t["title"] for t in tasks]


def test_invisible_only_names_rejected(client):
    h = _register(client, "invisible_names@example.com")
    for bad in ("\u200b", "\u200c", "\u2060", "\ufeff", "\u00ad", "\u200b "):
        r = client.post("/companies", json={"name": bad}, headers=h)
        assert r.status_code == 422, (repr(bad), r.text)
    # Visible names with ZWJ (emoji family) and Arabic stay valid.
    r = client.post("/companies", json={"name": "👨‍👩‍👧 شركة"}, headers=h)
    assert r.status_code in (200, 201), r.text


def test_provider_completion_text_capped():
    adapter = OpenAIAdapter.__new__(OpenAIAdapter)

    completion = ChatCompletion(
        id="x", object="chat.completion", created=0, model="m",
        choices=[{"message": {"content": "y" * (MAX_COMPLETION_TEXT_CHARS + 5000)}}],
    )
    text = adapter.extract_text_from_completion(completion)
    assert len(text) == MAX_COMPLETION_TEXT_CHARS


def test_onboarding_invalid_status_rejected_for_terminal_account(client):
    h = _register(client, "onboarding_bogus@example.com")
    assert client.patch(
        "/auth/me/onboarding", json={"status": "completed"}, headers=h
    ).status_code == 200
    # Terminal account: invalid status must still be a 422, not a
    # silent 200 from the sticky-terminal early return.
    assert client.patch(
        "/auth/me/onboarding", json={"status": "bogus"}, headers=h
    ).status_code == 422
