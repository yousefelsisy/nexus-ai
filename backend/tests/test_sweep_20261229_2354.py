"""Regressions from the 2026-12-29 23:54 real-use backend sweep.

Memory secret detection missed common secret shapes, so they could be
stored as company memory (and later injected into prompts): quoted
assignments (``api_key = '...'`` — the quote broke the value match),
the prose form (``my password is ...``), split keyword
(``pass word: ...``), AWS access key ids (AKIA/ASIA + 16 chars, below
the generic 32-char rule), Google API keys, GitHub fine-grained PATs
and JWTs. The patterns now cover those shapes while ordinary notes
and documentation phrasing ("password is required") stay allowed.
"""

import itertools

from app.memory.service import contains_secret

_counter = itertools.count(1)


def test_quoted_assignment_secrets_detected():
    assert contains_secret("api_key = 'abcdef123456'")
    assert contains_secret('api_key: "abcdef123456"')
    assert contains_secret("APIKEY=abcdef123456")


def test_prose_and_split_keyword_secrets_detected():
    assert contains_secret("my password is correcthorsebatterystaple")
    assert contains_secret("pass word: hunter2hunter")


def test_known_key_formats_detected():
    assert contains_secret("key AKIA" + "A" * 16 + " here")
    assert contains_secret("key ASIA" + "B" * 16 + " here")
    assert contains_secret("AIza" + "a" * 35)
    assert contains_secret("github_pat_" + "a" * 30)
    assert contains_secret("gho_" + "a" * 36)
    assert contains_secret("eyJ" + "a" * 12 + "." + "b" * 12 + ".sig")


def test_ordinary_notes_still_allowed():
    assert not contains_secret("This is a normal note about the project")
    assert not contains_secret("A password is required for login")
    assert not contains_secret("API documentation says to use REST")
    assert not contains_secret("The token budget for this month is fine")


def _register(client):
    n = next(_counter)
    email = f"sweep2354_{n}@example.com"
    r = client.post(
        "/auth/register", json={"email": email, "password": "password123"}
    )
    assert r.status_code in (200, 201), r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def test_memory_create_rejects_quoted_and_aws_secrets(client):
    h = _register(client)
    cid = client.post("/companies", json={"name": "Secret Co"}, headers=h).json()["id"]
    for content in (
        "note api_key = 'abcdef123456' end",
        "note AKIA" + "A" * 16 + " end",
    ):
        r = client.post(
            f"/memory?company_id={cid}",
            json={
                "title": "n",
                "content": content,
                "scope": "company",
                "company_id": cid,
            },
            headers=h,
        )
        assert r.status_code == 400, r.text
    r = client.post(
        f"/memory?company_id={cid}",
        json={
            "title": "n",
            "content": "weekly planning notes for the team",
            "scope": "company",
            "company_id": cid,
        },
        headers=h,
    )
    assert r.status_code in (200, 201), r.text
