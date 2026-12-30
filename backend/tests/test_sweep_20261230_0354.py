"""Regressions from the 2026-12-30 03:54 real-use backend sweep.

1. Memory secret detection still accepted several credential shapes:
   PyPI tokens, mod-97-valid IBANs, AWS-secret-shaped 40-char tokens,
   Azure ``AccountKey=`` connection strings, Slack webhook URLs,
   JDBC ``?password=`` parameters and ``Set-Cookie`` session values.
2. Skill ZIP import matched any entry *ending* in ``skill.md``, so a
   macOS ``__MACOSX/._SKILL.md`` AppleDouble sidecar listed before the
   real ``SKILL.md`` was imported instead, producing a blank skill
   named "skill"; ``notskill.md`` also qualified.
"""

import io
import itertools
import zipfile

from app.memory.service import contains_secret
from app.skills.service import extract_zip_skill

_counter = itertools.count(1)


def test_more_secret_shapes_detected():
    assert contains_secret("pypi-" + "AgEIcHlwaS5vcmcCJDY5ZmY5")
    assert contains_secret("Account" + "Key=" + "abcDEF1234567890+/abcDEF1234567890+/ab==")
    assert contains_secret(
        "https://hooks." + "slack.com/services/T00000000/B00000000/"
        + "X" * 24
    )
    assert contains_secret(
        "jdbc:mysql://db.example.com:3306/app?user=root&password=Sup3rPass99"
    )
    assert contains_secret(
        "Set-Cookie: session=abc123def456ghi789jkl012; HttpOnly"
    )
    # AWS secret access key shape (40 chars, slashes, mixed case).
    assert contains_secret("wJalrXUtnFEMI/" + "K7MDENG/bPxRfiCYEXAMPLEKEY")


def test_iban_mod97_detected_lookalikes_allowed():
    assert contains_secret("DE89370400440532013000")
    assert contains_secret("DE89 3704 0044 0532 0130 00")
    # Check digits wrong -> not an IBAN, stays allowed.
    assert not contains_secret("DE00 3704 0044 0532 0130 00")
    assert not contains_secret("order 1234567890123 shipped")
    assert not contains_secret("call +20 100 123 4567 tomorrow")


def test_aws_secret_shape_no_url_false_positive():
    assert not contains_secret("see https://example.com/some/long/path/here")
    assert not contains_secret("docs at https://example.com/guide/setup")


def _zip(entries):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for name, data in entries:
            z.writestr(name, data)
    return buf.getvalue()


_GOOD = b"---\nname: real-skill\ndescription: d\n---\nDo the real thing."


def test_skill_zip_ignores_macosx_sidecar():
    text, extra = extract_zip_skill(
        _zip([("__MACOSX/._SKILL.md", b"junk"), ("SKILL.md", _GOOD)])
    )
    assert "real-skill" in text
    assert "junk" not in extra


def test_skill_zip_requires_exact_basename():
    try:
        extract_zip_skill(_zip([("notskill.md", _GOOD)]))
    except ValueError as e:
        assert "No SKILL.md" in str(e)
    else:
        raise AssertionError("notskill.md must not qualify as SKILL.md")


def test_skill_zip_prefers_root_over_nested():
    nested = b"---\nname: nested\ndescription: d\n---\nNested body."
    text, _ = extract_zip_skill(
        _zip([("sub/SKILL.md", nested), ("SKILL.md", _GOOD)])
    )
    assert "real-skill" in text


def _register(client):
    n = next(_counter)
    r = client.post(
        "/auth/register",
        json={"email": f"sweep0354_{n}@example.com", "password": "password123"},
    )
    assert r.status_code in (200, 201), r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def test_memory_create_rejects_new_shapes(client):
    h = _register(client)
    cid = client.post(
        "/companies", json={"name": "Secret Co 0354"}, headers=h
    ).json()["id"]
    for content in (
        "DE89 3704 0044 0532 0130 00",
        "pypi-" + "AgEIcHlwaS5vcmcCJDY5ZmY5",
        "wJalrXUtnFEMI/" + "K7MDENG/bPxRfiCYEXAMPLEKEY",
    ):
        r = client.post(
            f"/memory?company_id={cid}",
            json={
                "title": "note",
                "content": content,
                "scope": "company",
                "company_id": cid,
            },
            headers=h,
        )
        assert r.status_code == 400, (content, r.text)


def test_skill_zip_import_macosx_via_api(client):
    h = _register(client)
    cid = client.post(
        "/companies", json={"name": "Zip Co 0354"}, headers=h
    ).json()["id"]
    data = _zip([("__MACOSX/._SKILL.md", b"junk"), ("SKILL.md", _GOOD)])
    r = client.post(
        f"/skills/import-zip?company_id={cid}",
        files={"file": ("s.zip", data, "application/zip")},
        headers=h,
    )
    assert r.status_code == 201, r.text
    assert r.json()["name"] == "real-skill"
    assert "real thing" in r.json()["instructions"]
