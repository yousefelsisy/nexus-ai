"""Admin-chosen filesystem/web tool access (Yousef, 2026-12-28).

"خليها بحسب طلب المستخدم ممكن يديلو صلاحية كاملة وممكن يسيبو" --
the admin decides: grant full permission, or leave the employee
restricted to listed folders/domains. Restricted is the default and
empty constraints never silently mean full access; credential files,
sensitive directories, and (in the fetcher) private-network targets
stay blocked even under a full grant.
"""

import json
import tempfile
from pathlib import Path


def _register(client, email):
    r = client.post("/auth/register", json={"email": email, "password": "password123"})
    assert r.status_code in (200, 201), r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def _setup(client, email="access_choice@example.com"):
    h = _register(client, email)
    cid = client.post("/companies", json={"name": "AccessCo"}, headers=h).json()["id"]
    eid = client.post(
        f"/employees?company_id={cid}", json={"name": "E", "role": "A"}, headers=h
    ).json()["id"]
    return h, cid, eid


def _grant(client, h, cid, eid, tool, constraints):
    return client.post(
        f"/tools/grants?company_id={cid}",
        headers=h,
        json={"employee_id": eid, "tool_name": tool, "constraints": constraints},
    )


def _execute(client, h, cid, eid, tool, args):
    return client.post(
        f"/tools/execute?company_id={cid}",
        headers=h,
        json={"employee_id": eid, "tool_name": tool, "args": args},
    )


def test_restricted_is_default_and_requires_folders(client):
    h, cid, eid = _setup(client)
    # No constraints at all: rejected with a clear choice, not full.
    r = _grant(client, h, cid, eid, "filesystem.read", None)
    assert r.status_code == 422, r.text
    r = _grant(client, h, cid, eid, "filesystem.read", {"access": "restricted"})
    assert r.status_code == 422, r.text
    # Legacy shape (paths only) still works and is stored restricted.
    with tempfile.TemporaryDirectory() as tmp:
        r = _grant(client, h, cid, eid, "filesystem.read", {"paths": [tmp]})
        assert r.status_code == 201, r.text
        assert json.loads(r.json()["constraints"]) == {
            "access": "restricted",
            "paths": [tmp],
        }
        inside = Path(tmp) / "a.txt"
        inside.write_text("inside")
        assert _execute(client, h, cid, eid, "filesystem.read",
                        {"path": str(inside)}).status_code == 200
        # Outside the listed folder stays denied.
        assert _execute(client, h, cid, eid, "filesystem.read",
                        {"path": "/etc/hostname"}).status_code == 403


def test_full_filesystem_only_when_admin_chooses_it(client):
    h, cid, eid = _setup(client, "access_full@example.com")
    r = _grant(client, h, cid, eid, "filesystem.read",
               {"access": "full", "paths": ["/tmp"]})
    assert r.status_code == 201, r.text
    # Stored as the bare choice: no stale folders beside full access.
    assert json.loads(r.json()["constraints"]) == {"access": "full"}
    with tempfile.TemporaryDirectory() as tmp:
        f = Path(tmp) / "anywhere.txt"
        f.write_text("anywhere")
        resp = _execute(client, h, cid, eid, "filesystem.read", {"path": str(f)})
        assert resp.status_code == 200, resp.text
        # Credential files stay blocked even with full permission.
        secret = Path(tmp) / ".env"
        secret.write_text("KEY=1")
        assert _execute(client, h, cid, eid, "filesystem.read",
                        {"path": str(secret)}).status_code == 403
    # Sensitive directories stay blocked too.
    assert _execute(client, h, cid, eid, "filesystem.read",
                    {"path": str(Path.home() / ".ssh" / "id_rsa")}).status_code == 403


def test_web_restricted_default_and_full_choice(client):
    h, cid, eid = _setup(client, "access_web@example.com")
    assert _grant(client, h, cid, eid, "web.fetch", None).status_code == 422
    r = _grant(client, h, cid, eid, "web.fetch", {"domains": ["example.com"]})
    assert r.status_code == 201, r.text
    assert json.loads(r.json()["constraints"])["access"] == "restricted"
    # Ungranted domain denied before any network access.
    assert _execute(client, h, cid, eid, "web.fetch",
                    {"url": "https://google.com"}).status_code == 403

    h2, cid2, eid2 = _setup(client, "access_web_full@example.com")
    r = _grant(client, h2, cid2, eid2, "web.fetch", {"access": "full"})
    assert r.status_code == 201, r.text
    assert json.loads(r.json()["constraints"]) == {"access": "full"}


def test_invalid_access_and_access_on_other_tools_rejected(client):
    h, cid, eid = _setup(client, "access_invalid@example.com")
    assert _grant(client, h, cid, eid, "filesystem.read",
                  {"access": "everything"}).status_code == 422
    assert _grant(client, h, cid, eid, "web.search",
                  {"access": "full"}).status_code == 201  # web.* is scoped
    assert _grant(client, h, cid, eid, "code.execute",
                  {"access": "full"}).status_code == 422


def test_company_admin_not_instance_admin_can_choose_full(client):
    """The choice belongs to the company admin, not only instance admin."""
    owner = _register(client, "access_owner@example.com")
    cid = client.post("/companies", json={"name": "ChoiceCo"}, headers=owner).json()["id"]
    eid = client.post(
        f"/employees?company_id={cid}", json={"name": "E", "role": "A"}, headers=owner
    ).json()["id"]
    code = client.post(
        f"/companies/{cid}/invites", json={"role": "admin"}, headers=owner
    ).json()["code"]
    admin = _register(client, "access_company_admin@example.com")
    assert client.post(
        "/companies/invites/join", json={"code": code}, headers=admin
    ).status_code == 200
    # Restricted by leaving it, or full by choosing it: both allowed.
    r = _grant(client, admin, cid, eid, "filesystem.write", {"access": "full"})
    assert r.status_code == 201, r.text
    r = _grant(client, admin, cid, eid, "web.fetch", {"domains": ["example.com"]})
    assert r.status_code == 201, r.text
