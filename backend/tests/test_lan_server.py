"""In-app LAN server: admin-only control, chosen port with 409 +
suggested free port, persisted settings, status URLs/QR/firewall/
warnings, device sessions from refresh tokens, disconnect revoking
both refresh and access (sid), new-device notification."""

import json
import socket
import urllib.request
import uuid

import pytest

from app.lan import manager as lan_manager
from app.lan.manager import manager


@pytest.fixture(autouse=True)
def lan_isolated(tmp_path, monkeypatch):
    """Settings go to a tmp file; the listener never leaks between tests."""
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


def _register(client, tag="admin", ua="TestBrowser/1.0"):
    email = f"{tag}-{uuid.uuid4().hex[:8]}@example.com"
    r = client.post(
        "/auth/register",
        json={"email": email, "password": "password123"},
        headers={"User-Agent": ua},
    )
    assert r.status_code == 200, r.text
    body = r.json()
    return email, {"Authorization": f"Bearer {body['access_token']}"}, body


def _login(client, email, ua):
    r = client.post(
        "/auth/login",
        data={"username": email, "password": "password123"},
        headers={"User-Agent": ua},
    )
    assert r.status_code == 200, r.text
    return r.json()


# --------------------------------------------------------------- authz


def test_lan_endpoints_require_auth(client):
    assert client.get("/lan/status").status_code in (401, 403)
    assert client.post("/lan/start", json={"port": 18080}).status_code in (401, 403)
    assert client.post("/lan/stop").status_code in (401, 403)
    assert client.get("/lan/devices").status_code in (401, 403)
    assert client.post("/lan/devices/x/disconnect").status_code in (401, 403)


def test_lan_endpoints_admin_only(client):
    _register(client, "owner")  # first account = instance admin
    _, member, _ = _register(client, "member")
    assert client.get("/lan/status", headers=member).status_code == 403
    assert client.post("/lan/start", json={"port": 18081}, headers=member).status_code == 403
    assert client.post("/lan/stop", headers=member).status_code == 403
    assert client.get("/lan/devices", headers=member).status_code == 403
    assert client.post("/lan/devices/x/disconnect", headers=member).status_code == 403
    assert not manager.running


def test_host_guard_still_applies(client):
    _, admin, _ = _register(client)
    r = client.get("/lan/status", headers={**admin, "Host": "evil.example.com"})
    assert r.status_code == 400


# --------------------------------------------------------------- status


def test_status_when_off(client):
    _, admin, _ = _register(client)
    r = client.get("/lan/status", headers=admin)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["running"] is False and body["enabled"] is False
    assert body["port"] is None
    assert body["saved_enabled"] is False and body["saved_port"] == 8000
    assert body["urls"] == [] and body["addresses"] == []
    assert "HTTP" in body["http_warning"]
    assert any("port forwarding" in w for w in body["warnings"])
    guidance = body["firewall_guidance"]
    assert "Private networks" in guidance["windows"]
    assert "ufw" in guidance["linux"]
    assert "Firewall" in guidance["macos"]


def test_settings_defaults_and_corrupt_file(client, lan_isolated):
    assert lan_manager.load_settings() == {"enabled": False, "port": 8000, "https": False}
    lan_isolated.write_text("{not json")
    assert lan_manager.load_settings() == {"enabled": False, "port": 8000, "https": False}
    lan_isolated.write_text(json.dumps({"enabled": True, "port": 80}))
    # Invalid saved port falls back to the default; enabled is honoured.
    assert lan_manager.load_settings() == {"enabled": True, "port": 8000, "https": False}


# ---------------------------------------------------------- start/stop


def test_start_stop_real_listener_and_persistence(client, lan_isolated, monkeypatch):
    _, admin, _ = _register(client)
    monkeypatch.setattr(lan_manager, "lan_ipv4_addresses", lambda: ["192.168.1.10"])
    port = _free_port()

    r = client.post("/lan/start", json={"port": port}, headers=admin)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["running"] is True and body["port"] == port and body["host"] == "0.0.0.0"
    assert body["urls"] == [f"http://192.168.1.10:{port}"]
    assert body["addresses"][0]["qr_svg"].lstrip().startswith("<?xml") or "<svg" in body["addresses"][0]["qr_svg"]
    assert str(port) in body["firewall_guidance"]["linux"]
    assert json.loads(lan_isolated.read_text()) == {"enabled": True, "port": port, "https": False}

    # The LAN listener really serves the same app: health open, data not.
    with urllib.request.urlopen(f"http://127.0.0.1:{port}/health", timeout=5) as resp:
        assert resp.status == 200
    try:
        urllib.request.urlopen(f"http://127.0.0.1:{port}/companies", timeout=5)
        raise AssertionError("private endpoint must require auth on LAN too")
    except urllib.error.HTTPError as exc:
        assert exc.code in (401, 403)

    # Same port again: idempotent. Different port: explicit 409.
    assert client.post("/lan/start", json={"port": port}, headers=admin).status_code == 200
    other = _free_port()
    r = client.post("/lan/start", json={"port": other}, headers=admin)
    assert r.status_code == 409 and r.json()["current_port"] == port

    r = client.post("/lan/stop", headers=admin)
    assert r.status_code == 200 and r.json()["running"] is False
    assert json.loads(lan_isolated.read_text()) == {"enabled": False, "port": port, "https": False}
    with pytest.raises(OSError):
        urllib.request.urlopen(f"http://127.0.0.1:{port}/health", timeout=2)
    # Stop is idempotent.
    assert client.post("/lan/stop", headers=admin).status_code == 200


def test_start_defaults_to_saved_port(client, lan_isolated):
    _, admin, _ = _register(client)
    port = _free_port()
    lan_isolated.write_text(json.dumps({"enabled": False, "port": port, "https": False}))
    r = client.post("/lan/start", json={}, headers=admin)
    assert r.status_code == 200 and r.json()["port"] == port
    client.post("/lan/stop", headers=admin)


def test_start_occupied_port_409_with_suggestion(client, lan_isolated):
    _, admin, _ = _register(client)
    blocker = socket.socket()
    blocker.bind(("0.0.0.0", 0))
    blocker.listen(1)
    port = blocker.getsockname()[1]
    try:
        r = client.post("/lan/start", json={"port": port}, headers=admin)
        assert r.status_code == 409, r.text
        body = r.json()
        assert body["error"] == "port_in_use" and body["port"] == port
        suggested = body["suggested_free_port"]
        assert suggested and suggested != port and 1024 <= suggested <= 65535
        assert lan_manager._port_free(suggested)
        assert not manager.running
        assert not lan_isolated.exists()  # failed start persists nothing
    finally:
        blocker.close()


@pytest.mark.parametrize("port", [0, 80, 1023, 65536, -1])
def test_start_rejects_out_of_range_ports(client, port):
    _, admin, _ = _register(client)
    r = client.post("/lan/start", json={"port": port}, headers=admin)
    assert r.status_code == 422
    assert not manager.running


def test_autostart_resumes_saved_enabled(client, lan_isolated, monkeypatch):
    from app.main import app

    port = _free_port()
    lan_isolated.write_text(json.dumps({"enabled": True, "port": port, "https": False}))
    assert manager.autostart(app) is True
    assert manager.running and manager.port == port
    manager.stop()
    # Disabled saved state / kill-switch env: no start.
    assert manager.autostart(app) is False
    lan_isolated.write_text(json.dumps({"enabled": True, "port": port, "https": False}))
    monkeypatch.setenv("NEXUS_DISABLE_LAN_AUTOSTART", "1")
    assert manager.autostart(app) is False
    assert not manager.running


def test_autostart_busy_port_does_not_crash(client, lan_isolated):
    from app.main import app

    blocker = socket.socket()
    blocker.bind(("0.0.0.0", 0))
    blocker.listen(1)
    try:
        lan_isolated.write_text(
            json.dumps({"enabled": True, "port": blocker.getsockname()[1]})
        )
        assert manager.autostart(app) is False
        assert manager.status()["last_error"]
    finally:
        blocker.close()


# -------------------------------------------------------------- devices


def test_devices_list_metadata(client):
    email, admin, _ = _register(client, ua="PhoneBrowser/2.0")
    r = client.get("/lan/devices", headers=admin)
    assert r.status_code == 200, r.text
    devices = r.json()["devices"]
    assert len(devices) == 1
    device = devices[0]
    assert device["user_email"] == email
    assert device["user_agent"] == "PhoneBrowser/2.0"
    assert device["ip_address"] == "testclient"  # TestClient client host
    assert device["created_at"] and device["last_seen_at"]
    assert device["active"] is True and device["is_revoked"] is False


def test_disconnect_revokes_refresh_and_access(client):
    email, admin, _first = _register(client, ua="Laptop/1.0")
    second = _login(client, email, ua="Phone/1.0")
    devices = client.get("/lan/devices", headers=admin).json()["devices"]
    assert len(devices) == 2
    phone = next(d for d in devices if d["user_agent"] == "Phone/1.0")

    r = client.post(f"/lan/devices/{phone['id']}/disconnect", headers=admin)
    assert r.status_code == 200, r.text
    assert r.json()["ok"] is True and r.json()["already_disconnected"] is False

    # Access token dies immediately (sid), refresh cannot rotate.
    phone_auth = {"Authorization": f"Bearer {second['access_token']}"}
    assert client.get("/auth/me", headers=phone_auth).status_code in (401, 403)
    r = client.post("/auth/refresh", json={"refresh_token": second["refresh_token"]})
    assert r.status_code in (401, 403)
    # The admin's own device is untouched: a disconnected device's
    # automatic refresh must not trigger the theft response and revoke
    # every session (only reuse of a rotated token does that).
    devices = client.get("/lan/devices", headers=admin)
    assert devices.status_code == 200, devices.text
    assert devices.json()["count"] == 1



def test_disconnect_idempotent_and_404(client):
    _, admin, _ = _register(client, ua="Laptop/1.0")
    device = client.get("/lan/devices", headers=admin).json()["devices"][0]
    # Disconnecting your own current device works; then auth is gone,
    # so verify idempotence/404 from a second admin-capable session is
    # impossible here — instead disconnect another user's device.
    _, member, _member_tokens = _register(client, "member", ua="MemberPhone/1.0")
    devices = client.get("/lan/devices", headers=admin).json()["devices"]
    member_device = next(d for d in devices if d["user_agent"] == "MemberPhone/1.0")
    r = client.post(f"/lan/devices/{member_device['id']}/disconnect", headers=admin)
    assert r.status_code == 200 and r.json()["already_disconnected"] is False
    r = client.post(f"/lan/devices/{member_device['id']}/disconnect", headers=admin)
    assert r.status_code == 200 and r.json()["already_disconnected"] is True
    assert client.post("/lan/devices/nope/disconnect", headers=admin).status_code == 404
    # Member is locked out on both tokens; admin device still listed.
    assert client.get("/auth/me", headers=member).status_code in (401, 403)
    remaining = client.get("/lan/devices", headers=admin).json()["devices"]
    assert [d["id"] for d in remaining] == [device["id"]]
    inactive = client.get("/lan/devices?include_inactive=true", headers=admin).json()["devices"]
    assert any(d["id"] == member_device["id"] and d["disconnected_at"] for d in inactive)


def test_refresh_rotation_keeps_device_and_access(client):
    _email, admin, first = _register(client, ua="Laptop/1.0")
    before = client.get("/lan/devices", headers=admin).json()["devices"][0]
    r = client.post(
        "/auth/refresh",
        json={"refresh_token": first["refresh_token"]},
        headers={"User-Agent": "Laptop/1.0"},
    )
    assert r.status_code == 200, r.text
    rotated = r.json()
    # Old access token survives rotation (no disconnected_at stamp).
    assert client.get("/auth/me", headers=admin).status_code == 200
    new_admin = {"Authorization": f"Bearer {rotated['access_token']}"}
    devices = client.get("/lan/devices", headers=new_admin).json()["devices"]
    assert len(devices) == 1
    assert devices[0]["id"] != before["id"]  # rotated row
    assert devices[0]["created_at"] == before["created_at"]  # same device age
    assert devices[0]["user_agent"] == "Laptop/1.0"


def test_new_device_notification(client):
    email, admin, _ = _register(client, ua="Laptop/1.0")
    company = client.post("/companies", json={"name": "Co"}, headers=admin)
    assert company.status_code in (200, 201), company.text
    cid = company.json()["id"]
    # Same device again: no notification.
    _login(client, email, ua="Laptop/1.0")
    notes = client.get(f"/companies/{cid}/notifications", headers=admin).json()["notifications"]
    assert not any(n["kind"] == "new_device" for n in notes)
    # New device: notification lands in the owned company.
    _login(client, email, ua="StrangerPhone/9.9")
    notes = client.get(f"/companies/{cid}/notifications", headers=admin).json()["notifications"]
    new_device = [n for n in notes if n["kind"] == "new_device"]
    assert len(new_device) == 1
    assert "testclient" in new_device[0]["body"]


def test_pairing_redeem_records_device(client):
    _, admin, _ = _register(client, ua="Laptop/1.0")
    token = client.post("/pairing/token", headers=admin).json()["token"]
    redeemed = client.post(
        "/pairing/redeem", json={"token": token}, headers={"User-Agent": "PairedPhone/1.0"}
    )
    assert redeemed.status_code == 200, redeemed.text
    devices = client.get("/lan/devices", headers=admin).json()["devices"]
    assert {d["user_agent"] for d in devices} == {"Laptop/1.0", "PairedPhone/1.0"}


# --------------------------------------------------------- schema sync


def test_sync_missing_columns_adds_device_meta(tmp_path):
    """Old databases (pre-metadata refresh_tokens) gain the columns via
    the startup column sync, no manual migration needed."""
    from sqlalchemy import create_engine, inspect, text

    from app import db as app_db

    engine = create_engine(f"sqlite:///{tmp_path}/old.db")
    with engine.begin() as conn:
        conn.execute(
            text(
                "CREATE TABLE refresh_tokens (id VARCHAR(36) PRIMARY KEY, "
                "user_id VARCHAR(36) NOT NULL, token_hash VARCHAR(255) NOT NULL, "
                "expires_at DATETIME NOT NULL, is_revoked BOOLEAN, created_at DATETIME)"
            )
        )
        added = app_db.sync_missing_columns(conn)
        cols = {c["name"] for c in inspect(conn).get_columns("refresh_tokens")}
    assert {"ip_address", "user_agent", "last_seen_at", "disconnected_at"} <= cols
    assert "refresh_tokens.ip_address" in added


def test_devices_mark_current_session(client):
    _, admin, _ = _register(client)
    r = client.get("/lan/devices", headers=admin)
    assert r.status_code == 200, r.text
    devices = r.json()["devices"]
    assert devices and devices[0]["current"] is True
    assert "ip_address" in devices[0] and "last_seen_at" in devices[0]


def test_pairing_token_points_at_running_lan_listener(client, monkeypatch):
    _, admin, _ = _register(client)
    port = _free_port()
    r = client.post("/lan/start", json={"port": port}, headers=admin)
    assert r.status_code == 200, r.text
    try:
        r = client.post("/pairing/token", headers=admin)
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["lan"] is True
        assert body["port"] == port
        assert all(o["port"] == port for o in body["options"])
        assert all(f"port={port}" in o["payload"] for o in body["options"])
    finally:
        client.post("/lan/stop", headers=admin)
