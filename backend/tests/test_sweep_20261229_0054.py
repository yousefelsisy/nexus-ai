"""Regressions from the 2026-12-29 00:54 real-use backend sweep.

A filesystem grant folder containing an embedded null byte reached
Path.resolve() in grant validation and returned a 500 (ValueError:
embedded null byte) on both grant create and grant edit, instead of
a clean 422.
"""


def _register(client, email):
    r = client.post("/auth/register", json={"email": email, "password": "password123"})
    assert r.status_code in (200, 201), r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def test_filesystem_grant_null_byte_path_is_422_not_500(client):
    h = _register(client, "grant_null_0054@example.com")
    cid = client.post("/companies", json={"name": "GrantNullCo0054"}, headers=h).json()["id"]
    eid = client.post(
        f"/employees?company_id={cid}",
        json={"name": "Nul", "role": "Dev"},
        headers=h,
    ).json()["id"]
    bad = {"access": "restricted", "paths": ["/tmp/\x00x"]}
    r = client.post(
        f"/tools/grants?company_id={cid}",
        json={"employee_id": eid, "tool_name": "filesystem.read", "constraints": bad},
        headers=h,
    )
    assert r.status_code == 422, r.text
    r = client.post(
        f"/tools/grants?company_id={cid}",
        json={
            "employee_id": eid,
            "tool_name": "filesystem.read",
            "constraints": {"access": "restricted", "paths": ["/tmp"]},
        },
        headers=h,
    )
    assert r.status_code == 201, r.text
    gid = r.json()["id"]
    r = client.patch(
        f"/tools/grants/{gid}?company_id={cid}", json={"constraints": bad}, headers=h
    )
    assert r.status_code == 422, r.text
    # The stored grant is unchanged by the rejected edit.
    grants = client.get(f"/tools/grants?company_id={cid}", headers=h).json()
    mine = [g for g in grants if g["id"] == gid]
    assert mine and "/tmp" in (mine[0]["constraints"] or "")


def test_stale_data_race_is_404_not_500():
    """Update-vs-delete race (board card move vs delete) raised
    SQLAlchemy StaleDataError unhandled -> 500. It now maps to 404."""
    import asyncio
    import json as _json

    from sqlalchemy.orm.exc import StaleDataError

    from app.errors import stale_data_exception_handler

    resp = asyncio.run(
        stale_data_exception_handler(None, StaleDataError("row gone"))
    )
    assert resp.status_code == 404
    assert _json.loads(resp.body)["error"]["code"] == "not_found"
