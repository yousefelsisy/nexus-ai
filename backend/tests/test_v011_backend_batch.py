"""v0.11 backend batch:

1. Owner/admin delete companies (hard cascade) + full permissions
   over own project resources, cross-tenant isolation intact.
2. Existing company unlocks immediately on login via
   default_company_id in login/register//auth/me payloads.
3. LAN stop is prompt and truthful (state machine, no stale
   running after stop, idempotent start/stop).
4. Onboarding is per-account first-ever only (persisted; later
   accounts never returning/restore; existing accounts never
   re-shown).
"""

import asyncio
import json
import socket
import threading
import time
import urllib.request
import uuid

import pytest
from sqlalchemy import func, select

from app.lan import manager as lan_manager
from app.lan.manager import manager


def _register(client, tag):
    email = f"{tag}-{uuid.uuid4().hex[:8]}@example.com"
    r = client.post("/auth/register", json={"email": email, "password": "password123"})
    assert r.status_code == 200, r.text
    body = r.json()
    headers = {"Authorization": f"Bearer {body['access_token']}"}
    me = client.get("/auth/me", headers=headers).json()
    return email, headers, me, body


def _login(client, email):
    r = client.post(
        "/auth/login", data={"username": email, "password": "password123"}
    )
    assert r.status_code == 200, r.text
    return r.json()


def _company(client, headers, name="Co"):
    r = client.post("/companies", json={"name": name}, headers=headers)
    assert r.status_code == 201, r.text
    return r.json()


def _add_member(session_factory, company_id, user_id, role):
    from app.models.membership import CompanyMembership

    async def _insert():
        async with session_factory() as session:
            session.add(
                CompanyMembership(company_id=company_id, user_id=user_id, role=role)
            )
            await session.commit()

    asyncio.run(_insert())


def _count(session_factory, model, **where):
    async def _q():
        async with session_factory() as session:
            stmt = select(func.count()).select_from(model)
            for key, value in where.items():
                stmt = stmt.where(getattr(model, key) == value)
            return (await session.execute(stmt)).scalar()

    return asyncio.run(_q())


# ------------------------------------------------- 1. company delete


def test_admin_deletes_company_with_cascade(client, test_session_factory, tmp_path, monkeypatch):
    monkeypatch.setenv("NEXUS_SECRET_DIR", str(tmp_path / "secrets"))
    monkeypatch.setenv("NEXUS_PROJECTS_DIR", str(tmp_path / "projects"))
    from app.secret_store import reset_key_cache, retrieve_secret, store_secret

    reset_key_cache()
    _register(client, "instance")  # first account = instance admin
    _, owner, owner_me, _ = _register(client, "owner")
    _, admin, admin_me, _ = _register(client, "admin")
    _, member, member_me, _ = _register(client, "member")
    _, outsider, _outsider_me, _ = _register(client, "outsider")

    company = _company(client, owner, "Doomed")
    cid = company["id"]
    assert company["my_role"] == "owner"
    assert company["can_delete_company"] is True
    assert company["permissions"]["can_delete_company"] is True
    _add_member(test_session_factory, cid, admin_me["id"], "admin")
    _add_member(test_session_factory, cid, member_me["id"], "member")

    # A second company that must survive untouched.
    survivor = _company(client, owner, "Survivor")

    # Seed company data across tables, incl. transitive children
    # (chat message via thread) and a project that must survive.
    from app.models.chat import ChatMessage, ChatThread
    from app.models.employee import Employee
    from app.models.mcp_server import McpServer
    from app.models.memory import Memory
    from app.models.project import Project
    from app.models.task import Task

    store_secret("mcp-doomed-ref", "dummy-value-for-test")

    async def _seed():
        async with test_session_factory() as session:
            emp = Employee(company_id=cid, owner_user_id=owner_me["id"], name="E", role="r")
            session.add(emp)
            await session.flush()
            task = Task(company_id=cid, employee_id=emp.id, title="t", prompt="p")
            thread = ChatThread(company_id=cid, employee_id=emp.id, user_id=owner_me["id"])
            session.add_all([task, thread])
            await session.flush()
            session.add_all(
                [
                    ChatMessage(thread_id=thread.id, role="user", content="hi"),
                    Memory(
                        owner_user_id=owner_me["id"],
                        company_id=cid,
                        scope="company",
                        title="m",
                        content="c",
                    ),
                    McpServer(
                        company_id=cid,
                        owner_user_id=owner_me["id"],
                        name="mcp",
                        transport="http",
                        url="https://example.com",
                        secret_ref="mcp-doomed-ref",
                    ),
                    Project(
                        owner_user_id=owner_me["id"],
                        company_id=cid,
                        name="KeepMe",
                        folder_path=str(tmp_path / "keepme"),
                    ),
                ]
            )
            await session.commit()
            return emp.id

    asyncio.run(_seed())

    # Member cannot delete; outsider gets IDOR-safe 404; admin can.
    assert client.delete(f"/companies/{cid}", headers=member).status_code == 403
    assert client.delete(f"/companies/{cid}", headers=outsider).status_code == 404
    listed = client.get("/companies", headers=admin).json()
    mine = next(c for c in listed if c["id"] == cid)
    assert mine["my_role"] == "admin" and mine["can_delete_company"] is True
    assert all(mine["permissions"].values())

    r = client.delete(f"/companies/{cid}", headers=admin)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["deleted"] is True and body["status"] == "deleted"
    counts = body["deleted_counts"]
    assert counts["companies"] == 1
    assert counts["employees"] == 1 and counts["tasks"] == 1
    assert counts["chat_threads"] == 1 and counts["chat_messages"] == 1
    assert counts["memories"] == 1 and counts["mcp_servers"] == 1
    assert counts["projects_unlinked"] == 1

    # Gone for everyone; survivor intact; project survives unlinked.
    assert client.get(f"/companies/{cid}", headers=owner).status_code == 404
    assert client.get(f"/companies/{survivor['id']}", headers=owner).status_code == 200
    projects = client.get("/projects", headers=owner).json()
    keep = next(p for p in projects if p["name"] == "KeepMe")
    assert keep["company_id"] is None
    assert _count(test_session_factory, Employee, company_id=cid) == 0
    assert _count(test_session_factory, Task, company_id=cid) == 0
    # MCP secret dropped from the store after commit.
    assert retrieve_secret("mcp-doomed-ref") is None
    # Deleting again is a clean 404, not a 500.
    assert client.delete(f"/companies/{cid}", headers=owner).status_code == 404


def test_owner_delete_and_archive_are_distinct(client):
    _, owner, _, _ = _register(client, "owner")
    company = _company(client, owner, "Archivable")
    cid = company["id"]
    r = client.post(f"/companies/{cid}/archive", headers=owner)
    assert r.status_code == 200 and r.json()["status"] == "archived"
    assert r.json()["deleted"] is False
    # Archived company still exists and can be unarchived by admin+.
    r = client.patch(f"/companies/{cid}", json={"status": "active"}, headers=owner)
    assert r.status_code == 200 and r.json()["status"] == "active"
    r = client.delete(f"/companies/{cid}", headers=owner)
    assert r.status_code == 200 and r.json()["deleted"] is True


def test_admin_full_permissions_over_own_resources(client, test_session_factory, tmp_path, monkeypatch):
    monkeypatch.setenv("NEXUS_PROJECTS_DIR", str(tmp_path / "projects"))
    _register(client, "instance")
    _, owner, _owner_me, _ = _register(client, "owner")
    _, admin, admin_me, _ = _register(client, "admin")
    _, _admin2, admin2_me, _ = _register(client, "admin2")
    _, outsider, _o, _ = _register(client, "outsider")
    company = _company(client, owner, "Shared")
    cid = company["id"]
    _add_member(test_session_factory, cid, admin_me["id"], "admin")
    _add_member(test_session_factory, cid, admin2_me["id"], "admin")

    # Admin manages admins: invite as admin, demote another admin.
    r = client.post(f"/companies/{cid}/invites", json={"role": "admin"}, headers=admin)
    assert r.status_code == 201, r.text
    r = client.patch(
        f"/companies/{cid}/members/{admin2_me['id']}",
        json={"role": "member"},
        headers=admin,
    )
    assert r.status_code == 200, r.text
    # ...but never the owner, and never in someone else's company.
    owner_id = client.get(f"/companies/{cid}/members", headers=admin).json()
    assert owner_id["my_role"] == "admin"  # not promoted to owner
    other = _company(client, outsider, "NotYours")
    assert (
        client.delete(f"/companies/{other['id']}", headers=admin).status_code == 404
    )

    # Admin deletes a linked project (full project permissions).
    project = client.post(
        "/projects", json={"name": "P", "company_id": cid}, headers=owner
    ).json()
    r = client.delete(f"/projects/{project['id']}", headers=admin)
    assert r.status_code == 200, r.text


def test_list_members_my_role_is_callers_role(client, test_session_factory):
    """Regression: owner without a membership row used to make every
    caller report my_role=owner."""
    _register(client, "instance")
    _, owner, owner_me, _ = _register(client, "owner")
    _, member, member_me, _ = _register(client, "member")
    company = _company(client, owner, "Roles")
    cid = company["id"]
    _add_member(test_session_factory, cid, member_me["id"], "member")

    async def _drop_owner_membership():
        from sqlalchemy import delete as sa_delete

        from app.models.membership import CompanyMembership

        async with test_session_factory() as session:
            await session.execute(
                sa_delete(CompanyMembership).where(
                    CompanyMembership.company_id == cid,
                    CompanyMembership.user_id == owner_me["id"],
                )
            )
            await session.commit()

    asyncio.run(_drop_owner_membership())
    body = client.get(f"/companies/{cid}/members", headers=member).json()
    assert body["my_role"] == "member"
    assert any(m["role"] == "owner" for m in body["members"])
    body = client.get(f"/companies/{cid}/members", headers=owner).json()
    assert body["my_role"] == "owner"


def test_corrupt_stored_role_is_viewer_not_500(client, test_session_factory):
    _register(client, "instance")
    _, owner, _o, _ = _register(client, "owner")
    _, weird, weird_me, _ = _register(client, "weird")
    company = _company(client, owner, "Weird")
    _add_member(test_session_factory, company["id"], weird_me["id"], "superuser")
    r = client.get(f"/companies/{company['id']}", headers=weird)
    assert r.status_code == 200 and r.json()["my_role"] == "viewer"
    assert r.json()["can_delete_company"] is False


# --------------------------------------- 2. unlock on login


def test_existing_company_unlocks_immediately_on_login(client):
    email, owner, _me, reg = _register(client, "owner")
    # Fresh account: no company yet.
    assert reg["default_company_id"] is None
    assert reg["user"]["has_company"] is False

    company = _company(client, owner, "Mine")
    archived = _company(client, owner, "Old")
    client.post(f"/companies/{archived['id']}/archive", headers=owner)

    # Login payload alone carries the default (non-archived) company.
    login = _login(client, email)
    assert login["default_company_id"] == company["id"]
    assert login["user"]["default_company"]["id"] == company["id"]
    assert login["user"]["default_company"]["my_role"] == "owner"
    assert login["user"]["has_company"] is True
    assert login["user"]["company_count"] == 1  # archived excluded

    headers = {"Authorization": f"Bearer {login['access_token']}"}
    me = client.get("/auth/me", headers=headers).json()
    assert me["default_company_id"] == company["id"]

    # After deleting it, the default clears instead of pointing at
    # a dead id that would keep company pages fetching it.
    client.delete(f"/companies/{company['id']}", headers=owner)
    me = client.get("/auth/me", headers=headers).json()
    assert me["default_company_id"] is None and me["has_company"] is False


def test_default_company_for_member_and_owned_preference(client, test_session_factory):
    _register(client, "instance")
    _, owner, _o, _ = _register(client, "owner")
    member_email, member, member_me, _ = _register(client, "member")
    theirs = _company(client, owner, "Theirs")
    _add_member(test_session_factory, theirs["id"], member_me["id"], "member")

    login = _login(client, member_email)
    assert login["default_company_id"] == theirs["id"]
    assert login["user"]["default_company"]["my_role"] == "member"

    # Once the member owns a company, their own wins as default.
    mine = _company(client, member, "Mine")
    me = client.get("/auth/me", headers=member).json()
    assert me["default_company_id"] == mine["id"]
    assert me["company_count"] == 2


# --------------------------------------- 4. onboarding


def test_onboarding_first_account_returning_choice_then_done(client):
    email, headers, me, reg = _register(client, "first")
    onboarding = reg["user"]["onboarding"]
    assert onboarding["status"] == "pending"
    assert onboarding["should_show"] is True
    assert onboarding["path"] == "returning_choice"
    assert reg["onboarding_should_show"] is True

    r = client.patch(
        "/auth/me/onboarding",
        json={"status": "in_progress", "step": 1, "used_before": True},
        headers=headers,
    )
    assert r.status_code == 200, r.text
    assert r.json()["used_before"] is True and r.json()["should_show"] is True

    r = client.patch(
        "/auth/me/onboarding", json={"status": "completed"}, headers=headers
    )
    assert r.json()["should_show"] is False and r.json()["path"] == "done"

    # Never repeated: login + /auth/me agree, and a manual reopen
    # (in_progress) does not resurrect auto-open.
    login = _login(client, email)
    assert login["onboarding_should_show"] is False
    r = client.patch(
        "/auth/me/onboarding", json={"status": "in_progress", "step": 0}, headers=headers
    )
    assert r.json()["should_show"] is False
    me = client.get("/auth/me", headers=headers).json()
    assert me["onboarding"]["should_show"] is False


def test_onboarding_later_accounts_are_never_returning(client):
    _register(client, "first")
    email, headers, _me, reg = _register(client, "second")
    onboarding = reg["user"]["onboarding"]
    assert onboarding["should_show"] is True
    assert onboarding["path"] == "new"
    assert onboarding["used_before"] is False

    # Even claiming used_before cannot unlock the restore branch.
    r = client.patch(
        "/auth/me/onboarding",
        json={"status": "in_progress", "step": 1, "used_before": True},
        headers=headers,
    )
    assert r.json()["path"] == "new" and r.json()["used_before"] is False

    r = client.patch(
        "/auth/me/onboarding", json={"status": "skipped"}, headers=headers
    )
    assert r.json()["should_show"] is False
    assert _login(client, email)["onboarding_should_show"] is False


def test_onboarding_legacy_account_never_reshown(client, test_session_factory):
    email, headers, me, _reg = _register(client, "legacy")

    async def _make_legacy():
        from app.db import User

        async with test_session_factory() as session:
            user = await session.get(User, me["id"])
            user.onboarding_status = None
            user.onboarding_path = None
            await session.commit()

    asyncio.run(_make_legacy())
    body = client.get("/auth/me", headers=headers).json()
    assert body["onboarding"]["should_show"] is False
    assert body["onboarding"]["status"] == "completed"
    assert _login(client, email)["onboarding_should_show"] is False
    # A progress update cannot resurrect it either.
    r = client.patch(
        "/auth/me/onboarding", json={"status": "in_progress"}, headers=headers
    )
    assert r.json()["should_show"] is False


def test_onboarding_auto_completes_when_company_created_outside_wizard(client):
    _register(client, "first")
    _email, headers, _me, reg = _register(client, "second")
    assert reg["user"]["onboarding"]["should_show"] is True
    _company(client, headers, "SelfServe")
    me = client.get("/auth/me", headers=headers).json()
    assert me["onboarding"]["should_show"] is False
    assert me["onboarding"]["status"] == "completed"
    assert me["default_company_id"] is not None


def test_onboarding_resumes_past_company_step(client):
    _register(client, "first")
    _email, headers, _me, _reg = _register(client, "second")
    client.patch(
        "/auth/me/onboarding",
        json={"status": "in_progress", "step": 5},
        headers=headers,
    )
    _company(client, headers, "WizardMade")
    me = client.get("/auth/me", headers=headers).json()
    assert me["onboarding"]["should_show"] is True
    assert me["onboarding"]["step"] == 5


def test_onboarding_is_per_account(client):
    _register(client, "first")
    _, a_headers, _a, _ = _register(client, "a")
    _, b_headers, _b, _ = _register(client, "b")
    client.patch("/auth/me/onboarding", json={"status": "completed"}, headers=a_headers)
    a = client.get("/auth/me", headers=a_headers).json()
    b = client.get("/auth/me", headers=b_headers).json()
    assert a["onboarding"]["should_show"] is False
    assert b["onboarding"]["should_show"] is True


def test_onboarding_columns_sync_onto_old_database(tmp_path):
    """Old users table gains onboarding columns via startup sync;
    existing rows stay NULL (= legacy, never re-shown)."""
    from sqlalchemy import create_engine, inspect, text

    from app import db as app_db

    engine = create_engine(f"sqlite:///{tmp_path}/old.db")
    with engine.begin() as conn:
        conn.execute(
            text(
                "CREATE TABLE users (id VARCHAR(36) PRIMARY KEY, "
                "email VARCHAR(255) NOT NULL, hashed_password VARCHAR(255) NOT NULL, "
                "is_active BOOLEAN, is_admin BOOLEAN, "
                "created_at DATETIME, updated_at DATETIME)"
            )
        )
        conn.execute(
            text("INSERT INTO users (id, email, hashed_password) VALUES ('u1', 'a@b.c', 'x')")
        )
        added = app_db.sync_missing_columns(conn)
        cols = {c["name"] for c in inspect(conn).get_columns("users")}
        row = conn.execute(text("SELECT onboarding_status FROM users")).scalar()
    assert {
        "onboarding_status",
        "onboarding_path",
        "onboarding_step",
        "onboarding_used_before",
        "onboarding_completed_at",
    } <= cols
    assert "users.onboarding_status" in added
    assert row is None


# --------------------------------------- 3. LAN stop


@pytest.fixture()
def lan_isolated(tmp_path, monkeypatch):
    settings_file = tmp_path / "lan.json"
    monkeypatch.setenv("NEXUS_LAN_SETTINGS_FILE", str(settings_file))
    monkeypatch.delenv("NEXUS_LAN", raising=False)
    manager.stop()
    manager._last_error = None
    yield settings_file
    manager.stop()
    manager._last_error = None


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def test_lan_stop_prompt_truthful_and_idempotent(client, lan_isolated):
    _, admin, _me, _ = _register(client, "admin")
    port = _free_port()
    r = client.post("/lan/start", json={"port": port}, headers=admin)
    assert r.status_code == 200 and r.json()["running"] is True
    assert r.json()["state"] == "running"
    version_running = r.json()["state_version"]

    # Hold a keep-alive connection open: graceful shutdown used to
    # wait on connections like this (SSE streams, phones).
    sock = socket.create_connection(("127.0.0.1", port), timeout=5)
    try:
        sock.sendall(b"GET /health HTTP/1.1\r\nHost: 127.0.0.1\r\n\r\n")
        sock.recv(4096)
        started = time.monotonic()
        r = client.post("/lan/stop", headers=admin)
        elapsed = time.monotonic() - started
    finally:
        sock.close()
    assert r.status_code == 200, r.text
    body = r.json()
    assert elapsed < 4, f"stop took {elapsed:.1f}s"
    assert body["running"] is False and body["enabled"] is False
    assert body["state"] == "stopped" and body["stopping"] is False
    assert body["saved_enabled"] is False and body["port"] is None
    assert body["urls"] == [] and body["addresses"] == []
    assert body["state_version"] > version_running
    assert json.loads(lan_isolated.read_text())["enabled"] is False

    # Refresh after stop never reports running; stop is idempotent;
    # start again on the same port works (idempotent start too).
    for _ in range(3):
        status = client.get("/lan/status", headers=admin).json()
        assert status["running"] is False and status["state"] == "stopped"
    assert client.post("/lan/stop", headers=admin).json()["running"] is False
    r = client.post("/lan/start", json={"port": port}, headers=admin)
    assert r.json()["running"] is True
    r = client.post("/lan/start", json={"port": port}, headers=admin)
    assert r.status_code == 200 and r.json()["running"] is True
    assert client.post("/lan/stop", headers=admin).json()["running"] is False


def test_lan_status_during_stop_never_reports_running(client, lan_isolated):
    """Race: status polls while stop is closing must read
    running=false (state stopping/stopped), never a stale true."""
    from app.main import app

    port = _free_port()
    manager.start(app, port)
    assert manager.running

    # Slow the listener close down so the race window is real.
    real_thread = manager._thread
    orig_join = real_thread.join

    def slow_join(timeout=None):
        time.sleep(0.6)
        return orig_join(timeout=timeout)

    real_thread.join = slow_join  # type: ignore[method-assign]
    stopper = threading.Thread(target=manager.stop)
    stopper.start()
    seen = []
    deadline = time.monotonic() + 5
    while stopper.is_alive() and time.monotonic() < deadline:
        seen.append(manager.status())
        time.sleep(0.02)
    stopper.join(timeout=10)
    assert seen, "expected status samples during stop"
    assert all(s["running"] is False for s in seen[1:]), seen
    assert any(s["state"] == "stopping" for s in seen), seen
    final = manager.status()
    assert final["running"] is False and final["state"] == "stopped"
    assert final["saved_enabled"] is False
    with pytest.raises(OSError):
        urllib.request.urlopen(f"http://127.0.0.1:{port}/health", timeout=2)


def test_lan_start_during_stop_waits_and_starts(client, lan_isolated):
    from app.main import app

    port = _free_port()
    manager.start(app, port)
    real_thread = manager._thread
    orig_join = real_thread.join

    def slow_join(timeout=None):
        time.sleep(0.5)
        return orig_join(timeout=timeout)

    real_thread.join = slow_join  # type: ignore[method-assign]
    stopper = threading.Thread(target=manager.stop)
    stopper.start()
    time.sleep(0.1)  # stop is in progress
    status = manager.start(app, port)  # must wait, then start cleanly
    stopper.join(timeout=10)
    assert status["running"] is True and status["port"] == port
    assert manager.stop()["running"] is False
    assert lan_manager.load_settings()["enabled"] is False
