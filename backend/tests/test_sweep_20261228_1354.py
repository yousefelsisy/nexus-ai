"""Regression: concurrent approve/reject decisions must have one winner.

Found live 2026-12-28 13:54 sweep: 4 parallel approves + 4 parallel
rejects on one approval ALL returned 200 (read-check-then-write race);
in one round the approval ended "rejected" yet the task ran to
completion, and provider calls duplicated up to 3x. Same pattern in
proposal decide (double execute) and hiring reject vs approve.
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


def _gather(calls):
    async def run():
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://127.0.0.1") as ac:
            return await asyncio.gather(*(fn(ac) for fn in calls))

    return asyncio.run(run())


def test_concurrent_approve_reject_exactly_one_wins(client):
    h = _register(client, "decision_race@example.com")
    cid = client.post("/companies", json={"name": "RaceCo"}, headers=h).json()["id"]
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
    tid = client.post(
        f"/tasks?company_id={cid}",
        json={"title": "T", "prompt": "hi", "employee_id": eid, "requires_approval": True},
        headers=h,
    ).json()["id"]
    aid = client.post(f"/tasks/{tid}/run?company_id={cid}", headers=h).json()["approval_request_id"]

    calls = {"n": 0}

    async def counting_completion(self, *args, **kwargs):
        calls["n"] += 1
        await asyncio.sleep(0.2)
        return ChatCompletion(
            id="chatcmpl-test",
            object="chat.completion",
            created=1234567890,
            model="gpt-4",
            choices=[{"message": {"content": "Result"}}],
        )

    def decide(decision):
        async def fn(ac):
            r = await ac.post(
                f"/approvals/{aid}/{decision}?company_id={cid}", json={}, headers=h
            )
            return decision, r.status_code

        return fn

    with patch("app.adapters.openai.OpenAIAdapter.chat_completion", counting_completion):
        results = _gather([decide("approve" if i % 2 == 0 else "reject") for i in range(8)])

    winners = [d for d, code in results if code == 200]
    assert len(winners) == 1, results
    assert all(code == 404 for _, code in results if code != 200), results
    approval = client.get(f"/approvals/{aid}?company_id={cid}", headers=h).json()
    task = client.get(f"/tasks/{tid}?company_id={cid}", headers=h).json()
    if winners[0] == "reject":
        assert approval["status"] == "rejected"
        assert task["status"] == "cancelled"
        assert calls["n"] == 0
    else:
        assert approval["status"] == "approved"
        assert calls["n"] == 1


def test_concurrent_hiring_approve_reject_exactly_one_wins(client):
    h = _register(client, "hiring_race@example.com")
    cid = client.post("/companies", json={"name": "HireCo"}, headers=h).json()["id"]
    hrid = client.post(
        f"/hiring/requests?company_id={cid}",
        json={"title": "Designer", "role_needed": "Designer"},
        headers=h,
    ).json()["id"]
    client.post(
        f"/hiring/requests/{hrid}/propose?company_id={cid}",
        json={"proposed_name": "Dana", "proposed_system_prompt": "You design."},
        headers=h,
    )
    before = len(client.get(f"/employees?company_id={cid}", headers=h).json())

    def decide(decision):
        async def fn(ac):
            r = await ac.post(f"/hiring/requests/{hrid}/{decision}?company_id={cid}", json={}, headers=h)
            return decision, r.status_code

        return fn

    results = _gather([decide("approve" if i % 2 == 0 else "reject") for i in range(8)])
    winners = [d for d, code in results if code == 200]
    assert len(winners) == 1, results
    after = len(client.get(f"/employees?company_id={cid}", headers=h).json())
    req = client.get(f"/hiring/requests/{hrid}?company_id={cid}", headers=h).json()
    if winners[0] == "approve":
        assert req["status"] == "hired"
        assert after == before + 1
    else:
        assert req["status"] == "rejected"
        assert after == before


def test_concurrent_proposal_approve_reject_exactly_one_wins(client):
    h = _register(client, "proposal_race@example.com")
    cid = client.post("/companies", json={"name": "PropCo"}, headers=h).json()["id"]
    pid = client.post(
        "/providers",
        json={"name": "P", "base_url": "http://localhost:9", "secret": "k"},
        headers=h,
    ).json()["id"]

    def employee(name, rank, manager_id=None):
        body = {
            "name": name,
            "role": "A",
            "rank": rank,
            "provider_connection_id": pid,
            "provider_model_id": "gpt-4",
        }
        if manager_id:
            body["manager_id"] = manager_id
        return client.post(f"/employees?company_id={cid}", json=body, headers=h).json()["id"]

    ceo = employee("CEO", "ceo")
    mgr = employee("Mgr", "team_lead", ceo)
    actor = employee("Actor", "member", mgr)
    action = client.post(
        f"/actions?company_id={cid}",
        json={
            "employee_id": actor,
            "action": "create_department",
            "payload": {"dept_data": {"name": "Race Dept"}},
        },
        headers=h,
    ).json()
    prop_id = action["proposal_id"]
    assert prop_id

    def decide(decision):
        async def fn(ac):
            r = await ac.post(
                f"/actions/proposals/{prop_id}/decide?company_id={cid}",
                json={"decision": decision},
                headers=h,
            )
            return decision, r.status_code

        return fn

    results = _gather([decide("approve" if i % 2 == 0 else "reject") for i in range(8)])
    winners = [d for d, code in results if code == 200]
    assert len(winners) == 1, results
    depts = client.get(f"/org/departments?company_id={cid}", headers=h).json()
    race_depts = [d for d in depts if d["name"] == "Race Dept"]
    assert len(race_depts) == (1 if winners[0] == "approve" else 0)
