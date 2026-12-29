"""Provider list filtering for another user's company.

Employee save only accepts a provider owned by the company owner,
but the employee form listed the caller's own providers, so a
company admin (or the instance admin) in someone else's company
was offered providers that then failed save with 403, while the
company owner's usable providers never appeared.
"""

import itertools

_counter = itertools.count(1)


def _user(client, tag):
    n = next(_counter)
    email = f"provfilter_{tag}_{n}@example.com"
    client.post("/auth/register", json={"email": email, "password": "password123"})
    r = client.post("/auth/login", data={"username": email, "password": "password123"})
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def _provider(client, headers, name):
    r = client.post(
        "/providers",
        json={"name": name, "base_url": "https://api.example.com/v1", "secret": "sk-filter-secret"},
        headers=headers,
    )
    assert r.status_code == 201, r.text
    return r.json()["id"]


def test_company_scoped_list_returns_only_usable_providers(client):
    # A throwaway first account so the company owner below is not
    # the instance admin; the admin case is covered separately.
    instance_admin = _user(client, "instanceadmin")
    owner = _user(client, "owner")
    cid = client.post("/companies", json={"name": "Filter Co"}, headers=owner).json()["id"]
    owner_provider = _provider(client, owner, "Owner Provider")

    admin = _user(client, "admin")
    admin_provider = _provider(client, admin, "Admin Provider")
    code = client.post(
        f"/companies/{cid}/invites", json={"role": "admin"}, headers=owner
    ).json()["code"]
    assert client.post(
        "/companies/invites/join", json={"code": code}, headers=admin
    ).status_code == 200

    # Unscoped list stays the caller's own providers.
    own = client.get("/providers", headers=admin).json()
    assert [p["id"] for p in own] == [admin_provider]

    # Company-scoped list is exactly what employee save accepts:
    # the company owner's provider, not the admin's own.
    scoped = client.get(f"/providers?company_id={cid}", headers=admin)
    assert scoped.status_code == 200, scoped.text
    assert [p["id"] for p in scoped.json()] == [owner_provider]
    assert "sk-filter-secret" not in scoped.text

    # And that provider really saves on an employee in the company,
    # while the admin's own provider is the 403 the form used to hit.
    r = client.post(
        f"/employees?company_id={cid}",
        json={
            "name": "Usable",
            "role": "Dev",
            "provider_connection_id": owner_provider,
            "provider_model_id": "m1",
        },
        headers=admin,
    )
    assert r.status_code == 201, r.text
    r = client.post(
        f"/employees?company_id={cid}",
        json={
            "name": "Unusable",
            "role": "Dev",
            "provider_connection_id": admin_provider,
            "provider_model_id": "m1",
        },
        headers=admin,
    )
    assert r.status_code == 403, r.text

    # The instance admin in another user's company gets the same
    # usable list, not their own providers.
    scoped = client.get(f"/providers?company_id={cid}", headers=instance_admin)
    assert [p["id"] for p in scoped.json()] == [owner_provider]


def test_company_scoped_list_requires_admin(client):
    owner = _user(client, "owner2")
    cid = client.post("/companies", json={"name": "Filter Co 2"}, headers=owner).json()["id"]
    _provider(client, owner, "Owner Provider 2")

    member = _user(client, "member")
    code = client.post(
        f"/companies/{cid}/invites", json={"role": "member"}, headers=owner
    ).json()["code"]
    assert client.post(
        "/companies/invites/join", json={"code": code}, headers=member
    ).status_code == 200
    assert client.get(f"/providers?company_id={cid}", headers=member).status_code == 403

    outsider = _user(client, "outsider")
    assert client.get(f"/providers?company_id={cid}", headers=outsider).status_code == 404
    assert client.get(
        "/providers?company_id=no-such-company", headers=owner
    ).status_code == 404
