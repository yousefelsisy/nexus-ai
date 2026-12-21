import time
from fastapi.testclient import TestClient
from app.main import app
from app.pairing import router as pairing

client = TestClient(app, raise_server_exceptions=False)

def _auth():
    email = f"pair{int(time.time()*1000)}@example.com"
    r = client.post("/auth/register", json={"email": email, "password": "Pairing-Test-123!"})
    if r.status_code != 200:
        r = client.post("/auth/login", data={"username": email, "password": "Pairing-Test-123!"})
    return {"Authorization": f"Bearer {r.json()['access_token']}"}

def test_pairing_token_payload_and_single_use_redeem():
    r = client.post("/pairing/token", headers=_auth())
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["expires_in"] == 300 and data["options"]
    opt = data["options"][0]
    assert opt["payload"] == f"nexus://pair?host={opt['host']}&port={opt['port']}&token={data['token']}"
    assert "<svg" in opt["qr_svg"]
    ok = client.post("/pairing/redeem", json={"token": data["token"]})  # loopback (USB) allowed
    assert ok.status_code == 200 and ok.json()["access_token"]
    again = client.post("/pairing/redeem", json={"token": data["token"]})
    assert again.status_code == 401  # single-use

def test_pairing_expired_and_invalid():
    assert client.post("/pairing/redeem", json={"token": "nope"}).status_code == 401
    r = client.post("/pairing/token", headers=_auth())
    token = r.json()["token"]
    import hashlib
    key = hashlib.sha256(token.encode()).hexdigest()
    uid, _ = pairing._tokens[key]
    pairing._tokens[key] = (uid, time.time() - 1)
    assert client.post("/pairing/redeem", json={"token": token}).status_code == 401

def test_pairing_requires_auth():
    assert client.post("/pairing/token").status_code in (401, 403)

def test_cors_null_origin_for_apk_webview():
    r = client.get("/health", headers={"Origin": "null"})
    assert r.headers.get("access-control-allow-origin") == "null"
