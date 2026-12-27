"""Auth rate limiting: only FAILED attempts count, success clears.

Regression coverage for the fresh-install lockout: register used to
record every attempt (including the successful first registration and
closed/duplicate re-submits) against the 5-per-15-minutes login cap,
and a successful login did not clear earlier failures, so one later
typo could lock the owner out with the correct password.
"""

import uuid

from app.config import settings


def _email(tag):
    # Unique per call: the limiter is process-global across tests.
    return f"{tag}-{uuid.uuid4().hex[:10]}@example.com"


def _register(client, email, password="password123"):
    return client.post("/auth/register", json={"email": email, "password": password})


def _login(client, email, password="password123"):
    return client.post("/auth/login", data={"username": email, "password": password})


def test_validation_errors_and_register_success_do_not_count(client):
    email = _email("fresh")
    # Fumbling with a too-short password on a fresh install (422 from
    # input validation) must never eat the attempt budget.
    for _ in range(8):
        assert _register(client, email, "short").status_code == 422
    assert _register(client, email).status_code == 200
    # The successful registration itself is not counted either:
    # re-submitting the form (duplicate email) stays a clear 409,
    # never a 429, and login still works.
    for _ in range(8):
        r = _register(client, email)
        assert r.status_code == 409, r.text
        assert "Log in instead" in r.text
    assert _login(client, email).status_code == 200


def test_registration_stays_open_and_success_is_not_counted(client, monkeypatch):
    # Registration never closes: the legacy flag no longer gates it,
    # and successful registrations do not eat the failed-attempt cap.
    owner = _email("owner")
    assert _register(client, owner).status_code == 200
    monkeypatch.setattr(settings, "OPEN_REGISTRATION", False)
    for tag in ("tablet", "phone", "laptop"):
        assert _register(client, _email(tag)).status_code == 200
    assert _login(client, owner).status_code == 200


def test_login_success_clears_failed_attempts(client, monkeypatch):
    monkeypatch.setattr(settings, "MAX_LOGIN_ATTEMPTS", 3)
    email = _email("clear")
    assert _register(client, email).status_code == 200
    for _ in range(2):
        assert _login(client, email, "wrongwrong").status_code == 401
    assert _login(client, email).status_code == 200
    # Without clearing, these two failures plus the earlier two would
    # exceed the cap of 3 and the correct password would get a 429.
    for _ in range(2):
        assert _login(client, email, "wrongwrong").status_code == 401
    assert _login(client, email).status_code == 200


def test_login_lockout_after_consecutive_failures(client, monkeypatch):
    monkeypatch.setattr(settings, "MAX_LOGIN_ATTEMPTS", 3)
    email = _email("lockout")
    assert _register(client, email).status_code == 200
    for _ in range(3):
        assert _login(client, email, "wrongwrong").status_code == 401
    r = _login(client, email)  # correct password, but locked out
    assert r.status_code == 429, r.text
    assert int(r.headers["Retry-After"]) > 0
    assert "Too many failed attempts" in r.text
    assert "minute" in r.text


def test_register_failures_have_their_own_cap(client, monkeypatch):
    monkeypatch.setattr(settings, "MAX_REGISTER_ATTEMPTS", 3)
    email = _email("regcap")
    assert _register(client, email).status_code == 200
    for _ in range(3):
        assert _register(client, email).status_code == 409
    assert _register(client, email).status_code == 429
    # Register probing must not consume the login budget.
    assert _login(client, email).status_code == 200
