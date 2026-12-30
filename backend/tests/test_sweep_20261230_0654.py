"""Regressions from the 2026-12-30 06:54 real-use backend sweep.

Memory secret detection, both directions:
1. A GCP service-account fragment ``"private_key_id": "<40 hex>"``
   was stored: the bare value is git-SHA-shaped (exempt), and the
   label was not a keyword. private_key/private_key_id assignments
   are now refused.
2. A labeled file checksum (``sha256 <64 hex>``, release
   SHA256SUMS style) was rejected as a generic long token. A hex
   digest explicitly labeled sha256/md5/checksum/digest now passes;
   the same digest unlabeled still counts (64-char private keys).
"""

import itertools

from app.memory.service import contains_secret

_counter = itertools.count(1)

SHA256 = "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"
MD5 = "d41d8cd98f00b204e9800998ecf8427e"
KEY_ID = "0123456789abcdef0123456789abcdef01234567"


def test_private_key_id_assignment_refused():
    assert contains_secret(f'"private_key_id": "{KEY_ID}"')
    assert contains_secret(f"private_key_id = {KEY_ID}")
    assert contains_secret("private_key: abcdef1234567890")
    assert contains_secret("private-key-id: abcdef1234567890")


def test_private_key_prose_still_passes():
    assert not contains_secret("the private key is stored in the vault")
    assert not contains_secret("rotate the private key every year")


def test_labeled_checksum_passes():
    assert not contains_secret(f"sha256 {SHA256} empty file")
    assert not contains_secret(f"SHA-256: {SHA256}")
    assert not contains_secret(f"checksum={SHA256}")
    assert not contains_secret(f"md5 {MD5} of the installer")


def test_unlabeled_long_hex_still_refused():
    assert contains_secret(f"note {SHA256} here")
    assert contains_secret(f"0x{SHA256}")
    assert contains_secret(f"digest of thoughts {MD5} more text here ok")


def _setup(client):
    n = next(_counter)
    client.post(
        "/auth/register",
        json={"email": f"sweep0654-{n}@example.com", "password": "password123"},
    )
    login = client.post(
        "/auth/login",
        data={"username": f"sweep0654-{n}@example.com", "password": "password123"},
    )
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
    cid = client.post(
        "/companies", json={"name": f"Sweep0654-{n}"}, headers=headers
    ).json()["id"]
    return headers, cid


def test_memory_api_refuses_private_key_id(client):
    headers, cid = _setup(client)
    r = client.post(
        f"/memory?company_id={cid}",
        json={
            "title": "gcp fragment",
            "content": f'"private_key_id": "{KEY_ID}"',
            "scope": "company",
            "company_id": cid,
        },
        headers=headers,
    )
    assert r.status_code == 400


def test_memory_api_accepts_labeled_sha256(client):
    headers, cid = _setup(client)
    r = client.post(
        f"/memory?company_id={cid}",
        json={
            "title": "release checksum",
            "content": f"sha256 {SHA256} for the empty file",
            "scope": "company",
            "company_id": cid,
        },
        headers=headers,
    )
    assert r.status_code in (200, 201)
