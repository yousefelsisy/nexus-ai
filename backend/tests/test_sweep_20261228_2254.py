"""Regressions from the 2026-12-28 22:54 real-use backend sweep.

Deleting an employee whose only references were configuration — a
tool grant, a skill assignment, a board-card assignment, or being
another employee's manager — failed with a misleading 409
"Employee has tasks, chats or other history" even though the
employee had no history at all; the user first had to hunt down and
revoke/unassign every reference by hand. Configuration references
are now cleared in the same transaction; real history (tasks,
chats, tool executions) still blocks deletion.
"""


def _register(client, email):
    r = client.post("/auth/register", json={"email": email, "password": "password123"})
    assert r.status_code in (200, 201), r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def _company_employee(client, h, company="DelCo2254", name="Temp"):
    cid = client.post("/companies", json={"name": company}, headers=h).json()["id"]
    eid = client.post(
        f"/employees?company_id={cid}", json={"name": name, "role": "Dev"}, headers=h
    ).json()["id"]
    return cid, eid


def test_delete_employee_with_only_a_tool_grant(client):
    h = _register(client, "del_grant_2254@example.com")
    cid, eid = _company_employee(client, h)
    r = client.post(
        f"/tools/grants?company_id={cid}",
        json={
            "employee_id": eid,
            "tool_name": "filesystem.read",
            "constraints": {"access": "full"},
        },
        headers=h,
    )
    assert r.status_code == 201, r.text
    r = client.delete(f"/employees/{eid}?company_id={cid}", headers=h)
    assert r.status_code == 200, r.text
    grants = client.get(f"/tools/grants?company_id={cid}", headers=h).json()
    assert grants == []


def test_delete_employee_with_skill_card_and_reports(client):
    h = _register(client, "del_config_2254@example.com")
    cid, eid = _company_employee(client, h, company="DelCo2254b")
    skill = client.post(
        f"/skills?company_id={cid}",
        json={"company_id": cid, "name": "Skill2254", "description": "d", "instructions": "x"},
        headers=h,
    ).json()
    r = client.post(
        f"/skills/employees/{eid}?company_id={cid}",
        json={"company_id": cid, "skill_id": skill["id"]},
        headers=h,
    )
    assert r.status_code in (200, 201), r.text
    card = client.post(
        f"/boards/{cid}/cards",
        json={"board": "tasks", "title": "Card", "column": "planned", "employee_id": eid},
        headers=h,
    )
    assert card.status_code in (200, 201), card.text
    report = client.post(
        f"/employees?company_id={cid}", json={"name": "Report", "role": "Dev"}, headers=h
    ).json()["id"]
    r = client.patch(
        f"/employees/{report}?company_id={cid}", json={"manager_id": eid}, headers=h
    )
    assert r.status_code == 200, r.text

    r = client.delete(f"/employees/{eid}?company_id={cid}", headers=h)
    assert r.status_code == 200, r.text
    # The report survives with no manager; the card survives unassigned.
    emp = client.get(f"/employees/{report}?company_id={cid}", headers=h).json()
    assert emp["manager_id"] is None
    cards = client.get(f"/boards/{cid}/tasks", headers=h)
    assert cards.status_code == 200, cards.text


def test_delete_employee_with_task_history_still_blocked(client):
    h = _register(client, "del_history_2254@example.com")
    cid, eid = _company_employee(client, h, company="DelCo2254c")
    r = client.post(
        f"/tasks?company_id={cid}",
        json={"title": "Real work", "prompt": "do it", "employee_id": eid},
        headers=h,
    )
    assert r.status_code in (200, 201), r.text
    r = client.delete(f"/employees/{eid}?company_id={cid}", headers=h)
    assert r.status_code == 409, r.text


# ============================================================
# Grant EDIT: PATCH /tools/grants/{id} used to be 405 and the UI
# only offered revoke, so changing a folder/domain or switching
# restricted<->full meant revoke + re-grant from scratch.
# ============================================================

import json as _json


def _grant(client, h, cid, eid, tool="filesystem.read", constraints=None):
    r = client.post(
        f"/tools/grants?company_id={cid}",
        json={"employee_id": eid, "tool_name": tool, "constraints": constraints},
        headers=h,
    )
    assert r.status_code == 201, r.text
    return r.json()


def _patch(client, h, cid, gid, constraints, **extra):
    return client.patch(
        f"/tools/grants/{gid}?company_id={cid}",
        json={"constraints": constraints, **extra},
        headers=h,
    )


def _join_as(client, owner_h, cid, email, role):
    code = client.post(
        f"/companies/{cid}/invites", json={"role": role}, headers=owner_h
    ).json()["code"]
    h = _register(client, email)
    r = client.post("/companies/invites/join", json={"code": code}, headers=h)
    assert r.status_code == 200, r.text
    return h


def test_grant_edit_restricted_to_full_and_back(client, tmp_path):
    h = _register(client, "grant_edit_2254@example.com")
    cid, eid = _company_employee(client, h, company="EditCo2254")
    folder_a = str(tmp_path / "a")
    folder_b = str(tmp_path / "b")
    g = _grant(client, h, cid, eid, constraints={"access": "restricted", "paths": [folder_a]})

    r = _patch(client, h, cid, g["id"], {"access": "full", "paths": [folder_a]})
    assert r.status_code == 200, r.text
    # Full is stored bare, exactly like create: no stale folders.
    assert _json.loads(r.json()["constraints"]) == {"access": "full"}

    r = _patch(client, h, cid, g["id"], {"access": "restricted", "paths": [folder_b]})
    assert r.status_code == 200, r.text
    assert _json.loads(r.json()["constraints"]) == {
        "access": "restricted", "paths": [folder_b],
    }
    # Employee/tool unchanged, same grant row.
    assert r.json()["id"] == g["id"]
    assert r.json()["employee_id"] == eid
    assert r.json()["tool_name"] == "filesystem.read"


def test_grant_edit_validation_matches_create(client, tmp_path):
    h = _register(client, "grant_edit_val_2254@example.com")
    cid, eid = _company_employee(client, h, company="EditValCo2254")
    g = _grant(client, h, cid, eid, constraints={"access": "restricted", "paths": [str(tmp_path)]})

    # Empty restricted, invalid access, relative folder: all 422.
    assert _patch(client, h, cid, g["id"], {"access": "restricted", "paths": []}).status_code == 422
    assert _patch(client, h, cid, g["id"], {}).status_code == 422
    assert _patch(client, h, cid, g["id"], None).status_code == 422
    assert _patch(client, h, cid, g["id"], {"access": "everything"}).status_code == 422
    assert _patch(client, h, cid, g["id"], {"access": "restricted", "paths": ["relative/dir"]}).status_code == 422
    # Employee/tool are fixed.
    assert _patch(client, h, cid, g["id"], {"access": "full"}, employee_id="someone-else").status_code == 422
    assert _patch(client, h, cid, g["id"], {"access": "full"}, tool_name="web.fetch").status_code == 422
    # Nothing to update.
    r = client.patch(f"/tools/grants/{g['id']}?company_id={cid}", json={}, headers=h)
    assert r.status_code == 422, r.text
    # Failed edits changed nothing.
    grants = client.get(f"/tools/grants?company_id={cid}", headers=h).json()
    assert _json.loads(grants[0]["constraints"]) == {
        "access": "restricted", "paths": [str(tmp_path)],
    }


def test_grant_edit_web_domain_normalization(client):
    h = _register(client, "grant_edit_web_2254@example.com")
    cid, eid = _company_employee(client, h, company="EditWebCo2254")
    g = _grant(client, h, cid, eid, tool="web.fetch",
               constraints={"access": "restricted", "domains": ["example.com"]})
    r = _patch(client, h, cid, g["id"],
               {"access": "restricted", "domains": ["https://*.Docs.Example.com:443/x"]})
    assert r.status_code == 200, r.text
    assert _json.loads(r.json()["constraints"]) == {
        "access": "restricted", "domains": ["docs.example.com"],
    }
    assert _patch(client, h, cid, g["id"],
                  {"access": "restricted", "domains": ["not a domain!"]}).status_code == 422


def test_grant_edit_code_execute_access_rejected(client):
    h = _register(client, "grant_edit_code_2254@example.com")
    cid, eid = _company_employee(client, h, company="EditCodeCo2254")
    g = _grant(client, h, cid, eid, tool="code.execute",
               constraints={"commands": ["python"]})
    assert _patch(client, h, cid, g["id"], {"access": "full"}).status_code == 422
    # Plain constraint edits still work for non-scoped tools.
    r = _patch(client, h, cid, g["id"], {"commands": ["python", "node"]})
    assert r.status_code == 200, r.text
    assert _json.loads(r.json()["constraints"]) == {"commands": ["python", "node"]}


def test_grant_edit_permissions(client, tmp_path):
    h = _register(client, "grant_edit_perm_2254@example.com")
    cid, eid = _company_employee(client, h, company="EditPermCo2254")
    g = _grant(client, h, cid, eid, constraints={"access": "restricted", "paths": [str(tmp_path)]})

    viewer = _join_as(client, h, cid, "grant_viewer_2254@example.com", "viewer")
    member = _join_as(client, h, cid, "grant_member_2254@example.com", "member")
    outsider = _register(client, "grant_outsider_2254@example.com")
    for blocked in (viewer, member, outsider):
        r = _patch(client, blocked, cid, g["id"], {"access": "full"})
        assert r.status_code in (403, 404), r.text

    # A company admin (not the owner) may choose full, like create.
    admin = _join_as(client, h, cid, "grant_admin_2254@example.com", "admin")
    r = _patch(client, admin, cid, g["id"], {"access": "full"})
    assert r.status_code == 200, r.text
    assert _json.loads(r.json()["constraints"]) == {"access": "full"}

    # Cross-company: grant id under another company is a 404.
    other_cid, _ = _company_employee(client, h, company="EditOtherCo2254")
    r = _patch(client, h, other_cid, g["id"], {"access": "full"})
    assert r.status_code == 404, r.text


def test_grant_edit_takes_effect_immediately(client, tmp_path):
    h = _register(client, "grant_edit_exec_2254@example.com")
    cid, eid = _company_employee(client, h, company="EditExecCo2254")
    folder_a = tmp_path / "a"; folder_a.mkdir()
    folder_b = tmp_path / "b"; folder_b.mkdir()
    (folder_a / "f.txt").write_text("from-a")
    (folder_b / "f.txt").write_text("from-b")
    g = _grant(client, h, cid, eid,
               constraints={"access": "restricted", "paths": [str(folder_a)]})

    def read(folder):
        return client.post(
            f"/tools/execute?company_id={cid}",
            json={"employee_id": eid, "tool_name": "filesystem.read",
                  "args": {"path": str(folder / "f.txt")}},
            headers=h,
        )

    assert read(folder_a).json()["result"]["content"] == "from-a"
    assert read(folder_b).status_code == 403

    r = _patch(client, h, cid, g["id"],
               {"access": "restricted", "paths": [str(folder_b)]})
    assert r.status_code == 200, r.text
    assert read(folder_b).json()["result"]["content"] == "from-b"
    assert read(folder_a).status_code == 403


def test_grant_edit_legacy_grant(client, tmp_path):
    """Pre-access-choice grants ({"paths": [...]} or NULL) stay editable."""
    import asyncio

    from app import db as app_db
    from app.models.tool_grant import ToolGrant

    h = _register(client, "grant_edit_legacy_2254@example.com")
    cid, eid = _company_employee(client, h, company="EditLegacyCo2254")
    g = _grant(client, h, cid, eid,
               constraints={"access": "restricted", "paths": [str(tmp_path)]})

    async def make_legacy(value):
        async with app_db.async_session_factory() as session:
            row = await session.get(ToolGrant, g["id"])
            row.constraints = value
            await session.commit()

    asyncio.run(make_legacy(_json.dumps({"paths": [str(tmp_path)]})))
    r = _patch(client, h, cid, g["id"], {"access": "full"})
    assert r.status_code == 200, r.text
    assert _json.loads(r.json()["constraints"]) == {"access": "full"}

    asyncio.run(make_legacy(None))
    r = _patch(client, h, cid, g["id"],
               {"access": "restricted", "paths": [str(tmp_path)]})
    assert r.status_code == 200, r.text
    assert _json.loads(r.json()["constraints"]) == {
        "access": "restricted", "paths": [str(tmp_path)],
    }
