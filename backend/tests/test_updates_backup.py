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
