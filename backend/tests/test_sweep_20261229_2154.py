"""Regressions from the 2026-12-29 21:54 real-use backend sweep.

Importing an empty/whitespace SKILL.md (zip, markdown paste, or
frontmatter with no body) created a blank skill literally named
"skill" with zero instructions, even though manual creation requires
instructions. Whitespace-only manual instructions and PATCHing
instructions to empty slipped through the same gap. All creation
paths now reject empty instructions; real skills (incl. Arabic and
BOM-prefixed files) still import.
"""

import io
import itertools
import zipfile

_counter = itertools.count(1)


def _setup(client):
    n = next(_counter)
    email = f"sweep2154_{n}@example.com"
    client.post("/auth/register", json={"email": email, "password": "password123"})
    tok = client.post(
        "/auth/login", data={"username": email, "password": "password123"}
    ).json()["access_token"]
    h = {"Authorization": f"Bearer {tok}"}
    cid = client.post("/companies", json={"name": "Co"}, headers=h).json()["id"]
    return h, cid


def _zip_skill(text: bytes) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("SKILL.md", text)
    return buf.getvalue()


def test_import_zip_empty_skill_rejected(client):
    h, cid = _setup(client)
    for payload in (b"", b"   \n\n  ", b"---\nname: fm-only\ndescription: d\n---\n"):
        r = client.post(
            f"/skills/import-zip?company_id={cid}",
            files={"file": ("s.zip", _zip_skill(payload), "application/zip")},
            headers=h,
        )
        assert r.status_code == 422, r.text
    lib = client.get(f"/skills?company_id={cid}", headers=h).json()
    assert not any(s["name"] == "skill" for s in lib)


def test_import_markdown_empty_skill_rejected(client):
    h, cid = _setup(client)
    for content in ("", "  \n ", "---\nname: md-only\n---\n"):
        r = client.post(
            "/skills/import",
            json={"company_id": cid, "kind": "markdown", "content": content},
            headers=h,
        )
        assert r.status_code == 422, r.text


def test_manual_whitespace_instructions_rejected(client):
    h, cid = _setup(client)
    r = client.post(
        "/skills",
        json={"company_id": cid, "name": "blank", "instructions": "   "},
        headers=h,
    )
    assert r.status_code == 422, r.text


def test_patch_instructions_to_empty_rejected(client):
    h, cid = _setup(client)
    r = client.post(
        "/skills",
        json={"company_id": cid, "name": "real", "instructions": "Do the thing."},
        headers=h,
    )
    assert r.status_code == 201, r.text
    sid = r.json()["id"]
    for bad in ("", "   "):
        r = client.patch(
            f"/skills/{sid}?company_id={cid}", json={"instructions": bad}, headers=h
        )
        assert r.status_code == 422, r.text
    # A real edit still works, and omitting instructions is fine.
    r = client.patch(
        f"/skills/{sid}?company_id={cid}",
        json={"instructions": "Do it better."},
        headers=h,
    )
    assert r.status_code == 200 and r.json()["instructions"] == "Do it better."
    r = client.patch(f"/skills/{sid}?company_id={cid}", json={"enabled": False}, headers=h)
    assert r.status_code == 200, r.text


def test_real_skill_imports_still_work(client):
    h, cid = _setup(client)
    md = "---\nname: arabic-pro\ndescription: دعم\n---\nكن مهذبًا وصبورًا."
    r = client.post(
        "/skills/import",
        json={"company_id": cid, "kind": "markdown", "content": md},
        headers=h,
    )
    assert r.status_code == 201, r.text
    bom = b"\xef\xbb\xbf---\nname: bom-skill\ndescription: d\n---\nReal instructions."
    r = client.post(
        f"/skills/import-zip?company_id={cid}",
        files={"file": ("s.zip", _zip_skill(bom), "application/zip")},
        headers=h,
    )
    assert r.status_code == 201, r.text
    assert r.json()["name"] == "bom-skill"
