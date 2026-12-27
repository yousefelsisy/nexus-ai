"""Regression tests for the 2026-12-27 backend sweep.

Each test pins a bug found by auditing old code paths: malformed
stored/imported data must produce validation errors (not 500s),
explicit-null PATCHes must clear nullable fields, secret-store side
effects must not destroy keys on failed updates, and running tasks
must survive cancel/delete races.
"""

import io
import json
import os
import zipfile

import pytest


def _auth(client, email="sweep@example.com"):
    client.post("/auth/register", json={"email": email, "password": "password123"})
    resp = client.post(
        "/auth/login", data={"username": email, "password": "password123"}
    )
    token = resp.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def _company(client, headers, name="Sweep Co"):
    resp = client.post("/companies", json={"name": name}, headers=headers)
    assert resp.status_code == 201, resp.text
    return resp.json()["id"]


def _employee(client, headers, company_id, name="Emp", **extra):
    resp = client.post(
        f"/employees?company_id={company_id}",
        json={"name": name, "role": "worker", **extra},
        headers=headers,
    )
    assert resp.status_code == 201, resp.text
    return resp.json()["id"]


# ---------------------------------------------------------------- backup


def _zip_bytes(entries: dict) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for name, data in entries.items():
            z.writestr(name, data)
    return buf.getvalue()


def test_validate_backup_rejects_non_dict_manifest(tmp_path):
    from app.updates.service import validate_backup

    for manifest in ("[1,2]", '"text"', "42"):
        path = tmp_path / "b.zip"
        path.write_bytes(_zip_bytes({"manifest.json": manifest}))
        with pytest.raises(ValueError):
            validate_backup(path)


def test_validate_backup_rejects_unhashable_file_list(tmp_path):
    from app.updates.service import validate_backup

    path = tmp_path / "b.zip"
    path.write_bytes(
        _zip_bytes(
            {
                "manifest.json": json.dumps(
                    {"app": "nexus-ai", "files": [["nested"], {"x": 1}]}
                )
            }
        )
    )
    with pytest.raises(ValueError):
        validate_backup(path)


def test_list_local_backups_newest_first_by_mtime(tmp_path, monkeypatch):
    from app.updates import service

    backups = tmp_path / "backups"
    backups.mkdir()
    older = backups / "nexus-backup-pre-update-20261227-100000.zip"
    newer = backups / "nexus-backup-pre-import-20261227-090000.zip"
    older.write_bytes(b"x")
    newer.write_bytes(b"y")
    os.utime(older, (1000, 1000))
    os.utime(newer, (2000, 2000))
    monkeypatch.setattr(service, "data_dir", lambda: tmp_path)
    names = [b["name"] for b in service.list_local_backups()]
    assert names == [newer.name, older.name]


# ------------------------------------------------------------------- UX


def test_ux_since_overflow_is_validation_error(client):
    headers = _auth(client)
    company_id = _company(client, headers)
    resp = client.get(
        f"/companies/{company_id}/sync",
        params={"since": "9999-12-31T23:00:00-05:00"},
        headers=headers,
    )
    assert resp.status_code == 422, resp.text


# ---------------------------------------------------------------- config


def test_settings_reject_dangerous_bounds():
    from pydantic import ValidationError

    from app.config import Settings

    for kwargs in (
        {"MAX_LOGIN_ATTEMPTS": 0},
        {"Bcrypt_ROUNDS": 3},
        {"ACCESS_TOKEN_EXPIRE_MINUTES": 0},
        {"PORT": 70000},
        {"TASK_CONCURRENCY": 0},
    ):
        with pytest.raises(ValidationError):
            Settings(**kwargs)


# ------------------------------------------------------------ secret store


def test_secret_store_corrupt_json_not_wiped(tmp_path, monkeypatch):
    from app import secret_store

    monkeypatch.setattr(
        secret_store, "_get_secret_store_path", lambda: tmp_path / "secrets.json"
    )
    monkeypatch.setattr(
        secret_store, "_get_secret_key_file", lambda: tmp_path / "secret.key"
    )
    (tmp_path / "secrets.json").write_text("{corrupt")
    with pytest.raises(ValueError):
        secret_store.store_secret("new-ref", "value")
    # The corrupt file is left untouched instead of being emptied.
    assert (tmp_path / "secrets.json").read_text() == "{corrupt"


def test_provider_invalid_status_keeps_old_secret(client, tmp_path, monkeypatch):
    from app import secret_store

    monkeypatch.setattr(
        secret_store, "_get_secret_store_path", lambda: tmp_path / "secrets.json"
    )
    monkeypatch.setattr(
        secret_store, "_get_secret_key_file", lambda: tmp_path / "secret.key"
    )
    headers = _auth(client)
    resp = client.post(
        "/providers",
        json={"name": "P", "base_url": "https://api.example.com", "secret": "old-key"},
        headers=headers,
    )
    assert resp.status_code == 201, resp.text
    provider_id = resp.json()["id"]

    resp = client.patch(
        f"/providers/{provider_id}",
        json={"secret": "new-key", "status": "bogus"},
        headers=headers,
    )
    assert resp.status_code == 422, resp.text
    # Old key still retrievable through a probe-time lookup path:
    # has_secret stays true and the stored value is unchanged.
    resp = client.get(f"/providers/{provider_id}", headers=headers)
    assert resp.json()["has_secret"] is True
    stored = json.loads((tmp_path / "secrets.json").read_text())
    assert len(stored) == 1
    ref = next(iter(stored))
    assert secret_store.retrieve_secret(ref) == "old-key"


# ------------------------------------------------------- PATCH clear-null


def test_budget_explicit_null_clears(client):
    headers = _auth(client)
    company_id = _company(client, headers)
    resp = client.patch(
        f"/budgets?company_id={company_id}",
        json={"monthly_budget_usd": 50},
        headers=headers,
    )
    assert resp.json()["monthly_budget_usd"] == 50
    resp = client.patch(
        f"/budgets?company_id={company_id}",
        json={"monthly_budget_usd": None},
        headers=headers,
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["monthly_budget_usd"] is None


def test_company_explicit_null_clears_description_and_budget(client):
    headers = _auth(client)
    resp = client.post(
        "/companies",
        json={"name": "C", "description": "desc", "monthly_budget_usd": 10},
        headers=headers,
    )
    company_id = resp.json()["id"]
    resp = client.patch(
        f"/companies/{company_id}",
        json={"description": None, "monthly_budget_usd": None},
        headers=headers,
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["description"] is None
    assert resp.json()["monthly_budget_usd"] is None


def test_employee_blank_refs_and_null_clear(client):
    headers = _auth(client)
    company_id = _company(client, headers)
    # Blank dropdown values mean "none", not an FK to "".
    emp_id = _employee(
        client, headers, company_id, department_id="", manager_id="",
        per_task_cap_usd=5,
    )
    resp = client.patch(
        f"/employees/{emp_id}?company_id={company_id}",
        json={"per_task_cap_usd": None, "system_prompt": None},
        headers=headers,
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["per_task_cap_usd"] is None


def test_employee_action_permissions_must_be_bool(client):
    headers = _auth(client)
    company_id = _company(client, headers)
    resp = client.post(
        f"/employees?company_id={company_id}",
        json={
            "name": "E",
            "role": "worker",
            "action_permissions": {"can_manage_tasks": "false"},
        },
        headers=headers,
    )
    assert resp.status_code == 422, resp.text


# ------------------------------------------------------------------ tasks


def _task(client, headers, company_id, emp_id):
    resp = client.post(
        f"/tasks?company_id={company_id}",
        json={"title": "T", "prompt": "do it", "employee_id": emp_id},
        headers=headers,
    )
    assert resp.status_code == 201, resp.text
    return resp.json()["id"]


def test_task_update_whitespace_rejected(client):
    headers = _auth(client)
    company_id = _company(client, headers)
    emp_id = _employee(client, headers, company_id)
    task_id = _task(client, headers, company_id, emp_id)
    resp = client.patch(
        f"/tasks/{task_id}?company_id={company_id}",
        json={"title": "   "},
        headers=headers,
    )
    assert resp.status_code == 422, resp.text


@pytest.mark.asyncio
async def test_running_task_cannot_be_deleted_or_edited(client, test_session_factory):
    from sqlalchemy import update

    from app.models.task import Task

    headers = _auth(client)
    company_id = _company(client, headers)
    emp_id = _employee(client, headers, company_id)
    task_id = _task(client, headers, company_id, emp_id)
    async with test_session_factory() as session:
        await session.execute(
            update(Task).where(Task.id == task_id).values(status="running")
        )
        await session.commit()

    resp = client.delete(
        f"/tasks/{task_id}?company_id={company_id}", headers=headers
    )
    assert resp.status_code == 409, resp.text
    resp = client.patch(
        f"/tasks/{task_id}?company_id={company_id}",
        json={"prompt": "changed mid-run"},
        headers=headers,
    )
    assert resp.status_code == 409, resp.text
    # Cancelling a running task is still allowed.
    resp = client.patch(
        f"/tasks/{task_id}?company_id={company_id}",
        json={"status": "cancelled"},
        headers=headers,
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["finished_at"] is not None


# --------------------------------------------------------------- approvals


@pytest.mark.asyncio
async def test_approval_does_not_touch_other_company_task(
    client, test_session_factory
):
    from app.models.approval_request import ApprovalRequest
    from app.models.task import Task

    headers = _auth(client)
    company_a = _company(client, headers, "A")
    company_b = _company(client, headers, "B")
    emp_b = _employee(client, headers, company_b)
    task_b = _task(client, headers, company_b, emp_b)
    async with test_session_factory() as session:
        await session.execute(
            Task.__table__.update()
            .where(Task.id == task_b)
            .values(status="waiting_for_approval")
        )
        approval = ApprovalRequest(
            company_id=company_a,
            task_id=task_b,  # corrupt cross-company link
            approval_type="task",
            status="pending",
        )
        session.add(approval)
        await session.commit()
        approval_id = approval.id

    resp = client.post(
        f"/approvals/{approval_id}/reject?company_id={company_a}",
        json={"reason": "no"},
        headers=headers,
    )
    assert resp.status_code == 200, resp.text
    resp = client.get(
        f"/tasks/{task_b}?company_id={company_b}", headers=headers
    )
    assert resp.json()["status"] == "waiting_for_approval"


# ----------------------------------------------------------------- actions


@pytest.mark.asyncio
async def test_action_permissions_string_false_grants_nothing():
    from types import SimpleNamespace

    from app.actions.router import check_action_permission, parse_action_permissions

    actor = SimpleNamespace(
        rank="ceo", action_permissions='{"can_manage_tasks": "false"}'
    )
    assert await check_action_permission(None, "e", "c", "create_task", actor) is False
    actor.action_permissions = '{"can_manage_tasks": true}'
    assert await check_action_permission(None, "e", "c", "create_task", actor) is True
    assert parse_action_permissions('["not", "a", "dict"]') == {}
    assert parse_action_permissions('"text"') == {}


# --------------------------------------------------------------------- org


@pytest.mark.asyncio
async def test_org_chart_manager_cycle_and_other_roots(client, test_session_factory):
    from sqlalchemy import update

    from app.models.employee import Employee

    headers = _auth(client)
    company_id = _company(client, headers)
    ceo = _employee(client, headers, company_id, "CEO", rank="ceo")
    a = _employee(client, headers, company_id, "A")
    b = _employee(client, headers, company_id, "B")
    solo = _employee(client, headers, company_id, "Solo")
    async with test_session_factory() as session:
        await session.execute(
            update(Employee).where(Employee.id == a).values(manager_id=b)
        )
        await session.execute(
            update(Employee).where(Employee.id == b).values(manager_id=a)
        )
        await session.commit()

    resp = client.get(
        f"/org/companies/{company_id}/org-chart", headers=headers
    )
    assert resp.status_code == 200, resp.text

    seen = []

    def walk(nodes):
        for node in nodes:
            seen.append(node["id"])
            walk(node["children"])

    walk(resp.json()["tree"])
    assert sorted(seen) == sorted([ceo, a, b, solo])


def test_department_color_must_be_hex(client):
    headers = _auth(client)
    company_id = _company(client, headers)
    resp = client.post(
        f"/org/departments?company_id={company_id}",
        json={"name": "D", "color": "#GGGGGG"},
        headers=headers,
    )
    assert resp.status_code == 422, resp.text


# --------------------------------------------------------------- office/layout


def test_office_layout_non_dict_is_value_error():
    from app.office.layout import validate_layout_json

    with pytest.raises(ValueError):
        validate_layout_json("[1, 2, 3]")


# --------------------------------------------------------------- features7


def test_cron_step_and_range_validation():
    from app.errors import ValidationError
    from app.features7.router import _validate_cron_or_time

    for bad in ("*/0 * * * *", "30-10 * * * *", "5/0 * * * *", "1-2-3 * * * *"):
        with pytest.raises(ValidationError):
            _validate_cron_or_time(bad)
    assert _validate_cron_or_time("*/15 9-17 * * 1-5") == "*/15 9-17 * * 1-5"


def test_meeting_blank_title_rejected(client):
    headers = _auth(client)
    company_id = _company(client, headers)
    emp_id = _employee(client, headers, company_id)
    resp = client.post(
        f"/companies/{company_id}/meetings",
        json={"title": "   ", "participant_ids": [emp_id]},
        headers=headers,
    )
    assert resp.status_code == 422, resp.text


# ------------------------------------------------------------------- misc


def test_board_card_unknown_column_rejected(client):
    headers = _auth(client)
    company_id = _company(client, headers)
    resp = client.post(
        f"/boards/{company_id}/cards",
        json={"board": "tasks", "column": "nowhere", "title": "Card"},
        headers=headers,
    )
    assert resp.status_code == 422, resp.text
    resp = client.post(
        f"/boards/{company_id}/cards",
        json={"board": "tasks", "column": "planned", "title": "  "},
        headers=headers,
    )
    assert resp.status_code == 422, resp.text


def test_project_drive_relative_path_rejected():
    from app.errors import ValidationError
    from app.projects.router import validate_folder_path

    with pytest.raises(ValidationError):
        validate_folder_path("C:foo")


@pytest.mark.asyncio
async def test_builtin_arg_type_guards():
    from app.tools.builtins import execute_builtin

    assert (await execute_builtin("filesystem.read", {"path": 123}))["ok"] is False
    assert (
        await execute_builtin(
            "filesystem.write", {"path": "/tmp/x", "content": {"a": 1}}
        )
    )["ok"] is False
    assert (await execute_builtin("web.fetch", {"url": 42}))["ok"] is False
    assert (await execute_builtin("web.search", {"query": {"q": 1}}))["ok"] is False
    assert (await execute_builtin("code.execute", {"code": ["x"]}))["ok"] is False


def test_model_timestamp_defaults_are_utc():
    from datetime import UTC, datetime, timedelta

    from app.models.skill import Skill
    from app.models.tool_grant import ToolGrant

    for model in (Skill, ToolGrant):
        default = model.__table__.c.created_at.default
        value = default.arg(None) if default is not None else None
        assert value is not None
        drift = abs(datetime.now(UTC).replace(tzinfo=None) - value)
        assert drift < timedelta(minutes=5)
