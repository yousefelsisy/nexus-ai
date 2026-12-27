"""Unlimited registration, non-blocking hashing, stable company
lists, LAN device presence/labels, HTTPS certificate, and the
project data file. Regression coverage for the tablet register hang
and the disappearing-data / stuck-requests report."""

import asyncio
import json
import socket
import ssl
import time
import urllib.request
import uuid
from datetime import UTC, datetime, timedelta

import pytest

from app.lan import manager as lan_manager
from app.lan.devices import (
    device_is_connected,
    is_host_address,
    parse_user_agent,
)
from app.lan.manager import manager


@pytest.fixture(autouse=True)
def lan_isolated(tmp_path, monkeypatch):
    settings_file = tmp_path / "lan.json"
    monkeypatch.setenv("NEXUS_LAN_SETTINGS_FILE", str(settings_file))
    monkeypatch.delenv("NEXUS_LAN", raising=False)
    manager.stop()
    yield settings_file
    manager.stop()


def _register(client, tag="user", ua=None, **extra):
    email = f"{tag}-{uuid.uuid4().hex[:8]}@example.com"
    headers = {"User-Agent": ua} if ua else {}
    r = client.post(
        "/auth/register",
        json={"email": email, "password": "password123", **extra},
        headers=headers,
    )
    assert r.status_code == 200, r.text
    return email, {"Authorization": f"Bearer {r.json()['access_token']}"}, r.json()


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


# ---------------------------------------------------------- registration


def test_many_accounts_and_non_admin_cannot_reach_host_tools(client):
    _, admin, _ = _register(client, "owner")
    assert client.get("/auth/me", headers=admin).json()["is_admin"] is True
    for tag in ("tablet", "phone", "laptop", "guest"):
        _, headers, _ = _register(client, tag)
        assert client.get("/auth/me", headers=headers).json()["is_admin"] is False
        # Host tools stay admin-only for every later account.
        assert client.get("/lan/status", headers=headers).status_code == 403
        assert client.get("/lan/devices", headers=headers).status_code == 403
        assert client.get("/updates/check", headers=headers).status_code == 403
        # But a later account can still found its own company.
        r = client.post("/companies", json={"name": f"{tag} co"}, headers=headers)
        assert r.status_code == 201, r.text


def test_password_hashing_does_not_block_event_loop():
    """bcrypt rounds=12 inline froze every device; the async helper
    must leave the loop free while hashing."""
    from app.auth import get_password_hash_async, verify_password_async

    async def run():
        ticks = 0

        async def ticker():
            nonlocal ticks
            while True:
                ticks += 1
                await asyncio.sleep(0.01)

        task = asyncio.create_task(ticker())
        try:
            started = time.monotonic()
            hashed = await get_password_hash_async("password123")
            elapsed = time.monotonic() - started
        finally:
            task.cancel()
        assert await verify_password_async("password123", hashed)
        assert not await verify_password_async("wrong-password", hashed)
        return ticks, elapsed

    ticks, elapsed = asyncio.run(run())
    # Hashing takes real time (rounds unchanged) and the loop kept
    # ticking through it instead of freezing for the whole hash.
    assert elapsed > 0.05
    assert ticks >= 5, f"event loop starved during hashing: {ticks} ticks"


# ------------------------------------------------------------- companies


def test_three_companies_listed_in_stable_order(client):
    _, admin, _ = _register(client, "owner")
    ids = []
    for name in ("One", "Two", "Three"):
        r = client.post("/companies", json={"name": name}, headers=admin)
        assert r.status_code == 201, r.text
        ids.append(r.json()["id"])
    for _ in range(3):
        listed = client.get("/companies", headers=admin)
        assert listed.status_code == 200, listed.text
        assert [c["id"] for c in listed.json()] == ids
        assert [c["my_role"] for c in listed.json()] == ["owner"] * 3


# --------------------------------------------------------------- devices


@pytest.mark.parametrize(
    "ua,want",
    [
        ("Mozilla/5.0 (Linux; Android 14; Pixel) AppleWebKit Chrome/120 Mobile Safari/537",
         ("Android", "Chrome")),
        ("Mozilla/5.0 (Windows NT 10.0; Win64) AppleWebKit Chrome/120 Safari/537 Edg/120",
         ("Windows", "Edge")),
        ("Mozilla/5.0 (iPhone; CPU iPhone OS 17_0) AppleWebKit Version/17 Safari/604",
         ("iOS", "Safari")),
        ("Mozilla/5.0 (Macintosh; Intel Mac OS X) AppleWebKit Version/17 Safari/605",
         ("macOS", "Safari")),
        ("Mozilla/5.0 (X11; Linux x86_64; rv:121) Gecko Firefox/121",
         ("Linux", "Firefox")),
        ("", ("Unknown OS", "Browser")),
    ],
)
def test_parse_user_agent_os_and_browser_only(ua, want):
    assert parse_user_agent(ua) == want


def test_host_address_detection():
    assert is_host_address("127.0.0.1")
    assert is_host_address("::1")
    assert is_host_address("192.168.1.10", {"192.168.1.10"})
    assert not is_host_address("192.168.1.30", {"192.168.1.10"})
    assert not is_host_address("testclient", {"192.168.1.10"})
    assert not is_host_address(None)


def test_device_expiry_window():
    from app.db import RefreshToken

    now = datetime.now(UTC).replace(tzinfo=None)
    fresh = RefreshToken(
        id=str(uuid.uuid4()), user_id="u", token_hash="x",
        expires_at=now + timedelta(days=30), last_seen_at=now,
        created_at=now, is_revoked=False,
    )
    stale = RefreshToken(
        id=str(uuid.uuid4()), user_id="u", token_hash="y",
        expires_at=now + timedelta(days=30),
        last_seen_at=now - timedelta(minutes=10),
        created_at=now - timedelta(days=1), is_revoked=False,
    )
    assert device_is_connected(fresh)
    assert not device_is_connected(stale)


def test_devices_hide_host_and_stale_and_show_labels(client, monkeypatch):
    _, admin, _ = _register(
        client, "owner",
        ua="Mozilla/5.0 (Linux; Android 14) Chrome/120 Mobile Safari/537",
    )
    # App client with a device name.
    _register(client, "app", ua="NEXUSApp/1.0", device_name="Yousef tablet")
    devices = client.get("/lan/devices", headers=admin).json()["devices"]
    names = {d["name"] for d in devices}
    assert "Android · Chrome" in names
    assert "Yousef tablet" in names

    # Pretend the test client is the host itself: list empties, the
    # audit view still shows the sessions.
    monkeypatch.setattr(lan_manager, "lan_ipv4_addresses", lambda: ["testclient"])
    assert client.get("/lan/devices", headers=admin).json()["devices"] == []
    audit = client.get(
        "/lan/devices?include_inactive=true", headers=admin
    ).json()["devices"]
    assert len(audit) == 2


def test_heartbeat_keeps_device_listed(client):
    _, admin, _ = _register(client, "owner")
    assert client.post("/lan/heartbeat", headers=admin).status_code == 200
    assert client.post("/lan/heartbeat").status_code in (401, 403)


# ----------------------------------------------------------------- https


def test_tls_certificate_generated_reused_and_covers_ips(tmp_path, monkeypatch):
    monkeypatch.setenv("NEXUS_LAN_SETTINGS_FILE", str(tmp_path / "lan.json"))
    cert, key, fingerprint = lan_manager.ensure_tls_certificate(["192.168.1.10"])
    assert cert.exists() and key.exists()
    assert len(fingerprint) == 64
    assert (key.stat().st_mode & 0o777) == 0o600
    cert2, _key2, fingerprint2 = lan_manager.ensure_tls_certificate(["192.168.1.10"])
    assert cert2 == cert and fingerprint2 == fingerprint  # reused
    # A new LAN IP regenerates so the SAN covers it.
    _c, _k, fingerprint3 = lan_manager.ensure_tls_certificate(["192.168.1.99"])
    assert fingerprint3 != fingerprint


def test_lan_https_start_serves_tls_and_persists(client, lan_isolated, monkeypatch):
    _, admin, _ = _register(client, "owner")
    monkeypatch.setattr(lan_manager, "lan_ipv4_addresses", lambda: ["192.168.1.10"])
    port = _free_port()
    r = client.post(
        "/lan/start", json={"port": port, "https": True}, headers=admin
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["https"] is True and body["scheme"] == "https"
    assert body["urls"] == [f"https://192.168.1.10:{port}"]
    assert len(body["cert_fingerprint"]) == 64
    assert json.loads(lan_isolated.read_text()) == {
        "enabled": True, "port": port, "https": True,
    }
    # Real TLS handshake against the listener (self-signed: no verify,
    # fingerprint above is the verification path).
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    with urllib.request.urlopen(
        f"https://127.0.0.1:{port}/health", timeout=5, context=ctx
    ) as resp:
        assert resp.status == 200
        assert "strict-transport-security" in {k.lower() for k in resp.headers}
    assert client.post("/lan/stop", headers=admin).status_code == 200
    assert json.loads(lan_isolated.read_text())["https"] is True


# ----------------------------------------------------------- data file


def test_project_data_file_written_without_secrets(client, tmp_path, monkeypatch):
    monkeypatch.setenv("NEXUS_PROJECTS_DIR", str(tmp_path / "projects"))
    instance_file = tmp_path / "data" / "nexus-data.json"
    monkeypatch.setenv("NEXUS_DATA_FILE", str(instance_file))
    _, admin, _ = _register(client, "owner")
    company = client.post("/companies", json={"name": "Co"}, headers=admin).json()
    project = client.post(
        "/projects",
        json={"name": "Return To Me", "company_id": company["id"]},
        headers=admin,
    )
    assert project.status_code == 201, project.text
    folder = project.json()["folder_path"]

    from pathlib import Path

    project_file = Path(folder) / "data" / "nexus-data.json"
    assert project_file.exists()
    snapshot = json.loads(project_file.read_text())
    assert snapshot["kind"] == "project"
    assert snapshot["project"]["name"] == "Return To Me"
    assert snapshot["company"]["name"] == "Co"
    assert snapshot["contains_secrets"] is False
    raw = project_file.read_text()
    for forbidden in ("hashed_password", "password123", "secret_ref", "api_key"):
        assert forbidden not in raw
    assert (project_file.stat().st_mode & 0o777) == 0o600

    assert instance_file.exists()
    instance = json.loads(instance_file.read_text())
    assert [p["name"] for p in instance["projects"]] == ["Return To Me"]
    assert [c["name"] for c in instance["companies"]] == ["Co"]

    # On-demand refresh endpoint.
    r = client.post(f"/projects/{project.json()['id']}/data-file", headers=admin)
    assert r.status_code == 200, r.text
    assert r.json()["written"] is True
    assert r.json()["relative_path"] == "data/nexus-data.json"
