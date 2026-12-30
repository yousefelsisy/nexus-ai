"""Regressions from the 2026-12-29 22:54 real-use backend sweep.

The archived-company freeze middleware answered 409 before any
authentication or membership check, so an unauthenticated caller (or
a signed-in outsider) probing a frozen company id learned that the
company exists and is archived, instead of the normal 401/404; the
same applied to whole-instance import/restore, where non-admins got
the freeze 409 instead of 401/403. The guard now only returns the
frozen response to callers who may already see the company (members
and instance admins; admins only for import/restore, signed-in
invite holders for invite join) and lets everyone else fall through
to the routers' normal auth answers. Authorized frozen writes still
409, reads and unarchive still work.
"""

import itertools

_counter = itertools.count(1)


def _register(client):
    n = next(_counter)
    email = f"sweep2254_{n}@example.com"
    r = client.post(
        "/auth/register", json={"email": email, "password": "password123"}
    )
    assert r.status_code in (200, 201), r.text
    tok = client.post(
        "/auth/login", data={"username": email, "password": "password123"}
    ).json()["access_token"]
    return {"Authorization": f"Bearer {tok}"}


def _archived_company(client, h):
    cid = client.post("/companies", json={"name": "Frozen Co"}, headers=h).json()["id"]
    invite = client.post(
        f"/companies/{cid}/invites", json={"role": "viewer"}, headers=h
    ).json()
    code = invite.get("code") or invite.get("invite", {}).get("code")
    r = client.post(f"/companies/{cid}/archive", json={}, headers=h)
    assert r.status_code == 200, r.text
    return cid, code


def test_frozen_write_still_409_for_owner(client):
    h = _register(client)
    cid, _ = _archived_company(client, h)
    r = client.post(
        f"/employees?company_id={cid}",
        json={"name": "X", "role": "Y"},
        headers=h,
    )
    assert r.status_code == 409, r.text
    # Reads and unarchive still work, then writes succeed again.
    assert client.get(f"/companies/{cid}", headers=h).status_code == 200
    r = client.patch(f"/companies/{cid}", json={"status": "active"}, headers=h)
    assert r.status_code == 200, r.text
    r = client.post(
        f"/employees?company_id={cid}",
        json={"name": "X", "role": "Y"},
        headers=h,
    )
    assert r.status_code == 201, r.text


def test_frozen_write_unauthenticated_gets_401_not_409(client):
    h = _register(client)
    cid, _ = _archived_company(client, h)
    r = client.post(
        f"/employees?company_id={cid}", json={"name": "X", "role": "Y"}
    )
    assert r.status_code == 401, r.text
    r = client.post(
        f"/employees?company_id={cid}",
        json={"name": "X", "role": "Y"},
        headers={"Authorization": "Bearer garbage"},
    )
    assert r.status_code == 401, r.text


def test_frozen_write_outsider_gets_404_not_409(client):
    h = _register(client)
    cid, _ = _archived_company(client, h)
    outsider = _register(client)
    r = client.post(
        f"/employees?company_id={cid}",
        json={"name": "X", "role": "Y"},
        headers=outsider,
    )
    assert r.status_code in (403, 404), r.text
    assert "archived" not in r.text.lower()


def test_import_freeze_only_for_admins(client):
    h = _register(client)
    _archived_company(client, h)
    files = {"file": ("x.zip", b"junk", "application/zip")}
    # Anonymous and non-admin callers get auth answers, not the freeze.
    assert client.post("/updates/import", files=files).status_code == 401
    outsider = _register(client)
    r = client.post("/updates/import", files=files, headers=outsider)
    assert r.status_code == 403, r.text
    assert "archived" not in r.text.lower()


def test_invite_join_frozen_signed_in_409_anonymous_401(client):
    h = _register(client)
    _, code = _archived_company(client, h)
    assert code
    joiner = _register(client)
    r = client.post(
        "/companies/invites/join", json={"code": code}, headers=joiner
    )
    assert r.status_code == 409, r.text
    r = client.post("/companies/invites/join", json={"code": code})
    assert r.status_code == 401, r.text
