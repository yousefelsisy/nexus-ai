"""Regression tests: sweep round A2 (MCP SSRF, packaged-secret fs leak)."""

import itertools
import json
import zipfile

_counter = itertools.count(1)


def _user(client, tag):
    n = next(_counter)
    email = f"sweep2_{tag}_{n}@example.com"
    r = client.post("/auth/register", json={"email": email, "password": "password123"})
    assert r.status_code == 200, r.text
    return r.json()["access_token"]


def _h(t):
    return {"Authorization": f"Bearer {t}"}


def _setup(client):
    """Owner = instance admin (first user). Second user = company admin only."""
    owner = _user(client, "owner")
    cid = client.post("/companies", json={"name": "Co"}, headers=_h(owner)).json()["id"]
    emp = client.post(
        f"/employees?company_id={cid}", json={"name": "A", "role": "Assistant"}, headers=_h(owner)
    ).json()
    invite = client.post(
        f"/companies/{cid}/invites", json={"role": "admin"}, headers=_h(owner)
    ).json()["code"]
    admin = _user(client, "cadmin")
    r = client.post("/companies/invites/join", json={"code": invite}, headers=_h(admin))
    assert r.status_code == 200, r.text
    return owner, admin, cid, emp


def test_company_admin_cannot_create_local_or_plaintext_http_mcp(client):
    owner, admin, cid, _emp = _setup(client)
    bad_urls = [
        "http://127.0.0.1:8000/mcp",
        "http://2130706433/mcp",
        "https://192.168.1.10/mcp",
        "https://localhost/mcp",
        "http://example.com/mcp",  # public plaintext: secret would leak
        "https://user:pass@example.com/mcp",
        "file:///etc/passwd",
    ]
    for i, url in enumerate(bad_urls):
        r = client.post(
            f"/tools/mcp-servers?company_id={cid}",
            json={"name": f"bad{i}", "transport": "http", "url": url},
            headers=_h(admin),
        )
        assert r.status_code in (400, 403, 422), (url, r.text)
    # Public https is fine for a company admin; local is fine for the
    # instance admin (local MCP servers are a supported setup).
    r = client.post(
        f"/tools/mcp-servers?company_id={cid}",
        json={"name": "web", "transport": "http", "url": "https://example.com/mcp"},
        headers=_h(admin),
    )
    assert r.status_code == 201, r.text
    r = client.post(
        f"/tools/mcp-servers?company_id={cid}",
        json={"name": "local", "transport": "http", "url": "http://127.0.0.1:9000/mcp"},
        headers=_h(owner),
    )
    assert r.status_code == 201, r.text


def test_company_admin_cannot_repoint_or_delete_secret_mcp(client):
    owner, admin, cid, _emp = _setup(client)
    r = client.post(
        f"/tools/mcp-servers?company_id={cid}",
        json={"name": "web", "transport": "http", "url": "https://example.com/mcp",
              "secret_value": "shh"},
        headers=_h(owner),
    )
    assert r.status_code == 201, r.text
    sid = r.json()["id"]
    r = client.patch(
        f"/tools/mcp-servers/{sid}?company_id={cid}",
        json={"url": "http://127.0.0.1:8000/mcp"}, headers=_h(admin),
    )
    assert r.status_code in (400, 403, 422), r.text
    r = client.delete(f"/tools/mcp-servers/{sid}?company_id={cid}", headers=_h(admin))
    assert r.status_code in (400, 403, 422), r.text
    # A plain (no-secret) server the company admin created: repointing
    # to loopback is still refused by the URL rule alone.
    r = client.post(
        f"/tools/mcp-servers?company_id={cid}",
        json={"name": "plain", "transport": "http", "url": "https://example.com/mcp"},
        headers=_h(admin),
    )
    assert r.status_code == 201, r.text
    pid = r.json()["id"]
    r = client.patch(
        f"/tools/mcp-servers/{pid}?company_id={cid}",
        json={"url": "https://10.0.0.5/mcp"}, headers=_h(admin),
    )
    assert r.status_code in (400, 403, 422), r.text


def test_filesystem_grant_cannot_read_packaged_secrets(client, tmp_path, monkeypatch):
    _owner, admin, cid, emp = _setup(client)
    data_dir = tmp_path / "appdata" / "data"
    data_dir.mkdir(parents=True)
    (data_dir / "jwt.secret").write_text("topsecret")
    (data_dir / "notes.txt").write_text("hello")
    work = tmp_path / "work"
    work.mkdir()
    (work / ".env").write_text("KEY=1")
    (work / "ok.txt").write_text("fine")
    # Packaged desktop layout: secrets live in the userData data dir.
    monkeypatch.setenv("NEXUS_SECRET_DIR", str(data_dir))
    monkeypatch.setenv("NEXUS_DATA_DIR", str(data_dir))
    for tool in ("filesystem.read",):
        r = client.post(
            f"/tools/grants?company_id={cid}",
            json={"employee_id": emp["id"], "tool_name": tool,
                  "constraints": {"paths": [str(tmp_path)]}},
            headers=_h(admin),
        )
        assert r.status_code == 201, r.text

    def read(path):
        return client.post(
            f"/tools/execute?company_id={cid}",
            json={"employee_id": emp["id"], "tool_name": "filesystem.read",
                  "args": {"path": str(path)}},
            headers=_h(admin),
        )

    for path in (data_dir / "jwt.secret", data_dir / "notes.txt", work / ".env"):
        r = read(path)
        assert r.status_code in (400, 403, 422), (path, r.text)
        assert "topsecret" not in r.text and "KEY=1" not in r.text
    r = read(work / "ok.txt")
    assert r.status_code == 200, r.text
    assert "fine" in r.text


def test_push_endpoint_rejects_inet_aton_loopback(client):
    owner, _admin, cid, _emp = _setup(client)
    r = client.post(
        f"/companies/{cid}/notifications/subscribe",
        json={"endpoint": "https://2130706433/push", "keys": {}},
        headers=_h(owner),
    )
    assert r.status_code in (400, 403, 422), r.text


def test_backup_validate_rejects_backslash_paths(tmp_path):
    from app.updates.service import validate_backup

    p = tmp_path / "evil.zip"
    with zipfile.ZipFile(p, "w") as z:
        z.writestr("manifest.json", json.dumps({"app": "nexus-ai", "format": 1}))
        z.writestr("data\\..\\..\\evil.txt", "x")
    try:
        validate_backup(p)
    except ValueError as e:
        assert "Unsafe path" in str(e)
    else:
        raise AssertionError("backslash backup entry was accepted")


def test_outbound_url_error_shapes():
    from app.netenv import outbound_url_error

    assert outbound_url_error("https://example.com/mcp", allow_local=False) is None
    assert outbound_url_error("http://127.0.0.1/mcp", allow_local=True) is None
    assert outbound_url_error("http://127.0.0.1/mcp", allow_local=False)
    assert outbound_url_error("http://0x7f000001/mcp", allow_local=False)
    assert outbound_url_error("https://[::1]/mcp", allow_local=False)
    assert outbound_url_error("http://example.com/mcp", allow_local=False)
    assert outbound_url_error("https://a:b@example.com/mcp", allow_local=False)


def test_backup_db_path_unquotes_desktop_url(tmp_path, monkeypatch):
    # Desktop sidecar percent-quotes DATABASE_URL; a space in the data
    # path ("NEXUS AI") must not make the database vanish from backups.
    from urllib.parse import quote

    from app.updates import service

    db = tmp_path / "NEXUS AI" / "data" / "nexus.db"
    db.parent.mkdir(parents=True)
    db.write_bytes(b"sqlite-bytes")
    monkeypatch.setattr(
        service.settings, "DATABASE_URL", f"sqlite+aiosqlite:///{quote(str(db))}"
    )
    assert service.db_path() == db
