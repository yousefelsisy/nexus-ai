from fastapi.testclient import TestClient
from app.main import app

client = TestClient(app, raise_server_exceptions=False, base_url="http://127.0.0.1")

def test_cors_allows_localhost_frontend():
    r = client.get("/health", headers={"Origin": "http://127.0.0.1:5173"})
    assert r.headers.get("access-control-allow-origin") == "http://127.0.0.1:5173"

def test_cors_preflight_localhost():
    r = client.options("/auth/me", headers={
        "Origin": "http://localhost:5173",
        "Access-Control-Request-Method": "GET",
        "Access-Control-Request-Headers": "authorization",
    })
    assert r.status_code == 200
    assert r.headers.get("access-control-allow-origin") == "http://localhost:5173"

def test_cors_rejects_public_origin():
    r = client.get("/health", headers={"Origin": "https://evil.example.com"})
    assert "access-control-allow-origin" not in r.headers
