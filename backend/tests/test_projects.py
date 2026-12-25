"""Projects backend: CRUD, filters, company permissions, folder_path safety."""

import asyncio
import uuid
from pathlib import Path

import pytest

from app.models.membership import CompanyMembership
from app.projects.router import slugify, validate_folder_path


@pytest.fixture(autouse=True)
def projects_dir(tmp_path, monkeypatch):
    root = tmp_path / "managed-projects"
    monkeypatch.setenv("NEXUS_PROJECTS_DIR", str(root))
    return root


def _auth(client, email):
    # Unique per call: the in-memory auth rate limiter is process-global
    # and would 429 repeated registrations of the same email across tests.
    local, _, domain = email.partition("@")
    email = f"{local}-{uuid.uuid4().hex[:8]}@{domain}"
    client.post("/auth/register", json={"email": email, "password": "password123"})
    resp = client.post("/auth/login", data={"username": email, "password": "password123"})
    token = resp.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}
    me = client.get("/auth/me", headers=headers).json()
    return headers, me


def _add_member(session_factory, company_id, user_id, role):
    async def _insert():
        async with session_factory() as session:
            session.add(CompanyMembership(company_id=company_id, user_id=user_id, role=role))
            await session.commit()

    asyncio.run(_insert())


class TestProjectCrud:
    def test_auth_required(self, client):
        assert client.get("/projects").status_code == 401
        assert client.post("/projects", json={"name": "X"}).status_code == 401

    def test_create_blank_folder_creates_managed_dir(self, client, projects_dir):
        headers, me = _auth(client, "owner1@example.com")
        resp = client.post(
            "/projects",
            json={"name": "My Cool App!", "description": "d"},
            headers=headers,
        )
        assert resp.status_code == 201, resp.text
        data = resp.json()
        assert data["name"] == "My Cool App!"
        assert data["status"] == "active"
        assert data["company_id"] is None
        assert data["owner_user_id"] == me["id"]
        assert data["my_role"] == "owner"
        assert data["created_at"] and data["updated_at"]
        folder = Path(data["folder_path"])
        assert folder == (projects_dir / "my-cool-app").resolve()
        assert folder.is_dir()

        # Same name again -> deduped slug, separate folder.
        resp2 = client.post("/projects", json={"name": "My Cool App!"}, headers=headers)
        assert resp2.status_code == 201
        assert Path(resp2.json()["folder_path"]).name == "my-cool-app-2"

    def test_create_with_supplied_folder_stores_only(self, client, tmp_path):
        headers, _ = _auth(client, "owner2@example.com")
        target = tmp_path / "existing-workspace"
        target.mkdir()
        resp = client.post(
            "/projects", json={"name": "P", "folder_path": str(target)}, headers=headers
        )
        assert resp.status_code == 201, resp.text
        assert resp.json()["folder_path"] == str(target.resolve())

        # Not-yet-existing absolute path: stored, NOT created.
        missing = tmp_path / "not-created"
        resp = client.post(
            "/projects", json={"name": "P2", "folder_path": str(missing)}, headers=headers
        )
        assert resp.status_code == 201, resp.text
        assert not missing.exists()

    def test_statuses_and_filters(self, client):
        headers, _ = _auth(client, "owner3@example.com")
        for name, status in [
            ("A", "active"),
            ("B", "unfinished"),
            ("C", "completed"),
            ("D", "archived"),
        ]:
            resp = client.post(
                "/projects", json={"name": name, "status": status}, headers=headers
            )
            assert resp.status_code == 201, resp.text

        all_projects = client.get("/projects", headers=headers).json()
        assert {p["name"] for p in all_projects} == {"A", "B", "C", "D"}
        unfinished = client.get("/projects?status=unfinished", headers=headers).json()
        assert [p["name"] for p in unfinished] == ["B"]
        assert client.get("/projects?status=bogus", headers=headers).status_code == 422
        bad = client.post(
            "/projects", json={"name": "E", "status": "bogus"}, headers=headers
        )
        assert bad.status_code == 422

    def test_get_patch_delete_own(self, client):
        headers, _ = _auth(client, "owner4@example.com")
        created = client.post("/projects", json={"name": "P"}, headers=headers).json()
        pid, folder = created["id"], Path(created["folder_path"])

        assert client.get(f"/projects/{pid}", headers=headers).status_code == 200
        patched = client.patch(
            f"/projects/{pid}",
            json={"name": "Renamed", "status": "completed", "description": None},
            headers=headers,
        )
        assert patched.status_code == 200, patched.text
        assert patched.json()["name"] == "Renamed"
        assert patched.json()["status"] == "completed"
        assert patched.json()["folder_path"] == str(folder)  # rename does not move folder

        deleted = client.delete(f"/projects/{pid}", headers=headers)
        assert deleted.status_code == 200
        assert deleted.json()["id"] == pid
        assert client.get(f"/projects/{pid}", headers=headers).status_code == 404
        assert folder.is_dir()  # folder on disk is never deleted

    def test_blank_name_rejected(self, client):
        headers, _ = _auth(client, "owner5@example.com")
        assert client.post("/projects", json={"name": "  "}, headers=headers).status_code == 422


class TestFolderPathSafety:
    @pytest.mark.parametrize(
        "bad",
        [
            "relative/path",
            "../escape",
            "/tmp/../etc",
            "/etc",
            "/etc/passwd-dir",
            "/",
            str(Path.home()),
            str(Path.home() / ".ssh"),
            str(Path.home() / ".ssh" / "keys"),
            str(Path.home() / ".nexus-ai"),
            str(Path.home() / ".nexus-ai" / "jwt.secret"),
            "/tmp/project/.env",
            "/tmp/credentials-store",
            "/tmp/my-secret-app",
            "\\\\server\\share\\proj",
            "/tmp/bad\x00path",
        ],
    )
    def test_rejected_paths(self, client, bad):
        headers, _ = _auth(client, "safe@example.com")
        resp = client.post(
            "/projects", json={"name": "P", "folder_path": bad}, headers=headers
        )
        assert resp.status_code == 422, (bad, resp.text)

    def test_existing_file_rejected(self, client, tmp_path):
        headers, _ = _auth(client, "safe2@example.com")
        a_file = tmp_path / "a-file"
        a_file.write_text("x")
        resp = client.post(
            "/projects", json={"name": "P", "folder_path": str(a_file)}, headers=headers
        )
        assert resp.status_code == 422

    def test_symlink_to_secrets_rejected(self, client, tmp_path):
        headers, _ = _auth(client, "safe3@example.com")
        link = tmp_path / "innocent"
        link.symlink_to(Path.home() / ".ssh")
        resp = client.post(
            "/projects", json={"name": "P", "folder_path": str(link)}, headers=headers
        )
        assert resp.status_code == 422

    def test_patch_bad_folder_rejected_and_blank_creates_managed(self, client, projects_dir):
        headers, _ = _auth(client, "safe4@example.com")
        created = client.post("/projects", json={"name": "P"}, headers=headers).json()
        bad = client.patch(
            f"/projects/{created['id']}",
            json={"folder_path": "/etc"},
            headers=headers,
        )
        assert bad.status_code == 422
        blank = client.patch(
            f"/projects/{created['id']}", json={"folder_path": ""}, headers=headers
        )
        assert blank.status_code == 200, blank.text
        assert Path(blank.json()["folder_path"]).parent == projects_dir.resolve()
        assert Path(blank.json()["folder_path"]).is_dir()

    def test_slugify_and_validate_units(self, tmp_path):
        assert slugify("Héllo Wörld 42") == "hello-world-42"
        assert slugify("!!!") == "project"
        ok = tmp_path / "ws"
        assert validate_folder_path(str(ok)) == str(ok.resolve())


class TestCompanyPermissions:
    def _setup(self, client, test_session_factory):
        # First registered user is instance admin; use a separate company
        # owner so permission checks are not masked by admin bypass.
        _auth(client, "instance-admin@example.com")
        owner_headers, _ = _auth(client, "company-owner@example.com")
        company = client.post(
            "/companies", json={"name": "Co"}, headers=owner_headers
        ).json()
        project = client.post(
            "/projects",
            json={"name": "Shared", "company_id": company["id"]},
            headers=owner_headers,
        ).json()
        return owner_headers, company, project

    def test_member_reads_viewer_reads_nonmember_404(self, client, test_session_factory):
        _, company, project = self._setup(client, test_session_factory)
        member_headers, member = _auth(client, "member@example.com")
        viewer_headers, viewer = _auth(client, "viewer@example.com")
        outsider_headers, _ = _auth(client, "outsider@example.com")
        _add_member(test_session_factory, company["id"], member["id"], "member")
        _add_member(test_session_factory, company["id"], viewer["id"], "viewer")

        got = client.get(f"/projects/{project['id']}", headers=member_headers)
        assert got.status_code == 200 and got.json()["my_role"] == "member"
        got = client.get(f"/projects/{project['id']}", headers=viewer_headers)
        assert got.status_code == 200 and got.json()["my_role"] == "viewer"
        assert client.get(f"/projects/{project['id']}", headers=outsider_headers).status_code == 404
        assert client.get("/projects", headers=outsider_headers).json() == []
        listed = client.get(
            f"/projects?company_id={company['id']}", headers=member_headers
        ).json()
        assert [p["id"] for p in listed] == [project["id"]]
        assert (
            client.get(f"/projects?company_id={company['id']}", headers=outsider_headers).status_code
            == 404
        )

    def test_member_and_viewer_cannot_patch_or_delete_admin_can_patch_not_delete(
        self, client, test_session_factory
    ):
        owner_headers, company, project = self._setup(client, test_session_factory)
        member_headers, member = _auth(client, "m2@example.com")
        admin_headers, admin = _auth(client, "a2@example.com")
        _add_member(test_session_factory, company["id"], member["id"], "member")
        _add_member(test_session_factory, company["id"], admin["id"], "admin")

        assert (
            client.patch(
                f"/projects/{project['id']}", json={"name": "X"}, headers=member_headers
            ).status_code
            == 403
        )
        assert client.delete(f"/projects/{project['id']}", headers=member_headers).status_code == 403
        patched = client.patch(
            f"/projects/{project['id']}", json={"name": "ByAdmin"}, headers=admin_headers
        )
        assert patched.status_code == 200 and patched.json()["my_role"] == "admin"
        assert client.delete(f"/projects/{project['id']}", headers=admin_headers).status_code == 403
        # Company owner (also project owner here) can delete.
        assert client.delete(f"/projects/{project['id']}", headers=owner_headers).status_code == 200

    def test_create_linked_requires_member(self, client, test_session_factory):
        _, company, _ = self._setup(client, test_session_factory)
        viewer_headers, viewer = _auth(client, "v3@example.com")
        outsider_headers, _ = _auth(client, "o3@example.com")
        member_headers, member = _auth(client, "m3@example.com")
        _add_member(test_session_factory, company["id"], viewer["id"], "viewer")
        _add_member(test_session_factory, company["id"], member["id"], "member")

        body = {"name": "Linked", "company_id": company["id"]}
        assert client.post("/projects", json=body, headers=viewer_headers).status_code == 403
        assert client.post("/projects", json=body, headers=outsider_headers).status_code == 404
        created = client.post("/projects", json=body, headers=member_headers)
        assert created.status_code == 201, created.text
        assert created.json()["owner_user_id"] == member["id"]
        assert created.json()["my_role"] == "owner"

    def test_unlink_and_instance_admin(self, client, test_session_factory):
        admin_headers, _ = _auth(client, "instance-admin@example.com")
        owner_headers, _ = _auth(client, "solo-owner@example.com")
        company = client.post("/companies", json={"name": "Co"}, headers=owner_headers).json()
        project = client.post(
            "/projects",
            json={"name": "P", "company_id": company["id"]},
            headers=owner_headers,
        ).json()

        # Instance admin reads/patches/deletes others' projects.
        got = client.get(f"/projects/{project['id']}", headers=admin_headers)
        assert got.status_code == 200 and got.json()["my_role"] == "admin"

        unlinked = client.patch(
            f"/projects/{project['id']}", json={"company_id": None}, headers=owner_headers
        )
        assert unlinked.status_code == 200 and unlinked.json()["company_id"] is None

        assert client.delete(f"/projects/{project['id']}", headers=admin_headers).status_code == 200
