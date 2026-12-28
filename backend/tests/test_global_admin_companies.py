"""Instance (global) admin has full permission in every company.

Yousef (first account / is_admin) must never be locked out of his
own project: companies created by other accounts are listed,
readable, editable, manageable and deletable by the global admin,
while ordinary non-members still get the IDOR-safe 404.

Export contract pinned here too: the export zip keeps bcrypt
password hashes in the DB snapshot (needed to log in after import
on a new device) but never carries API keys / the secret store.
"""

import sqlite3
import uuid
import zipfile


def _register(client, tag):
    email = f"{tag}-{uuid.uuid4().hex[:8]}@example.com"
    r = client.post("/auth/register", json={"email": email, "password": "password123"})
    assert r.status_code == 200, r.text
    headers = {"Authorization": f"Bearer {r.json()['access_token']}"}
    me = client.get("/auth/me", headers=headers).json()
    return email, headers, me


def test_global_admin_full_access_to_other_users_company(client):
    _, admin, admin_me = _register(client, "instance")  # first = global admin
    assert admin_me["is_admin"] is True
    _, owner, _owner_me = _register(client, "owner")
    _, outsider, _outsider_me = _register(client, "outsider")

    r = client.post("/companies", json={"name": "Other Co"}, headers=owner)
    assert r.status_code == 201, r.text
    cid = r.json()["id"]

    # Listed for the global admin, as owner with every permission.
    companies = client.get("/companies", headers=admin).json()
    mine = [c for c in companies if c["id"] == cid]
    assert len(mine) == 1
    assert mine[0]["my_role"] == "owner"
    assert mine[0]["can_delete_company"] is True
    assert all(mine[0]["permissions"].values())

    # Default company unlocks on login even though admin owns none.
    me = client.get("/auth/me", headers=admin).json()
    assert me["default_company_id"] == cid

    # Read / update / members / employees all work.
    assert client.get(f"/companies/{cid}", headers=admin).status_code == 200
    r = client.patch(
        f"/companies/{cid}", json={"description": "edited by admin"}, headers=admin
    )
    assert r.status_code == 200, r.text
    members = client.get(f"/companies/{cid}/members", headers=admin)
    assert members.status_code == 200 and members.json()["my_role"] == "owner"
    assert client.get(f"/employees?company_id={cid}", headers=admin).status_code == 200
    assert client.get("/employees", headers=admin).status_code == 200

    # Ordinary non-member still locked out (IDOR-safe 404, not listed).
    assert client.get(f"/companies/{cid}", headers=outsider).status_code == 404
    assert cid not in [c["id"] for c in client.get("/companies", headers=outsider).json()]
    assert client.delete(f"/companies/{cid}", headers=outsider).status_code == 404

    # Global admin can delete it for good.
    r = client.delete(f"/companies/{cid}", headers=admin)
    assert r.status_code == 200, r.text
    assert r.json()["deleted"] is True
    assert client.get(f"/companies/{cid}", headers=owner).status_code == 404


def test_export_keeps_bcrypt_hash_but_no_api_keys(tmp_path, monkeypatch):
    from app.auth import get_password_hash, verify_password
    from app.updates import service

    data = tmp_path / "data"
    data.mkdir()
    secrets = tmp_path / "secrets"
    secrets.mkdir()
    projects = tmp_path / "projects"
    projects.mkdir()
    (secrets / "secrets.json").write_text('{"provider-key": "sk-test-dummy"}')
    (secrets / "secret.key").write_text("dummy")
    (secrets / "jwt.secret").write_text("dummy")

    hashed = get_password_hash("password123")
    db = data / "nexus.db"
    con = sqlite3.connect(db)
    con.execute(
        "CREATE TABLE users (id TEXT, email TEXT, hashed_password TEXT, is_admin BOOLEAN)"
    )
    con.execute(
        "INSERT INTO users VALUES ('1', 'a@example.com', ?, 1)", (hashed,)
    )
    con.commit()
    con.close()

    monkeypatch.setenv("NEXUS_DATA_DIR", str(data))
    monkeypatch.setenv("NEXUS_SECRET_DIR", str(secrets))
    monkeypatch.setenv("NEXUS_PROJECTS_DIR", str(projects))
    monkeypatch.setattr(
        service.settings, "DATABASE_URL", f"sqlite+aiosqlite:///{db}"
    )

    exp = tmp_path / "export.zip"
    service.create_backup(exp, include_secrets=False, kind="export")
    with zipfile.ZipFile(exp) as z:
        names = z.namelist()
        assert not any(
            "secret" in n or n.endswith((".env", ".key", ".pem")) for n in names
        )
        blob = b"".join(z.read(n) for n in names)
        assert b"sk-test-dummy" not in blob  # no API keys
        exported_db = tmp_path / "exported.db"
        exported_db.write_bytes(z.read("database/nexus.db"))

    con = sqlite3.connect(exported_db)
    row = con.execute("SELECT hashed_password FROM users WHERE id='1'").fetchone()
    con.close()
    assert row and row[0].startswith("$2")  # bcrypt hash kept for login
    assert verify_password("password123", row[0])
