"""Audit regression tests for the v0.9.0 UX backend endpoints.

Covers edge cases around work-status, daily-report, plan-preview, usage,
sync/SSE, actionable notifications and task provenance: auth ordering,
cross-company isolation, validation, timezones, token math.
"""

import base64
import json
import uuid
from datetime import UTC, datetime, timedelta


def _register(client):
    email = f"uxa-{uuid.uuid4().hex[:10]}@example.com"
    r = client.post("/auth/register", json={"email": email, "password": "password123"})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}, r.json()["access_token"]


def _company(client, headers, name="Audit Co"):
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


def test_read_all_with_no_unread_is_not_a_500(client):
    headers, _ = _register(client)
    company_id = _company(client, headers)
    base = f"/companies/{company_id}"
    r = client.post(f"{base}/notifications/read-all", headers=headers)
    assert r.status_code == 200, r.text
    assert r.json() == {"marked_read": 0, "unread_count": 0}
    # And again after everything is already read.
    client.post(f"{base}/notifications/test", headers=headers)
    assert client.post(f"{base}/notifications/read-all", headers=headers).json()["marked_read"] == 1
    r = client.post(f"{base}/notifications/read-all", headers=headers)
    assert r.status_code == 200 and r.json()["marked_read"] == 0


def test_mark_read_twice_does_not_redeliver_sync_event(client):
    headers, _ = _register(client)
    company_id = _company(client, headers)
    base = f"/companies/{company_id}"
    note = client.post(f"{base}/notifications/test", headers=headers).json()
    first = client.post(f"{base}/notifications/{note['id']}/read", headers=headers).json()
    cursor = client.get(f"{base}/sync", headers=headers).json()["next_cursor"]
    second = client.post(f"{base}/notifications/{note['id']}/read", headers=headers).json()
    assert second["is_read"] is True
    assert second["updated_at"] == first["updated_at"]
    page = client.get(f"{base}/sync?cursor={cursor}", headers=headers).json()
    assert [e for e in page["events"] if e["entity_id"] == note["id"]] == []


def test_daily_report_extreme_dates_are_422_not_500(client):
    headers, _ = _register(client)
    company_id = _company(client, headers)
    base = f"/companies/{company_id}"
    for query in (
        "date=0001-01-01&tz_offset_minutes=840",
        "date=9999-12-31&tz_offset_minutes=-720",
        "date=2026-02-30",
        "date=2026-13-01",
    ):
        r = client.get(f"{base}/daily-report?{query}", headers=headers)
        assert r.status_code == 422, (query, r.text)
    # Boundary offsets themselves are valid.
    for offset in (-720, 840, 345, -345):
        r = client.get(f"{base}/daily-report?tz_offset_minutes={offset}", headers=headers)
        assert r.status_code == 200, (offset, r.text)
    assert client.get(f"{base}/daily-report?tz_offset_minutes=841", headers=headers).status_code == 422
    assert client.get(f"{base}/daily-report?tz_offset_minutes=-721", headers=headers).status_code == 422


async def test_daily_report_timezone_window(client):
    headers, _ = _register(client)
    company_id = _company(client, headers)
    base = f"/companies/{company_id}"
    emp = _employee(client, headers, company_id)
    task = _task(client, headers, company_id, emp)

    from app import db
    from app.models.task import Task

    async with db.async_session_factory() as session:
        row = await session.get(Task, task["id"])
        row.status = "completed"
        row.created_at = datetime(2026, 12, 20, 23, 30)
        row.started_at = datetime(2026, 12, 20, 23, 30)
        row.finished_at = datetime(2026, 12, 20, 23, 30)
        row.prompt_tokens = 10
        row.completion_tokens = 5
        row.cost_usd = 0.01
        session.add(row)
        await session.commit()

    # UTC+2: local finish is 2026-12-21 01:30 -> counts on the 21st.
    plus = client.get(
        f"{base}/daily-report?date=2026-12-21&tz_offset_minutes=120", headers=headers
    ).json()
    assert plus["window"] == {"start_at": "2026-12-20T22:00:00Z", "end_at": "2026-12-21T22:00:00Z"}
    assert plus["tasks"]["completed"] == 1
    plus_prev = client.get(
        f"{base}/daily-report?date=2026-12-20&tz_offset_minutes=120", headers=headers
    ).json()
    assert plus_prev["tasks"]["completed"] == 0
    # UTC-5: local finish is 2026-12-20 18:30 -> counts on the 20th.
    minus = client.get(
        f"{base}/daily-report?date=2026-12-20&tz_offset_minutes=-300", headers=headers
    ).json()
    assert minus["timezone_label"] == "UTC-05:00"
    assert minus["window"]["start_at"] == "2026-12-20T05:00:00Z"
    assert minus["tasks"]["completed"] == 1
    # Half-hour offset label.
    half = client.get(
        f"{base}/daily-report?date=2026-12-20&tz_offset_minutes=345", headers=headers
    ).json()
    assert half["timezone_label"] == "UTC+05:45"


def test_non_member_gets_404_even_with_invalid_input(client):
    """Semantic validation must not run before the membership check:
    a non-member cannot distinguish 422 from 404 to probe companies."""
    headers, _ = _register(client)
    company_id = _company(client, headers)
    other, _ = _register(client)
    base = f"/companies/{company_id}"
    assert client.get(f"{base}/daily-report?date=nope", headers=other).status_code == 404
    assert client.get(f"{base}/sync?cursor=garbage!!", headers=other).status_code == 404
    assert client.get(f"{base}/sync?since=nope", headers=other).status_code == 404
    assert client.post(f"{base}/plan-preview", json={}, headers=other).status_code == 404
    assert client.post(
        f"{base}/plan-preview", json={"goal": "x", "employee_ids": ["nope"]}, headers=other
    ).status_code == 404
    # Nonexistent company behaves the same.
    assert client.get("/companies/nope/daily-report?date=nope", headers=headers).status_code == 404
    assert client.post("/companies/nope/plan-preview", json={}, headers=headers).status_code == 404


def test_plan_preview_whitespace_and_empty_employee(client):
    headers, _ = _register(client)
    company_id = _company(client, headers)
    base = f"/companies/{company_id}"
    provider_id = _provider(client, headers)
    emp = _employee(
        client, headers, company_id,
        provider_connection_id=provider_id, provider_model_id="gpt-4o-mini",
    )
    # Whitespace-only step prompt falls back to the goal; whitespace
    # titles fall back instead of rendering blank.
    r = client.post(
        f"{base}/plan-preview",
        json={
            "goal": "Real goal",
            "title": "   ",
            "steps": [{"title": "  ", "prompt": "   ", "employee_id": emp}],
        },
        headers=headers,
    )
    assert r.status_code == 200, r.text
    step = r.json()["steps"][0]
    assert step["prompt"] == "Real goal"
    assert step["title"] == "Step 1"
    # Empty-string employee_id means unassigned, not a 404.
    r = client.post(
        f"{base}/plan-preview",
        json={"goal": "x", "steps": [{"prompt": "y", "employee_id": ""}]},
        headers=headers,
    )
    assert r.status_code == 200, r.text
    assert r.json()["steps"][0]["employee"] is None
    assert r.json()["can_run"] is False
    r = client.post(
        f"{base}/plan-preview",
        json={"goal": "x", "employee_ids": [""]},
        headers=headers,
    )
    assert r.status_code == 200, r.text
    assert r.json()["steps"][0]["employee"] is None


async def test_work_status_running_task_not_masked_by_newer_draft(client):
    headers, _ = _register(client)
    company_id = _company(client, headers)
    base = f"/companies/{company_id}"
    emp = _employee(client, headers, company_id)
    running = _task(client, headers, company_id, emp, title="Running")
    draft = _task(client, headers, company_id, emp, title="Draft later")

    from app import db
    from app.models.task import Task

    async with db.async_session_factory() as session:
        row = await session.get(Task, running["id"])
        row.status = "running"
        row.started_at = _now() - timedelta(minutes=5)
        row.updated_at = _now() - timedelta(minutes=5)
        session.add(row)
        row = await session.get(Task, draft["id"])
        row.status = "draft"
        row.updated_at = _now()
        session.add(row)
        await session.commit()

    body = client.get(f"{base}/work-status", headers=headers).json()
    me = next(e for e in body["employees"] if e["employee_id"] == emp)
    assert me["status"] == "working", me
    assert me["current_task"]["id"] == running["id"]
    assert body["summary"]["working"] == 1


async def test_usage_completed_without_recorded_usage_is_incomplete(client):
    headers, _ = _register(client)
    company_id = _company(client, headers)
    base = f"/companies/{company_id}"
    emp = _employee(client, headers, company_id)
    legacy = _task(client, headers, company_id, emp, title="Legacy done")
    cancelled = _task(client, headers, company_id, emp, title="Cancelled draft")

    from app import db
    from app.models.task import Task

    async with db.async_session_factory() as session:
        row = await session.get(Task, legacy["id"])
        row.status = "completed"
        row.finished_at = _now()
        session.add(row)
        row = await session.get(Task, cancelled["id"])
        row.status = "cancelled"
        row.finished_at = _now()
        session.add(row)
        await session.commit()

    body = client.get(f"{base}/usage", headers=headers).json()
    assert body["totals"]["tasks_without_recorded_usage"] == 2
    # A completed task with no token/cost record must not read as a
    # complete $0 cost.
    assert body["totals"]["cost_complete"] is False


def test_sync_since_in_future_cursor_does_not_go_backwards(client):
    headers, _ = _register(client)
    company_id = _company(client, headers)
    base = f"/companies/{company_id}"
    emp = _employee(client, headers, company_id)
    _task(client, headers, company_id, emp)
    future = (_now() + timedelta(days=1)).isoformat() + "Z"
    page = client.get(f"{base}/sync?since={future}", headers=headers).json()
    assert page["events"] == []
    # A change after that poll is still before the requested `since`
    # floor: polling from the returned cursor must not replay it.
    _task(client, headers, company_id, emp, title="After future poll")
    replay = client.get(f"{base}/sync?cursor={page['next_cursor']}", headers=headers).json()
    assert replay["events"] == []


def test_sync_cursor_with_offset_is_normalised_to_utc(client):
    headers, _ = _register(client)
    company_id = _company(client, headers)
    base = f"/companies/{company_id}"
    emp = _employee(client, headers, company_id)
    _task(client, headers, company_id, emp)
    # Cursor one minute ago, expressed with a +02:00 offset. Dropping
    # the offset instead of converting would put it ~2h in the future.
    stamp = (_now() + timedelta(hours=1, minutes=59)).isoformat() + "+02:00"
    raw = json.dumps({"v": 1, "t": stamp, "id": ""}).encode()
    cursor = base64.urlsafe_b64encode(raw).decode().rstrip("=")
    page = client.get(f"{base}/sync?cursor={cursor}", headers=headers)
    assert page.status_code == 200, page.text
    # The just-created task is at ~now UTC, i.e. after the cursor instant.
    assert any(e["entity_type"] == "task" for e in page.json()["events"])
    # Malformed payloads of the wrong shape are 422, never 500.
    for payload in (b"[1,2]", b'"x"', b"123", b'{"t": null, "id": "x"}', b'{"v": 99, "t": "2026-01-01T00:00:00Z", "id": ""}'):
        bad = base64.urlsafe_b64encode(payload).decode().rstrip("=")
        r = client.get(f"{base}/sync?cursor={bad}", headers=headers)
        assert r.status_code == 422, (payload, r.text)


async def test_real_run_then_daily_usage_sync(client, monkeypatch):
    """A task finished by the real run path (aware timestamps in code)
    must be readable by daily-report/usage/work-status/sync."""
    headers, _ = _register(client)
    company_id = _company(client, headers)
    base = f"/companies/{company_id}"
    provider_id = _provider(client, headers)
    emp = _employee(
        client, headers, company_id,
        provider_connection_id=provider_id, provider_model_id="gpt-4o-mini",
    )
    task = _task(client, headers, company_id, emp, title="Run me")
    client.patch(f"/tasks/{task['id']}?company_id={company_id}", json={"status": "queued"}, headers=headers)

    from app.adapters.openai import ChatCompletion

    async def fake_chat(self, system_prompt, user_prompt, secret_value=None, model=""):
        return ChatCompletion(
            id="x", object="chat.completion", created=0, model=model,
            choices=[{"message": {"content": "done"}}],
            usage={"prompt_tokens": 10.0, "completion_tokens": 5},
        )

    monkeypatch.setattr("app.adapters.openai.OpenAIAdapter.chat_completion", fake_chat)
    run = client.post(f"/tasks/{task['id']}/run?company_id={company_id}", headers=headers)
    assert run.json()["status"] == "completed", run.text
    # Float token counts from a provider are still recorded.
    assert run.json()["prompt_tokens"] == 10
    assert run.json()["completion_tokens"] == 5

    today = _now().date().isoformat()
    report = client.get(f"{base}/daily-report?date={today}", headers=headers)
    assert report.status_code == 200, report.text
    assert report.json()["tasks"]["completed"] == 1
    usage = client.get(f"{base}/usage", headers=headers)
    assert usage.status_code == 200 and usage.json()["totals"]["total_tokens"] == 15
    assert client.get(f"{base}/work-status", headers=headers).status_code == 200
    assert client.get(f"{base}/sync", headers=headers).status_code == 200


async def test_rerun_failure_does_not_reattribute_old_usage(client, monkeypatch):
    """Re-running a completed task on a different model, then failing,
    must not attribute the old run's tokens/cost to the new model."""
    headers, _ = _register(client)
    company_id = _company(client, headers)
    base = f"/companies/{company_id}"
    provider_id = _provider(client, headers)
    emp = _employee(
        client, headers, company_id,
        provider_connection_id=provider_id, provider_model_id="gpt-4o-mini",
    )
    task = _task(client, headers, company_id, emp, title="Run twice")
    client.patch(f"/tasks/{task['id']}?company_id={company_id}", json={"status": "queued"}, headers=headers)

    from app.adapters.openai import ChatCompletion

    async def fake_chat(self, system_prompt, user_prompt, secret_value=None, model=""):
        return ChatCompletion(
            id="x", object="chat.completion", created=0, model=model,
            choices=[{"message": {"content": "done"}}],
            usage={"prompt_tokens": 100, "completion_tokens": 50},
        )

    monkeypatch.setattr("app.adapters.openai.OpenAIAdapter.chat_completion", fake_chat)
    run = client.post(f"/tasks/{task['id']}/run?company_id={company_id}", headers=headers)
    assert run.json()["status"] == "completed", run.text
    assert run.json()["prompt_tokens"] == 100

    # Switch model, re-queue, and make the provider fail (no retries left).
    client.patch(
        f"/employees/{emp}?company_id={company_id}",
        json={"provider_model_id": "gpt-4o"}, headers=headers,
    )
    from app import db
    from app.models.task import Task

    async with db.async_session_factory() as session:
        row = await session.get(Task, task["id"])
        row.status = "queued"
        row.retry_count = row.max_retries
        session.add(row)
        await session.commit()

    async def failing_chat(self, system_prompt, user_prompt, secret_value=None, model=""):
        raise RuntimeError("provider down")

    monkeypatch.setattr("app.adapters.openai.OpenAIAdapter.chat_completion", failing_chat)
    run = client.post(f"/tasks/{task['id']}/run?company_id={company_id}", headers=headers)
    assert run.json()["status"] == "failed", run.text
    assert run.json()["provider_model_id"] == "gpt-4o"
    assert not run.json()["prompt_tokens"]
    assert not run.json()["completion_tokens"]
    assert not run.json()["cost_usd"]

    usage = client.get(f"{base}/usage?period=all_time", headers=headers).json()
    models = {m["model_id"]: m for m in usage["by_model"]}
    assert models["gpt-4o"]["total_tokens"] == 0
    assert usage["totals"]["total_tokens"] == 0


def test_sync_task_deletion_reaches_incremental_clients(client):
    headers, _ = _register(client)
    company_id = _company(client, headers)
    base = f"/companies/{company_id}"
    emp = _employee(client, headers, company_id)
    task = _task(client, headers, company_id, emp, title="Delete me")
    cursor = client.get(f"{base}/sync", headers=headers).json()["next_cursor"]

    r = client.delete(f"/tasks/{task['id']}?company_id={company_id}", headers=headers)
    assert r.status_code == 200, r.text
    page = client.get(f"{base}/sync?cursor={cursor}", headers=headers).json()
    deleted = [e for e in page["events"] if e["type"] == "task.deleted"]
    assert len(deleted) == 1, page["events"]
    assert deleted[0]["entity_id"] == task["id"]
    assert deleted[0]["data"]["deleted"] is True
    # Exclusive cursor: not redelivered.
    again = client.get(f"{base}/sync?cursor={page['next_cursor']}", headers=headers).json()
    assert [e for e in again["events"] if e["type"] == "task.deleted"] == []
    # Cross-company: another company's sync never sees the tombstone.
    other, _ = _register(client)
    other_company = _company(client, other, "Other")
    other_page = client.get(f"/companies/{other_company}/sync", headers=other).json()
    assert all(e["entity_id"] != task["id"] for e in other_page["events"])


def test_cancelled_task_appears_in_daily_report(client):
    headers, _ = _register(client)
    company_id = _company(client, headers)
    base = f"/companies/{company_id}"
    emp = _employee(client, headers, company_id)
    task = _task(client, headers, company_id, emp, title="Cancel me")
    r = client.patch(
        f"/tasks/{task['id']}?company_id={company_id}",
        json={"status": "cancelled"}, headers=headers,
    )
    assert r.status_code == 200, r.text
    assert r.json()["finished_at"] is not None
    today = _now().date().isoformat()
    report = client.get(f"{base}/daily-report?date={today}", headers=headers).json()
    assert report["tasks"]["cancelled"] == 1
    assert report["tasks"]["finished"] == 1


async def test_sse_stream_revalidates_token(client):
    """A stream must not outlive deactivation/device disconnect: the
    per-poll revalidation rejects the token after either."""
    from types import SimpleNamespace

    from app import db
    from app.db import User
    from app.errors import UnauthenticatedError
    from app.ux.router import _revalidate_stream_user

    headers, token = _register(client)
    _company(client, headers)
    user_id = client.get("/auth/me", headers=headers).json()["id"]

    def fake_request(raw):
        return SimpleNamespace(
            headers={"authorization": f"Bearer {raw}"}, query_params={}
        )

    user = await _revalidate_stream_user(fake_request(token))
    assert user.id == user_id

    async with db.async_session_factory() as session:
        row = await session.get(User, user_id)
        row.is_active = False
        session.add(row)
        await session.commit()
    try:
        await _revalidate_stream_user(fake_request(token))
        raise AssertionError("deactivated user's token still validates")
    except UnauthenticatedError:
        pass


def test_viewer_sees_no_provider_name_or_others_notifications(client):
    headers, _ = _register(client)
    company_id = _company(client, headers)
    base = f"/companies/{company_id}"
    provider_id = _provider(client, headers, name="Owner Secret Provider")
    emp = _employee(
        client, headers, company_id,
        provider_connection_id=provider_id, provider_model_id="gpt-4o-mini",
    )
    _task(client, headers, company_id, emp)
    client.post(f"{base}/notifications/test", headers=headers)

    # Invite a viewer.
    invite = client.post(
        f"/companies/{company_id}/invites", json={"role": "viewer"}, headers=headers
    )
    assert invite.status_code == 201, invite.text
    viewer, _ = _register(client)
    join = client.post(
        "/companies/invites/join", json={"code": invite.json()["code"]}, headers=viewer
    )
    assert join.status_code == 200, join.text

    usage = client.get(f"{base}/usage", headers=viewer)
    assert usage.status_code == 200, usage.text
    for row in usage.json()["by_model"]:
        assert row["provider_name"] is None  # owner's connection name hidden
        assert row["model_id"] == "gpt-4o-mini"  # model id itself is visible
    # Owner's notifications are not the viewer's.
    notes = client.get(f"{base}/notifications", headers=viewer).json()
    assert notes["notifications"] == [] and notes["unread_count"] == 0
    sync = client.get(f"{base}/sync", headers=viewer).json()
    assert sync["unread_notifications"] == 0
    assert all(e["entity_type"] != "notification" for e in sync["events"])
    # Viewer is read-only for plan preview but it works (creates nothing).
    preview = client.post(
        f"{base}/plan-preview", json={"goal": "x", "employee_ids": [emp]}, headers=viewer
    )
    assert preview.status_code == 200, preview.text
    assert preview.json()["steps"][0]["provider_name"] is None


def test_task_failure_creates_actionable_notification(client):
    headers, _ = _register(client)
    company_id = _company(client, headers)
    base = f"/companies/{company_id}"
    emp = _employee(client, headers, company_id)  # no provider/model
    task = _task(client, headers, company_id, emp, title="Will fail")
    run = client.post(f"/tasks/{task['id']}/run?company_id={company_id}", headers=headers)
    assert run.json()["status"] == "failed", run.text
    notes = client.get(f"{base}/notifications", headers=headers).json()["notifications"]
    failed = [n for n in notes if n["kind"] == "task_failed"]
    assert len(failed) == 1
    assert failed[0]["action"]["type"] == "open_task"
    assert failed[0]["action"]["params"]["task_id"] == task["id"]
    assert failed[0]["data"]["task_title"] == "Will fail"


def test_cancelling_or_deleting_task_resolves_pending_approval(client):
    headers, _ = _register(client)
    company_id = _company(client, headers)
    base = f"/companies/{company_id}"
    provider_id = _provider(client, headers)
    emp = _employee(
        client, headers, company_id,
        provider_connection_id=provider_id, provider_model_id="gpt-4o-mini",
    )
    for mode in ("cancel", "delete"):
        task = _task(
            client, headers, company_id, emp, title=f"Approve then {mode}",
            requires_approval=True,
        )
        run = client.post(f"/tasks/{task['id']}/run?company_id={company_id}", headers=headers)
        assert run.json()["status"] == "waiting_for_approval", run.text
        status = client.get(f"{base}/work-status", headers=headers).json()
        assert status["summary"]["pending_approvals"] == 1
        if mode == "cancel":
            r = client.patch(
                f"/tasks/{task['id']}?company_id={company_id}",
                json={"status": "cancelled"}, headers=headers,
            )
        else:
            r = client.delete(f"/tasks/{task['id']}?company_id={company_id}", headers=headers)
        assert r.status_code == 200, r.text
        status = client.get(f"{base}/work-status", headers=headers).json()
        assert status["summary"]["pending_approvals"] == 0, mode
        assert status["pending_approvals"] == []
        approvals = client.get(
            f"/approvals?company_id={company_id}&status=cancelled", headers=headers
        ).json()
        assert any(a["task_id"] in (task["id"], None) for a in approvals)


def test_plan_preview_exact_token_and_cost_math(client):
    headers, _ = _register(client)
    company_id = _company(client, headers)
    base = f"/companies/{company_id}"
    provider_id = _provider(client, headers)
    # gpt-4o: $0.0025/1k prompt, $0.01/1k completion.
    emp = _employee(
        client, headers, company_id,
        provider_connection_id=provider_id, provider_model_id="gpt-4o",
        system_prompt="s" * 40, per_task_cap_usd=0.0125,
    )
    client.patch(
        f"/budgets?company_id={company_id}",
        json={"monthly_budget_usd": 0.0125}, headers=headers,
    )
    r = client.post(
        f"{base}/plan-preview",
        json={
            "steps": [
                {
                    "prompt": "p" * 3960,  # +40 system = 4000 chars = 1000 tokens
                    "employee_id": emp,
                    "expected_completion_tokens": 1000,
                }
            ]
        },
        headers=headers,
    )
    assert r.status_code == 200, r.text
    body = r.json()
    step = body["steps"][0]
    assert step["estimate"]["prompt_tokens"] == 1000
    assert step["estimate"]["total_tokens"] == 2000
    # 1000/1000*0.0025 + 1000/1000*0.01 = 0.0125 exactly.
    assert step["estimate"]["estimated_cost_usd"] == 0.0125
    # Exactly at the per-task cap is within it (run gate uses >).
    assert step["budget_check"]["within_employee_cap"] is True
    # Exactly reaching the company budget pauses for approval (run
    # gate uses >=), so within_company_budget is False.
    assert body["budget"]["projected_remaining_monthly_budget_usd"] == 0
    assert body["budget"]["within_company_budget"] is False
    assert body["approval_required"] is True
    # include_system_prompt=false drops the 40 system chars: ceil(3960/4)=990.
    r = client.post(
        f"{base}/plan-preview",
        json={
            "include_system_prompt": False,
            "steps": [{"prompt": "p" * 3960, "employee_id": emp}],
        },
        headers=headers,
    )
    assert r.json()["steps"][0]["estimate"]["prompt_tokens"] == 990
