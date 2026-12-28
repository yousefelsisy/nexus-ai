import json
import sqlite3
import zipfile
from pathlib import Path

import pytest

from app.updates import service


@pytest.fixture
def env(tmp_path, monkeypatch):
    data = tmp_path / "data"
    data.mkdir()
    secrets = tmp_path / "secrets"
    secrets.mkdir()
    projects = tmp_path / "projects"
    (projects / "demo").mkdir(parents=True)
    (projects / "demo" / "index.html").write_text("<h1>hi</h1>")
    (secrets / "secrets.json").write_text('{"k":"v"}')
    (secrets / "jwt.secret").write_text("jwt")
    db = data / "nexus.db"
    con = sqlite3.connect(db)
    con.execute("CREATE TABLE users (id TEXT)")
    con.execute("INSERT INTO users VALUES ('1')")
    con.commit()
    con.close()
    monkeypatch.setenv("NEXUS_DATA_DIR", str(data))
    monkeypatch.setenv("NEXUS_SECRET_DIR", str(secrets))
    monkeypatch.setenv("NEXUS_PROJECTS_DIR", str(projects))
    monkeypatch.setattr(service.settings, "DATABASE_URL", f"sqlite+aiosqlite:///{db}")
    return tmp_path, data, db


def test_version_compare():
    assert service.is_newer("v0.7.0", "0.6.0")
    assert not service.is_newer("v0.6.0", "0.6.0")
    assert not service.is_newer("v0.5.9", "0.6.0")


def test_export_excludes_secrets_local_backup_includes(env):
    tmp, _data, _db = env
    exp = tmp / "export.zip"
    service.create_backup(exp, include_secrets=False, kind="export")
    names = zipfile.ZipFile(exp).namelist()
    assert "manifest.json" in names and "database/nexus.db" in names
    assert "projects/demo/index.html" in names
    assert not any("secret" in n or n.endswith(".env") for n in names)
    local = service.local_backup()
    names = zipfile.ZipFile(local["path"]).namelist()
    assert "secrets/secrets.json" in names  # same-machine restore only


def test_validate_rejects_slip_and_secrets(env):
    tmp, *_ = env
    for bad in ("../evil.txt", "secrets/secrets.json"):
        p = tmp / "bad.zip"
        with zipfile.ZipFile(p, "w") as z:
            z.writestr("manifest.json", json.dumps(
                {"app": "nexus-ai", "format": 1}))
            z.writestr(bad, "x")
        with pytest.raises(ValueError):
            service.validate_backup(p)


def test_stage_and_apply_restore(env):
    tmp, data, db = env
    exp = tmp / "export.zip"
    service.create_backup(exp, include_secrets=False, kind="export")
    con = sqlite3.connect(db)
    con.execute("DELETE FROM users")
    con.commit()
    con.close()
    result = service.stage_import(exp)
    assert result["restart_required"] and Path(result["pre_import_backup"]).exists()
    assert service.apply_pending_restore()
    con = sqlite3.connect(db)
    assert con.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 1
    con.close()
    assert not (data / service.PENDING_NAME).exists()


def test_endpoints_admin_only_and_check_silent(client, monkeypatch):
    monkeypatch.setenv("NEXUS_DISABLE_UPDATE_CHECK", "1")
    r = client.post("/auth/register", json={
        "email": "owner@example.com", "password": "password123"})
    assert r.status_code in (200, 201), r.text
    r = client.post("/auth/login", data={
        "username": "owner@example.com", "password": "password123"})
    token = r.json()["access_token"]
    h = {"Authorization": f"Bearer {token}"}
    r = client.get("/updates/check", headers=h)
    assert r.status_code == 200 and r.json()["update_available"] is False
    assert client.get("/updates/check").status_code in (401, 403)


def test_local_backup_restores_secrets_and_replaces_stale_files(env):
    tmp, data, db = env
    con = sqlite3.connect(db)
    con.execute("CREATE TABLE refresh_tokens (id TEXT)")
    con.execute("INSERT INTO refresh_tokens VALUES ('session')")
    con.commit()
    con.close()
    (data / "note.txt").write_text("keep me")
    local = service.local_backup()
    names = zipfile.ZipFile(local["path"]).namelist()
    assert "secrets/secrets.json" in names and "secrets/jwt.secret" in names
    # Upload import must refuse a secret-carrying local backup...
    with pytest.raises(ValueError, match="local backup"):
        service.stage_import(Path(local["path"]))
    # ...but the local-restore path accepts it by name only.
    with pytest.raises(ValueError):
        service.stage_local_restore("../" + Path(local["path"]).name)
    assert service.list_local_backups()[0]["name"] == Path(local["path"]).name
    # Mutate everything, add stale files, then restore.
    con = sqlite3.connect(db)
    con.execute("DELETE FROM users")
    con.commit()
    con.close()
    (data / "note.txt").write_text("changed")
    (data / "stale.txt").write_text("from the other install")
    (tmp / "projects" / "stale-proj").mkdir()
    (tmp / "projects" / "stale-proj" / "x.txt").write_text("stale")
    (tmp / "secrets" / "secrets.json").write_text('{"k":"rotated"}')
    result = service.stage_local_restore(Path(local["path"]).name)
    assert result["restart_required"]
    assert service.apply_pending_restore()
    con = sqlite3.connect(db)
    assert con.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 1
    # Sessions never carry over a restore.
    assert con.execute("SELECT COUNT(*) FROM refresh_tokens").fetchone()[0] == 0
    con.close()
    assert (data / "note.txt").read_text() == "keep me"
    assert not (data / "stale.txt").exists()  # replaced, not merged
    assert not (tmp / "projects" / "stale-proj").exists()
    assert (tmp / "projects" / "demo" / "index.html").exists()
    # Encrypted secret store restored (same-machine local backup).
    assert (tmp / "secrets" / "secrets.json").read_text() == '{"k":"v"}'
    assert (tmp / "secrets" / "jwt.secret").read_text() == "jwt"


def test_local_backup_desktop_layout_secret_dir_is_data_dir(env, monkeypatch):
    """Desktop: secret dir == data dir. Secrets must land under
    secrets/ in the zip (not data/, where restore would skip them)."""
    _tmp, data, _db = env
    monkeypatch.setenv("NEXUS_SECRET_DIR", str(data))
    (data / "secrets.json").write_text('{"k":"desktop"}')
    (data / "jwt.secret").write_text("desktop-jwt")
    (data / "secret.key").write_text("key")
    local = service.local_backup()
    names = zipfile.ZipFile(local["path"]).namelist()
    assert "secrets/secrets.json" in names
    assert not any(n.startswith("data/") and "secret" in n for n in names)
    (data / "secrets.json").write_text('{"k":"rotated"}')
    service.stage_local_restore(Path(local["path"]).name)
    assert service.apply_pending_restore()
    assert (data / "secrets.json").read_text() == '{"k":"desktop"}'
    assert (data / "jwt.secret").read_text() == "desktop-jwt"


def test_validate_requires_database(env):
    tmp, *_ = env
    p = tmp / "nodb.zip"
    with zipfile.ZipFile(p, "w") as z:
        z.writestr("manifest.json", json.dumps(
            {"app": "nexus-ai", "format": 1, "files": []}))
        z.writestr("data/x.txt", "x")
    with pytest.raises(ValueError, match="no database"):
        service.validate_backup(p)


def test_export_import_fresh_install_simulation(client, test_db_path, tmp_path, monkeypatch):
    """End to end: build install A through the API (owner, company,
    employee, managed + external project, visual memory, secret
    store), export, then import into a separate fresh install B and
    verify what is restored — and what is documented as not."""
    import base64
    import uuid

    data_a = tmp_path / "a" / "data"
    projects_a = tmp_path / "a" / "projects"
    data_a.mkdir(parents=True)
    monkeypatch.setenv("NEXUS_DATA_DIR", str(data_a))
    monkeypatch.setenv("NEXUS_SECRET_DIR", str(data_a))  # desktop layout
    monkeypatch.setenv("NEXUS_PROJECTS_DIR", str(projects_a))
    monkeypatch.setattr(service.settings, "DATABASE_URL",
                        f"sqlite+aiosqlite:///{test_db_path}")
    (data_a / "secrets.json").write_text('{"provider":"encrypted"}')
    (data_a / "jwt.secret").write_text("a-jwt")
    (data_a / "secret.key").write_text("a-key")

    email = f"restore-{uuid.uuid4().hex[:8]}@example.com"
    r = client.post("/auth/register",
                    json={"email": email, "password": "password123"})
    assert r.status_code == 200, r.text
    h = {"Authorization": f"Bearer {r.json()['access_token']}"}
    company = client.post("/companies", json={"name": "Restore Co"},
                          headers=h).json()
    emp = client.post(f"/employees?company_id={company['id']}",
                      json={"name": "Sara", "role": "Copywriter"}, headers=h)
    assert emp.status_code == 201, emp.text
    proj = client.post("/projects", json={"name": "Managed App",
                                          "company_id": company["id"]},
                       headers=h)
    assert proj.status_code == 201, proj.text
    managed_folder = Path(proj.json()["folder_path"])
    (managed_folder / "index.html").write_text("<h1>managed</h1>")
    external = tmp_path / "external-folder"
    external.mkdir()
    (external / "keep.txt").write_text("user folder")
    ext = client.post("/projects",
                      json={"name": "External App", "folder_path": str(external)},
                      headers=h)
    assert ext.status_code == 201, ext.text
    png = base64.b64encode(base64.b64decode(
        "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8Xw8AAwMCAO+ip1sAAAAASUVORK5CYII="
    )).decode()
    vm = client.post(f"/companies/{company['id']}/visual-memories",
                     json={"caption": "desk",
                           "image_data_url": f"data:image/png;base64,{png}"},
                     headers=h)
    assert vm.status_code == 201, vm.text

    export = tmp_path / "export.zip"
    manifest = service.create_backup(export, include_secrets=False, kind="export")
    names = zipfile.ZipFile(export).namelist()
    # Export carries no secrets, ever.
    assert not any("secret" in n or n.endswith(".env") for n in names)
    assert manifest["includes_secrets"] is False
    # External user folder: not copied, but listed in the manifest.
    assert str(external) in manifest["external_project_folders"]
    assert not any("keep.txt" in n for n in names)
    assert any(n.startswith("projects/managed-app/") for n in names)
    assert any(n.startswith("data/visual_memory/") for n in names)

    # --- fresh install B: separate data/projects/secret dirs + DB ---
    data_b = tmp_path / "b" / "data"
    projects_b = tmp_path / "b" / "projects"
    (data_b / "visual_memory" / "stale").mkdir(parents=True)
    (data_b / "visual_memory" / "stale" / "old.png").write_bytes(b"stale")
    (projects_b / "throwaway").mkdir(parents=True)
    (projects_b / "throwaway" / "x.txt").write_text("stale")
    (data_b / "jwt.secret").write_text("b-jwt")
    db_b = data_b / "nexus.db"
    con = sqlite3.connect(db_b)
    con.execute("CREATE TABLE users (id TEXT)")
    con.execute("INSERT INTO users VALUES ('throwaway')")
    con.commit()
    con.close()
    monkeypatch.setenv("NEXUS_DATA_DIR", str(data_b))
    monkeypatch.setenv("NEXUS_SECRET_DIR", str(data_b))
    monkeypatch.setenv("NEXUS_PROJECTS_DIR", str(projects_b))
    monkeypatch.setattr(service.settings, "DATABASE_URL",
                        f"sqlite+aiosqlite:///{db_b}")

    result = service.stage_import(export)
    assert result["restart_required"]
    assert Path(result["pre_import_backup"]).exists()
    assert service.apply_pending_restore()

    con = sqlite3.connect(db_b)
    con.row_factory = sqlite3.Row
    users = [dict(r) for r in con.execute("SELECT email, is_admin FROM users")]
    assert users == [{"email": email, "is_admin": 1}]
    companies = [r[0] for r in con.execute("SELECT name FROM companies")]
    assert companies == ["Restore Co"]
    employees = [tuple(r) for r in con.execute("SELECT name, role FROM employees")]
    assert employees == [("Sara", "Copywriter")]
    folders = {r[0]: r[1] for r in con.execute(
        "SELECT name, folder_path FROM projects")}
    assert con.execute("SELECT COUNT(*) FROM refresh_tokens").fetchone()[0] == 0
    assert con.execute("SELECT COUNT(*) FROM visual_memories").fetchone()[0] == 1
    con.close()
    # Managed project folder restored under B's root, path rewritten.
    assert folders["Managed App"].startswith(str(projects_b))
    assert (Path(folders["Managed App"]) / "index.html").read_text() == "<h1>managed</h1>"
    # External folder path untouched (user copies it themselves).
    assert folders["External App"] == str(external)
    # Visual memory file restored; stale B files replaced, not merged.
    assert list((data_b / "visual_memory").rglob("*.png"))
    assert not (data_b / "visual_memory" / "stale").exists()
    assert not (projects_b / "throwaway").exists()
    # Export had no secrets: B keeps its own jwt.secret and has no
    # provider secret store until keys are re-entered.
    assert (data_b / "jwt.secret").read_text() == "b-jwt"
    assert not (data_b / "secrets.json").exists()


def test_secret_filter_covers_common_credential_files():
    from pathlib import Path

    from app.updates.service import _is_secret

    for name in [
        ".env", ".env.local", ".env.production", "id_rsa", "id_rsa.pub",
        "id_ed25519", "credentials.json", "credentials-prod.json",
        ".npmrc", "jwt.secret", "secrets.json", "secret.key",
        "server.key", "cert.pem",
    ]:
        assert _is_secret(Path(name)), name
    for name in ["notes.txt", "photo.png", "environment.md", "identity.json"]:
        assert not _is_secret(Path(name)), name
