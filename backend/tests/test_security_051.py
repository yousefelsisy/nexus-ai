"""0.5.1 security fixes: registration closure, provider URL rules,
zip-bomb cap, SSRF CGNAT, sandbox output cap, refresh-token reuse."""

import io
import uuid
import zipfile

from app.config import settings


def _register(client, email=None):
    email = email or f"s51-{uuid.uuid4().hex[:10]}@example.com"
    return client.post("/auth/register", json={"email": email, "password": "password123"})


def test_registration_closed_after_first_user(client):
    assert _register(client).status_code == 200
    settings.OPEN_REGISTRATION = False
    try:
        r = _register(client)
        assert r.status_code == 403, r.text
    finally:
        settings.OPEN_REGISTRATION = True


def test_email_case_insensitive(client):
    email = f"Case-{uuid.uuid4().hex[:8]}@Example.com"
    assert _register(client, email).status_code == 200
    r = client.post(
        "/auth/login",
        data={"username": email.lower(), "password": "password123"},
    )
    assert r.status_code == 200, r.text


def test_refresh_reuse_revokes_family(client):
    r = _register(client)
    refresh = r.json()["refresh_token"]
    r2 = client.post("/auth/refresh", json={"refresh_token": refresh})
    assert r2.status_code == 200, r2.text
    new_refresh = r2.json()["refresh_token"]
    # Reusing the rotated token revokes everything, incl. the new one.
    assert client.post("/auth/refresh", json={"refresh_token": refresh}).status_code == 401
    assert client.post("/auth/refresh", json={"refresh_token": new_refresh}).status_code == 401


def test_provider_url_rules(client):
    headers = {"Authorization": f"Bearer {_register(client).json()['access_token']}"}
    for bad in (
        "http://api.example.com/v1",  # public http = plaintext key
        "https://api.openai.com@evil.example/v1",  # embedded credentials
        "ftp://example.com/v1",
        "not-a-url",
    ):
        r = client.post("/providers", json={"name": "x", "base_url": bad}, headers=headers)
        assert r.status_code in (400, 422), (bad, r.text)
    # First user is instance admin: local Ollama-style URL allowed.
    r = client.post(
        "/providers", json={"name": "local", "base_url": "http://127.0.0.1:11434/v1"}, headers=headers
    )
    assert r.status_code == 201, r.text
    # Second (non-admin) user cannot point a provider at private space.
    headers2 = {"Authorization": f"Bearer {_register(client).json()['access_token']}"}
    r = client.post(
        "/providers", json={"name": "sneaky", "base_url": "http://169.254.169.254/latest"}, headers=headers2
    )
    assert r.status_code in (400, 422), r.text


def test_zip_bomb_capped():
    from app.skills.service import extract_zip_skill

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("SKILL.md", "# x\n" + "A" * 2_000_000)
    try:
        extract_zip_skill(buf.getvalue())
        raise AssertionError("oversized SKILL.md accepted")
    except ValueError:
        pass


def test_ssrf_blocks_cgnat():
    from app.tools.builtins import _ssrf_blocked

    assert _ssrf_blocked("http://100.64.0.1/") is not None
    assert _ssrf_blocked("http://127.0.0.1:8000/") is not None
    assert _ssrf_blocked("http://169.254.169.254/") is not None


def test_sandbox_output_capped():
    from app.tools.sandbox import run_python_sandboxed

    result = run_python_sandboxed("print('x' * 1000000)")
    assert len(result["stdout"]) <= 200_000
