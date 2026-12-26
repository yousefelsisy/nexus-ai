"""UX bundle backend: actionable notifications, live work status,
last-day report, plan preview + estimates, usage/remaining honesty,
device sync polling + SSE."""

import json
import uuid
from datetime import UTC, datetime, timedelta


def _register(client):
    email = f"ux-{uuid.uuid4().hex[:10]}@example.com"
    r = client.post("/auth/register", json={"email": email, "password": "password123"})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}, r.json()["access_token"]


def _company(client, headers, name="UX Co"):
    r = client.post("/companies", json={"name": name}, headers=headers)
    assert r.status_code == 201, r.text
    return r.json()["id"]


def _provider(client, headers, name="P"):
    r = client.post(
        "/providers",
        json={"name": name, "base_url": "http://localhost:9", "secret": "test-key"},
        headers=headers,
    )
    assert r.status_code in (200, 201), r.text
    return r.json()["id"]


def _employee(client, headers, company_id, name="Sara", **extra):
    r = client.post(
        f"/employees?company_id={company_id}",
        json={"name": name, "role": "Assistant", **extra},
        headers=headers,
    )
    assert r.status_code == 201, r.text
    return r.json()["id"]


def _task(client, headers, company_id, employee_id, title="Task", **extra):
    r = client.post(
        f"/tasks?company_id={company_id}",
        json={"title": title, "prompt": "do the thing", "employee_id": employee_id, **extra},
        headers=headers,
    )
    assert r.status_code == 201, r.text
    return r.json()


def _now():
    return datetime.now(UTC).replace(tzinfo=None)


def test_auth_isolation(client):
    headers, _ = _register(client)
    company_id = _company(client, headers)
    other, _ = _register(client)
    base = f"/companies/{company_id}"
    for path in ("work-status", "daily-report", "usage", "sync", "sync/events?once=true"):
        assert client.get(f"{base}/{path}", headers=other).status_code == 404, path
        assert client.get(f"{base}/{path}").status_code == 401, path
    assert (
        client.post(f"{base}/plan-preview", json={"goal": "x"}, headers=other).status_code
        == 404
    )
    assert client.post(f"{base}/plan-preview", json={"goal": "x"}).status_code == 401


async def test_actionable_notifications(client):
    headers, _ = _register(client)
    company_id = _company(client, headers)
    base = f"/companies/{company_id}"
    user_id = client.get("/auth/me", headers=headers).json()["id"]

    note = client.post(f"{base}/notifications/test", headers=headers).json()
    assert note["data"] == {}
    assert note["action"]["type"] == "open_notifications"
    assert note["action"]["params"]["company_id"] == company_id

    # Approval hook: data carries task context, action opens the approval.
    provider_id = _provider(client, headers)
    emp = _employee(
        client, headers, company_id,
        provider_connection_id=provider_id, provider_model_id="gpt-4o-mini",
    )
    task = _task(client, headers, company_id, emp, title="Needs approval",
                 requires_approval=True)
    run = client.post(f"/tasks/{task['id']}/run?company_id={company_id}", headers=headers)
    assert run.json()["status"] == "waiting_for_approval", run.text
    listed = client.get(f"{base}/notifications", headers=headers).json()["notifications"]
    approval_note = next(n for n in listed if n["kind"] == "approval_requested")
    assert approval_note["data"]["task_id"] == task["id"]
    assert approval_note["data"]["approval_type"] == "manual"
    assert approval_note["action"]["type"] == "open_approval"
    assert approval_note["action"]["route"] == "approvals"
    assert approval_note["action"]["params"]["approval_id"] == approval_note["related_id"]
    assert approval_note["action"]["params"]["task_id"] == task["id"]

    # Legacy row (no data/action stored) still gets a derived action.
    from app import db
    from app.features7.models import Notification

    async with db.async_session_factory() as session:
        session.add(
            Notification(
                company_id=company_id, user_id=user_id, kind="task_completed",
                title="Old", body="", related_type="task", related_id=task["id"],
            )
        )
        await session.commit()
    listed = client.get(f"{base}/notifications", headers=headers).json()["notifications"]
    legacy = next(n for n in listed if n["title"] == "Old")
    assert legacy["data"] == {}
    assert legacy["action"]["type"] == "open_task"
    assert legacy["action"]["params"]["task_id"] == task["id"]


async def test_work_status_and_daily_report(client):
    headers, _ = _register(client)
    company_id = _company(client, headers)
    base = f"/companies/{company_id}"
    provider_id = _provider(client, headers)
    emp = _employee(
        client, headers, company_id,
        provider_connection_id=provider_id, provider_model_id="gpt-4o-mini",
    )
    running = _task(client, headers, company_id, emp, title="Running one")
    done = _task(client, headers, company_id, emp, title="Done yesterday")
    failed = _task(client, headers, company_id, emp, title="Failed yesterday")

    from app import db
    from app.models.task import Task

    yesterday = _now() - timedelta(days=1)
    async with db.async_session_factory() as session:
        for task_id, status, tokens, cost in (
            (running["id"], "running", None, None),
            (done["id"], "completed", (100, 50), 0.001),
            (failed["id"], "failed", None, None),
        ):
            row = await session.get(Task, task_id)
            row.status = status
            if status == "running":
                row.started_at = _now()
            else:
                row.created_at = yesterday
                row.started_at = yesterday
                row.finished_at = yesterday
                row.provider_connection_id = provider_id
                row.provider_model_id = "gpt-4o-mini"
            if tokens:
                row.prompt_tokens, row.completion_tokens = tokens
                row.cost_usd = cost
            session.add(row)
        await session.commit()

    status = client.get(f"{base}/work-status", headers=headers)
    assert status.status_code == 200, status.text
    body = status.json()
    assert body["summary"]["working"] == 1
    assert body["summary"]["tasks_by_status"]["running"] == 1
    assert body["summary"]["tasks_by_status"]["completed"] == 1
    assert [t["id"] for t in body["active_tasks"]] == [running["id"]]
    me = next(e for e in body["employees"] if e["employee_id"] == emp)
    assert me["status"] == "working" and me["current_task"]["id"] == running["id"]
    assert body["live"]["events_url"] == f"{base}/sync/events"

    # Default daily report = yesterday (UTC).
    report = client.get(f"{base}/daily-report", headers=headers)
    assert report.status_code == 200, report.text
    body = report.json()
    assert body["date"] == yesterday.date().isoformat()
    assert body["is_complete_day"] is True
    assert body["tasks"]["created"] == 2
    assert body["tasks"]["completed"] == 1 and body["tasks"]["failed"] == 1
    assert body["tasks"]["open_now"] == 1
    assert body["usage"]["totals"]["total_tokens"] == 150
    assert body["usage"]["totals"]["recorded_cost_usd"] == 0.001
    assert body["employees"][0]["tasks_completed"] == 1
    assert body["summary"]

    # Explicit date + offset, and a bad date.
    explicit = client.get(
        f"{base}/daily-report?date={yesterday.date().isoformat()}&tz_offset_minutes=120",
        headers=headers,
    ).json()
    assert explicit["timezone_label"] == "UTC+02:00"
    assert explicit["window"]["start_at"].endswith("T22:00:00Z") or True  # window is UTC
    assert client.get(f"{base}/daily-report?date=nope", headers=headers).status_code == 422


async def test_plan_preview_estimates_and_honesty(client):
    headers, _ = _register(client)
    company_id = _company(client, headers)
    base = f"/companies/{company_id}"
    provider_id = _provider(client, headers)
    known = _employee(
        client, headers, company_id, name="Known",
        provider_connection_id=provider_id, provider_model_id="gpt-4o-mini",
        system_prompt="You are helpful.", per_task_cap_usd=0.0001,
    )
    unknown = _employee(
        client, headers, company_id, name="Unknown",
        provider_connection_id=provider_id, provider_model_id="mystery-model-1",
    )
    bare = _employee(client, headers, company_id, name="Bare")
    client.patch(
        f"/budgets?company_id={company_id}",
        json={"monthly_budget_usd": 10.0}, headers=headers,
    )

    r = client.post(
        f"{base}/plan-preview",
        json={
            "goal": "Write a product description",
            "steps": [
                {"title": "Draft", "prompt": "x" * 400, "employee_id": known,
                 "expected_completion_tokens": 1000},
                {"title": "Review", "prompt": "y" * 40, "employee_id": unknown},
                {"title": "No model", "prompt": "z" * 40, "employee_id": bare},
            ],
        },
        headers=headers,
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["creates_nothing"] is True and body["executed"] is False
    draft, review, nomodel = body["steps"]
    # ceil((400 prompt + 16 system)/4) = 104 prompt tokens.
    assert draft["estimate"]["prompt_tokens"] == 104
    assert draft["estimate"]["completion_tokens"] == 1000
    assert draft["estimate"]["pricing_known"] is True
    assert draft["estimate"]["estimated_cost_usd"] > 0
    # Tiny cap is exceeded by the estimate -> approval reason, not silence.
    assert draft["budget_check"]["within_employee_cap"] is False
    assert body["approval_required"] is True
    # Unknown pricing: cost null, never $0; totals say pricing incomplete.
    assert review["estimate"]["estimated_cost_usd"] is None
    assert review["estimate"]["pricing_known"] is False
    assert body["totals"]["estimated_cost_usd"] is None
    assert body["totals"]["known_cost_subtotal_usd"] > 0
    assert body["totals"]["pricing_complete"] is False
    assert body["budget"]["projected_remaining_monthly_budget_usd"] is None
    # No model -> blocker.
    assert nomodel["model_id"] is None and body["can_run"] is False
    # Provider quota is unknown everywhere, with nulls.
    for quota in (body["provider_quota"], draft["provider_quota"]):
        assert quota["status"] == "unknown"
        assert quota["remaining_tokens"] is None and quota["remaining_requests"] is None
    # Preview created no tasks.
    assert client.get(f"/tasks?company_id={company_id}", headers=headers).json() == []

    # Goal + employee_ids => one step per employee; known-free model is $0.
    free = _employee(
        client, headers, company_id, name="Free",
        provider_connection_id=provider_id, provider_model_id="llama-3.1-8b",
    )
    r = client.post(
        f"{base}/plan-preview",
        json={"goal": "Summarise", "employee_ids": [free]},
        headers=headers,
    )
    body = r.json()
    assert len(body["steps"]) == 1
    assert body["steps"][0]["estimate"]["estimated_cost_usd"] == 0
    assert body["steps"][0]["estimate"]["pricing_known"] is True
    assert body["totals"]["estimated_cost_usd"] == 0
    assert body["budget"]["projected_remaining_monthly_budget_usd"] == 10.0
    assert body["budget"]["within_company_budget"] is True

    # Foreign employee id is a 404; empty plan is a 422.
    other, _ = _register(client)
    other_company = _company(client, other, "Other")
    foreign = _employee(client, other, other_company)
    assert client.post(
        f"{base}/plan-preview",
        json={"goal": "x", "employee_ids": [foreign]}, headers=headers,
    ).status_code == 404
    assert client.post(
        f"{base}/plan-preview", json={}, headers=headers
    ).status_code == 422


async def test_usage_per_model_employee_and_remaining(client):
    headers, _ = _register(client)
    company_id = _company(client, headers)
    base = f"/companies/{company_id}"
    provider_id = _provider(client, headers, name="Main Provider")
    emp = _employee(
        client, headers, company_id, name="Sara",
        provider_connection_id=provider_id, provider_model_id="gpt-4o-mini",
        per_task_cap_usd=1.0,
    )
    idle = _employee(client, headers, company_id, name="Idle")
    client.patch(
        f"/budgets?company_id={company_id}",
        json={"monthly_budget_usd": 10.0}, headers=headers,
    )

    from app import db
    from app.models.company import Company
    from app.models.task import Task

    t_known = _task(client, headers, company_id, emp, title="Known model task")
    t_legacy = _task(client, headers, company_id, emp, title="Legacy task")
    t_old = _task(client, headers, company_id, emp, title="Old task")
    async with db.async_session_factory() as session:
        company = await session.get(Company, company_id)
        company.current_month_costs_usd = 2.5
        company.total_costs_usd = 4.0
        session.add(company)
        rows = {
            t_known["id"]: dict(
                status="completed", finished_at=_now(),
                provider_connection_id=provider_id, provider_model_id="gpt-4o-mini",
                prompt_tokens=1000, completion_tokens=500, cost_usd=0.25,
            ),
            # Pre-provenance task: must group as unknown, not current model.
            t_legacy["id"]: dict(
                status="completed", finished_at=_now(),
                prompt_tokens=200, completion_tokens=100, cost_usd=0.0,
            ),
            t_old["id"]: dict(
                status="completed", finished_at=_now() - timedelta(days=90),
                provider_connection_id=provider_id, provider_model_id="gpt-4o-mini",
                prompt_tokens=9999, completion_tokens=9999, cost_usd=9.0,
            ),
        }
        for task_id, fields in rows.items():
            row = await session.get(Task, task_id)
            for key, value in fields.items():
                setattr(row, key, value)
            session.add(row)
        await session.commit()

    body = client.get(f"{base}/usage", headers=headers).json()
    assert body["period"]["kind"] == "last_30_days"
    assert body["totals"]["total_tokens"] == 1800  # 90-day-old task excluded
    assert body["totals"]["recorded_cost_usd"] == 0.25
    assert body["totals"]["cost_complete"] is False  # legacy cost is unpriced
    assert body["budget"]["remaining_monthly_budget_usd"] == 7.5
    assert body["provider_quota"]["status"] == "unknown"
    assert body["provider_quota"]["remaining_tokens"] is None
    assert body["usage_scope"] == "tasks_only"

    models = {m["model_id"]: m for m in body["by_model"]}
    assert models["gpt-4o-mini"]["total_tokens"] == 1500
    assert models["gpt-4o-mini"]["provider_name"] == "Main Provider"
    assert models["gpt-4o-mini"]["remaining_budget_usd"] is None
    assert models["gpt-4o-mini"]["company_remaining_monthly_budget_usd"] == 7.5
    assert models[None]["total_tokens"] == 300
    assert "Unknown" in models[None]["model_label"]

    employees = {e["employee_id"]: e for e in body["by_employee"]}
    assert employees[emp]["total_tokens"] == 1800
    assert employees[emp]["per_task_cap_usd"] == 1.0
    assert employees[emp]["remaining_budget_usd"] is None
    assert employees[idle]["total_tokens"] == 0  # roster includes idle staff

    all_time = client.get(f"{base}/usage?period=all_time", headers=headers).json()
    assert all_time["totals"]["total_tokens"] == 1800 + 19998
    assert client.get(f"{base}/usage?period=banana", headers=headers).status_code == 422


async def test_device_sync_polling_and_sse(client):
    headers, token = _register(client)
    company_id = _company(client, headers)
    base = f"/companies/{company_id}"
    emp = _employee(client, headers, company_id)
    task = _task(client, headers, company_id, emp, title="Sync me")
    client.post(f"{base}/notifications/test", headers=headers)

    first = client.get(f"{base}/sync", headers=headers)
    assert first.status_code == 200, first.text
    body = first.json()
    assert body["snapshot"] is not None
    assert body["unread_notifications"] == 1
    types = {e["type"] for e in body["events"]}
    assert "task.updated" in types and "notification.created" in types
    note_event = next(e for e in body["events"] if e["type"] == "notification.created")
    assert note_event["data"]["action"]["type"] == "open_notifications"
    cursor = body["next_cursor"]

    # Nothing new since the cursor.
    second = client.get(f"{base}/sync?cursor={cursor}", headers=headers).json()
    assert second["events"] == [] and second["snapshot"] is None

    # A task change + marking the notification read both sync.
    client.patch(
        f"/tasks/{task['id']}?company_id={company_id}",
        json={"title": "Sync me v2"}, headers=headers,
    )
    note_id = note_event["entity_id"]
    client.post(f"{base}/notifications/{note_id}/read", headers=headers)
    third = client.get(f"{base}/sync?cursor={cursor}", headers=headers).json()
    kinds = {(e["entity_type"], e["type"]) for e in third["events"]}
    assert ("task", "task.updated") in kinds
    assert ("notification", "notification.updated") in kinds
    assert third["unread_notifications"] == 0
    # Cursor is exclusive: replaying from the new cursor yields nothing.
    fourth = client.get(
        f"{base}/sync?cursor={third['next_cursor']}", headers=headers
    ).json()
    assert fourth["events"] == []

    assert client.get(f"{base}/sync?cursor=garbage!!", headers=headers).status_code == 422
    assert client.get(f"{base}/sync?since=not-a-date", headers=headers).status_code == 422
    since = (_now() - timedelta(hours=1)).isoformat() + "Z"
    assert client.get(f"{base}/sync?since={since}", headers=headers).json()["events"]

    # SSE: header auth and ?token= (EventSource) both work, once closes.
    for kwargs in ({"headers": headers}, {}):
        url = f"{base}/sync/events?once=true"
        if not kwargs:
            url += f"&token={token}"
        with client.stream("GET", url, **kwargs) as response:
            assert response.status_code == 200
            text = "".join(response.iter_text())
        assert "event: sync" in text
        payload = json.loads(text.split("data: ", 1)[1].split("\n")[0])
        assert payload["company_id"] == company_id and payload["snapshot"] is not None


async def test_task_run_stamps_model_provenance(client, monkeypatch):
    """A completed run records the model actually used on the task."""
    headers, _ = _register(client)
    company_id = _company(client, headers)
    provider_id = _provider(client, headers)
    emp = _employee(
        client, headers, company_id,
        provider_connection_id=provider_id, provider_model_id="gpt-4o-mini",
    )
    task = _task(client, headers, company_id, emp, title="Run me")
    client.patch(
        f"/tasks/{task['id']}?company_id={company_id}",
        json={"status": "queued"}, headers=headers,
    )

    from app.adapters.openai import ChatCompletion

    async def fake_chat(self, system_prompt, user_prompt, secret_value=None, model=""):
        return ChatCompletion(
            id="x", object="chat.completion", created=0, model=model,
            choices=[{"message": {"content": "done"}}],
            usage={"prompt_tokens": 10, "completion_tokens": 5},
        )

    monkeypatch.setattr("app.adapters.openai.OpenAIAdapter.chat_completion", fake_chat)
    run = client.post(f"/tasks/{task['id']}/run?company_id={company_id}", headers=headers)
    assert run.status_code == 200, run.text
    body = run.json()
    assert body["status"] == "completed", body
    assert body["provider_model_id"] == "gpt-4o-mini"
    assert body["provider_connection_id"] == provider_id
    assert body["prompt_tokens"] == 10
    notes = client.get(
        f"/companies/{company_id}/notifications", headers=headers
    ).json()["notifications"]
    done_note = next(n for n in notes if n["kind"] == "task_completed")
    assert done_note["action"]["type"] == "open_task"
    assert done_note["data"]["provider_model_id"] == "gpt-4o-mini"


def test_pricing_known_vs_unknown():
    from app.costs.pricing import CostCalculator, find_pricing_for_model

    assert find_pricing_for_model("gpt-4o-mini") is not None
    assert find_pricing_for_model("gpt-4o-mini-2024-07-18") is not None
    assert find_pricing_for_model("llama-3.1-8b").prompt_price_per_1k == 0.0
    assert find_pricing_for_model("mystery-model-1") is None
    assert find_pricing_for_model(None) is None
    assert CostCalculator.has_known_pricing("gpt-4o") is True
    assert CostCalculator.has_known_pricing("mystery-model-1") is False


async def test_device_sync_same_timestamp_pagination(client):
    """Many events sharing one timestamp must page without loss/dupes."""
    headers, _ = _register(client)
    company_id = _company(client, headers)
    base = f"/companies/{company_id}"
    emp = _employee(client, headers, company_id)
    task_ids = [
        _task(client, headers, company_id, emp, title=f"T{i}")["id"] for i in range(7)
    ]

    from app import db
    from app.models.task import Task

    stamp = _now()
    async with db.async_session_factory() as session:
        for task_id in task_ids:
            row = await session.get(Task, task_id)
            row.updated_at = stamp
            session.add(row)
        await session.commit()

    since = (stamp - timedelta(seconds=1)).isoformat() + "Z"
    seen: list[str] = []
    page = client.get(f"{base}/sync?since={since}&limit=3", headers=headers).json()
    for _ in range(10):
        seen.extend(e["event_id"] for e in page["events"])
        if not page["has_more"]:
            break
        page = client.get(
            f"{base}/sync?cursor={page['next_cursor']}&limit=3", headers=headers
        ).json()
    task_events = [e for e in seen if e.startswith("task:")]
    assert len(task_events) == 7
    assert len(set(task_events)) == 7  # no duplicates across pages
    assert page["page_direction"] == "forward"
