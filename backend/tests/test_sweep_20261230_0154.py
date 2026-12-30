"""Regressions from the 2026-12-30 01:54 real-use backend sweep.

Memory secret detection missed more shapes that could be stored as
company memory (and later injected into prompts): OPENSSH/PGP/ENCRYPTED
private-key headers (only RSA/EC/DSA matched), passwords embedded in
URLs (``postgres://user:pass@host``), GitLab PATs, ``pwd``/``passwd``
assignments, dotted ``api.key`` and Luhn-valid payment-card numbers.
It also false-positived on benign UUIDs and long hyphenated filename
slugs via the generic 32-char rule. Both directions are pinned here.
"""

import itertools

from app.memory.service import contains_secret

_counter = itertools.count(1)


def test_private_key_header_variants_detected():
    assert contains_secret("-----BEGIN " + "OPENSSH PRIVATE KEY-----")
    assert contains_secret("-----BEGIN " + "PGP PRIVATE KEY BLOCK-----")
    assert contains_secret("-----BEGIN " + "ENCRYPTED PRIVATE KEY-----")
    assert contains_secret("-----BEGIN " + "RSA PRIVATE KEY-----")
    assert not contains_secret("-----BEGIN PUBLIC KEY-----")
    assert not contains_secret("-----BEGIN CERTIFICATE-----")


def test_url_embedded_password_and_basic_auth_detected():
    assert contains_secret("db postgres://admin:Sup3rSecret99@db.internal:5432/prod")
    assert contains_secret("https://user:Sup3rSecret99@example.com/path")
    assert contains_secret("Authorization: Basic dXNlcjpzdXBlcnNlY3JldHBhc3N3b3Jk")
    assert not contains_secret("see https://example.com/some/long/path/here")
    assert not contains_secret("docs at https://user@example.com/guide")


def test_more_keyword_and_token_shapes_detected():
    assert contains_secret("gl" + "pat-" + "1234567890abcdefghij")
    assert contains_secret("pwd = Sup3rSecret99xyz")
    assert contains_secret("passwd: Sup3rSecret99xyz")
    assert contains_secret("passphrase = correcthorsebattery")
    assert contains_secret("api.key = abc123XYZ789long")
    # Built dynamically so no literal provider-key pattern sits in the
    # repo (GitHub push protection flags even fake test keys).
    stripe_like = "sk_" + "live_" + "51H7exampleStripeKey1234567890"
    assert contains_secret(stripe_like)


def test_payment_card_luhn_detected():
    assert contains_secret("card 4242 4242 4242 4242 exp 12/28")
    assert contains_secret("card 4242424242424242")
    # Luhn-invalid digit groups (order numbers etc.) stay allowed.
    assert not contains_secret("order 1234 5678 9012 3456 shipped")


def test_uuid_and_slug_no_longer_false_positive():
    assert not contains_secret("request 123e4567-e89b-12d3-a456-426614174000 done")
    assert not contains_secret(
        "see quarterly-business-review-presentation-final-v2.pdf"
    )
    # A random-looking long token is still refused.
    assert contains_secret("value a1B2c3D4e5F6g7H8i9J0k1L2m3N4o5P6 here")


def _register(client):
    n = next(_counter)
    r = client.post(
        "/auth/register",
        json={"email": f"sweep0154_{n}@example.com", "password": "password123"},
    )
    assert r.status_code in (200, 201), r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def test_memory_create_rejects_new_shapes_allows_uuid(client):
    h = _register(client)
    cid = client.post("/companies", json={"name": "Secret Co 0154"}, headers=h).json()["id"]
    for content in (
        "-----BEGIN " + "OPENSSH PRIVATE KEY-----",
        "postgres://admin:Sup3rSecret99@db.internal/prod",
        "card 4242 4242 4242 4242",
    ):
        r = client.post(
            f"/memory?company_id={cid}",
            json={"title": "note", "content": content, "scope": "company",
                  "company_id": cid},
            headers=h,
        )
        assert r.status_code in (400, 403, 422), (content, r.text)
    r = client.post(
        f"/memory?company_id={cid}",
        json={"title": "note", "scope": "company", "company_id": cid,
              "content": "request 123e4567-e89b-12d3-a456-426614174000 done"},
        headers=h,
    )
    assert r.status_code in (200, 201), r.text
