"""Regressions from the 2026-12-28 18:54 real-use backend sweep.

1. Schedule run-now race: 8 concurrent calls created 8 draft tasks.
   The run is now claimed atomically on the last_run_at value read,
   so exactly one concurrent caller wins (409 for the rest) while a
   later sequential call still creates its own draft.
2. Pairing redeem accepted unlimited wrong codes from one IP.
   Failed redeems are now rate-limited per source IP.
3. Budgets accepted 1e15 USD. Money fields cap at 1e9.
4. Backup export zip contained database/nexus.db-wal/-shm sidecars
   (recreated in the stage when the WAL snapshot was read back for
   the manifest), though the manifest never listed them.
5. A temp instance launched from a source checkout with its DB
   elsewhere overwrote the checkout's data/nexus-data.json snapshot.
6. SSRF call time: a legacy non-admin provider row pointing at
   loopback was still called by task run and chat (probe already
   re-checked). Task/chat/meeting now re-check before calling.
"""

import zipfile


def _register(client, email):
    r = client.post("/auth/register", json={"email": email, "password": "password123"})
    assert r.status_code in (200, 201), r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def _company_employee(client, headers, name="Sweep Co"):
    cid = client.post("/companies", headers=headers, json={"name": name}).json()["id"]
    eid = client.post(
        f"/employees?company_id={cid}", headers=headers, json={"name": "Emp", "role": "dev"}
    ).json()["id"]
    return cid, eid


def test_schedule_run_now_claim_exactly_once(client, test_session_factory):
    headers = _register(client, "sched1854@example.com")
    cid, eid = _company_employee(client, headers)
    sid = client.post(
        f"/companies/{cid}/schedules",
        headers=headers,
        json={"name": "Daily", "cron_or_time": "09:00", "employee_id": eid,
              "task_template": {"title": "Sched task", "prompt": "do it"}},
    ).json()["id"]

    # First call creates the draft; an immediate repeat (the
    # double-click / concurrent loser) is a 409, not a second draft.
    assert client.post(f"/companies/{cid}/schedules/{sid}/run-now", headers=headers).status_code == 200
    assert client.post(f"/companies/{cid}/schedules/{sid}/run-now", headers=headers).status_code == 409

    # After the dedupe window a deliberate repeat works again.
    import asyncio
    from datetime import UTC, datetime, timedelta

    from sqlalchemy import update

    from app.features7.models import WorkSchedule

    async def _backdate():
        async with test_session_factory() as session:
            await session.execute(
                update(WorkSchedule)
                .where(WorkSchedule.id == sid)
                .values(last_run_at=datetime.now(UTC).replace(tzinfo=None) - timedelta(seconds=10))
            )
            await session.commit()

    asyncio.run(_backdate())
    assert client.post(f"/companies/{cid}/schedules/{sid}/run-now", headers=headers).status_code == 200


def test_pairing_failed_redeem_rate_limited(client):
    from app.pairing import router as pairing

    pairing._failed.clear()
    try:
        for _ in range(pairing.MAX_FAILED_REDEEMS):
            assert client.post("/pairing/redeem", json={"token": "wrong"}).status_code == 401
        assert client.post("/pairing/redeem", json={"token": "wrong"}).status_code == 429
    finally:
        pairing._failed.clear()


def test_budget_fields_capped(client):
    headers = _register(client, "budget1854@example.com")
    cid, eid = _company_employee(client, headers)
    r = client.patch("/budgets", params={"company_id": cid}, headers=headers,
                     json={"monthly_budget_usd": 1e15})
    assert r.status_code == 422, r.text
    r = client.patch("/budgets", params={"company_id": cid}, headers=headers,
                     json={"monthly_budget_usd": 1e9})
    assert r.status_code == 200, r.text
    r = client.patch(f"/budgets/employees/{eid}", params={"company_id": cid}, headers=headers,
                     json={"per_task_cap_usd": 1e15})
    assert r.status_code == 422, r.text
    r = client.patch(f"/companies/{cid}", headers=headers, json={"monthly_budget_usd": 1e15})
    assert r.status_code == 422, r.text


def test_export_zip_has_no_wal_shm_sidecars(client, tmp_path, monkeypatch):
    import sqlite3

    from app.updates import service

    data = tmp_path / "data"
    data.mkdir()
    projects = tmp_path / "projects"
    (projects / "p").mkdir(parents=True)
    (projects / "p" / "x.db-wal").write_bytes(b"wal")
    (data / "y.db-shm").write_bytes(b"shm")
    db_file = tmp_path / "nexus.db"
    con = sqlite3.connect(db_file)
    con.execute("PRAGMA journal_mode=WAL")
    con.execute("CREATE TABLE t (x)")
    con.commit()
    con.close()

    monkeypatch.setenv("NEXUS_DATA_DIR", str(data))
    monkeypatch.setenv("NEXUS_PROJECTS_DIR", str(projects))
    monkeypatch.setenv("NEXUS_SECRET_DIR", str(tmp_path / "secret"))
    monkeypatch.setattr(service.settings, "DATABASE_URL", f"sqlite+aiosqlite:///{db_file}")
    dest = tmp_path / "export.zip"
    service.create_backup(dest, include_secrets=False, kind="export")
    names = zipfile.ZipFile(dest).namelist()
    assert "database/nexus.db" in names
    assert not [n for n in names if n.endswith(("-wal", "-shm"))], names


def test_snapshot_guard_database_inside(tmp_path, monkeypatch):
    from app import project_data
    from app.config import settings

    root = tmp_path / "checkout"
    root.mkdir()
    monkeypatch.setattr(settings, "DATABASE_URL", f"sqlite+aiosqlite:///{tmp_path}/elsewhere.db")
    assert project_data._database_inside(root) is False
    monkeypatch.setattr(settings, "DATABASE_URL", f"sqlite+aiosqlite:///{root}/backend/nexus.db")
    assert project_data._database_inside(root) is True
    monkeypatch.setattr(settings, "DATABASE_URL", "sqlite+aiosqlite:///:memory:")
    assert project_data._database_inside(root) is False


def test_nonadmin_legacy_local_provider_blocked_at_call_time(client, test_session_factory):
    import asyncio

    _register(client, "admin1854@example.com")  # first account = instance admin
    headers = _register(client, "user1854@example.com")
    me = client.get("/auth/me", headers=headers).json()
    assert me["is_admin"] is False
    cid, eid = _company_employee(client, headers)

    async def _seed_provider():
        from app.models.employee import Employee
        from app.models.provider_connection import ProviderConnection

        async with test_session_factory() as session:
            session.add(ProviderConnection(
                id="legacy-local-1854", owner_user_id=me["id"], name="Legacy",
                base_url="http://127.0.0.1:9/v1", secret_ref=None, status="active",
            ))
            emp = await session.get(Employee, eid)
            emp.provider_connection_id = "legacy-local-1854"
            emp.provider_model_id = "gpt-4"
            await session.commit()

    asyncio.run(_seed_provider())

    task = client.post(f"/tasks?company_id={cid}", headers=headers,
                       json={"title": "T", "prompt": "hi", "employee_id": eid}).json()
    r = client.post(f"/tasks/{task['id']}/run?company_id={cid}", headers=headers)
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "failed", r.text
    assert "instance admin" in (r.json().get("error") or ""), r.text

    thread = client.get(f"/chat/threads/{eid}?company_id={cid}", headers=headers).json()
    r = client.post(f"/chat/threads/{thread['id']}/messages?company_id={cid}",
                    headers=headers, json={"content": "hello"})
    assert r.status_code in (200, 201), r.text
    assert r.json()["role"] == "system", r.text  # provider never called
