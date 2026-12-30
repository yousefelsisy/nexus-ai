"""Regressions from the 2026-12-30 08:54 real-use backend sweep.

Memory secret detection missed two shapes that were stored verbatim
(201) in live use:
1. A GitLab runner authentication token (``glrt-`` + 20 chars) —
   only ``glpat-`` was covered, and the value is too short for the
   generic long-token rule. The other GitLab token families
   (gldt-/glsoat-/glcbt-/glagent-) are covered too.
2. A labeled crypto recovery phrase ("seed phrase: <12 words>").
   The label plus 8+ short words is now refused; prose about a
   seed phrase without an assignment still passes.
"""

import itertools

from app.memory.service import contains_secret

_counter = itertools.count(1)

SEED = (
    "legal winner thank year wave sausage worth useful "
    "legal winner thank yellow"
)


def test_gitlab_token_families_refused():
    assert contains_secret("runner " + "gl" + "rt-" + "abcdefghijklmnopqrst")
    assert contains_secret("deploy " + "gl" + "dt-" + "abcdefghijklmnopqrst")
    assert contains_secret("scim " + "gl" + "soat-" + "abcdefghijklmnopqrst")
    assert contains_secret("job " + "gl" + "cbt-" + "abcdefghijklmnopqrst")
    assert contains_secret("agent " + "gl" + "agent-" + "abcdefghijklmnopqrst")


def test_gitlab_lookalikes_still_pass():
    assert not contains_secret("the glrt- prefix means runner token")
    assert not contains_secret("glpat is the personal access token prefix")


def test_labeled_seed_phrase_refused():
    assert contains_secret(f"seed phrase: {SEED}")
    assert contains_secret(f"mnemonic = {SEED}")
    assert contains_secret(f"Recovery Phrase: {SEED}")


def test_seed_phrase_prose_still_passes():
    assert not contains_secret("the seed phrase is stored in the vault")
    assert not contains_secret("never share your recovery phrase with anyone")
    assert not contains_secret("seed phrase: stored offline in a safe place")


def _setup(client):
    n = next(_counter)
    client.post(
        "/auth/register",
        json={"email": f"sweep0854-{n}@example.com", "password": "password123"},
    )
    login = client.post(
        "/auth/login",
        data={"username": f"sweep0854-{n}@example.com", "password": "password123"},
    )
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
    company = client.post(
        "/companies", json={"name": f"Sweep0854 {n}"}, headers=headers
    ).json()
    return headers, company["id"]


def test_memory_create_refuses_glrt_and_seed_phrase(client):
    headers, cid = _setup(client)
    for content in ("gl" + "rt-" + "abcdefghijklmnopqrst", f"seed phrase: {SEED}"):
        r = client.post(
            "/memory",
            json={
                "company_id": cid,
                "title": "note",
                "content": content,
                "scope": "company",
            },
            headers=headers,
        )
        assert r.status_code == 400, r.text
    ok = client.post(
        "/memory",
        json={
            "company_id": cid,
            "title": "note",
            "content": "the seed phrase is stored in the vault",
            "scope": "company",
        },
        headers=headers,
    )
    assert ok.status_code == 201, ok.text
