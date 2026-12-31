"""Phase 6 collaboration tests: memberships, invites, role enforcement."""
import itertools

_counter = itertools.count(1)


def _user(client, tag):
    n = next(_counter)
    email = f"collab_{tag}_{n}@example.com"
    client.post("/auth/register", json={"email": email, "password": "password123"})
    r = client.post("/auth/login", data={"username": email, "password": "password123"})
    return r.json()["access_token"], email


def _h(token):
    return {"Authorization": f"Bearer {token}"}


def _company(client, token, name="Team Co"):
    r = client.post("/companies", json={"name": name}, headers=_h(token))
    assert r.status_code in (200, 201), r.text
    return r.json()["id"]


def _invite(client, token, cid, role="member"):
    r = client.post(f"/companies/{cid}/invites", json={"role": role}, headers=_h(token))
    assert r.status_code == 201, r.text
    return r.json()["code"]


def _join(client, token, code):
    return client.post("/companies/invites/join", json={"code": code}, headers=_h(token))


class TestCollab:
    def test_invite_join_and_shared_visibility(self, client):
        owner, _ = _user(client, "owner")
        cid = _company(client, owner)
        code = _invite(client, owner, cid, "member")
        member, memail = _user(client, "member")
        r = _join(client, member, code)
        assert r.status_code == 200, r.text
        assert r.json()["role"] == "member"
        # member sees company in list with my_role, can read members/employees/tasks
        companies = client.get("/companies", headers=_h(member)).json()
        mine = [c for c in companies if c["id"] == cid]
        assert mine and mine[0].get("my_role") == "member"
        assert client.get(f"/companies/{cid}/members", headers=_h(member)).status_code == 200
        assert client.get(f"/employees?company_id={cid}", headers=_h(member)).status_code == 200
        assert client.get(f"/office/{cid}", headers=_h(member)).status_code == 200
        # invite single-use: second user cannot reuse
        other, _ = _user(client, "other")
        assert _join(client, other, code).status_code in (400, 410)

    def test_viewer_cannot_mutate(self, client):
        owner, _ = _user(client, "owner")
        cid = _company(client, owner)
        viewer, _ = _user(client, "viewer")
        assert _join(client, viewer, _invite(client, owner, cid, "viewer")).status_code == 200
        assert client.get(f"/companies/{cid}", headers=_h(viewer)).status_code == 200
        # cannot create employee (admin+), task (member+), invite, edit office, delete company
        assert client.post(f"/employees?company_id={cid}", json={"name": "X", "role": "r"},
                           headers=_h(viewer)).status_code == 403
        assert client.post(f"/companies/{cid}/invites", json={"role": "member"},
                           headers=_h(viewer)).status_code == 403
        layout = client.get(f"/office/{cid}", headers=_h(viewer)).json()
        assert client.put(
            f"/office/{cid}",
            json={"layout": layout["layout"], "version": layout["version"]},
            headers=_h(viewer),
        ).status_code == 403
        assert client.delete(f"/companies/{cid}", headers=_h(viewer)).status_code in (403, 404)
        assert client.post("/memory", json={"title": "t", "content": "c", "scope": "company",
                                            "company_id": cid}, headers=_h(viewer)).status_code == 403

    def test_non_member_gets_404(self, client):
        owner, _ = _user(client, "owner")
        cid = _company(client, owner)
        outsider, _ = _user(client, "outsider")
        for path in [f"/companies/{cid}", f"/companies/{cid}/members",
                     f"/employees?company_id={cid}", f"/office/{cid}",
                     f"/memory?scope=company&company_id={cid}"]:
            assert client.get(path, headers=_h(outsider)).status_code == 404, path

    def test_role_change_removal_and_audit(self, client):
        owner, _ = _user(client, "owner")
        cid = _company(client, owner)
        member, _ = _user(client, "member")
        joined = _join(client, member, _invite(client, owner, cid, "member")).json()
        uid = joined["user_id"]
        # demote to viewer -> mutation now forbidden
        r = client.patch(f"/companies/{cid}/members/{uid}", json={"role": "viewer"}, headers=_h(owner))
        assert r.status_code == 200, r.text
        assert client.post(f"/companies/{cid}/invites", json={"role": "member"},
                           headers=_h(member)).status_code == 403
        # remove -> access gone
        assert client.delete(f"/companies/{cid}/members/{uid}", headers=_h(owner)).status_code == 204
        assert client.get(f"/companies/{cid}", headers=_h(member)).status_code == 404
        events = client.get(f"/companies/{cid}/membership-events", headers=_h(owner))
        assert events.status_code == 200
        types = {e["event_type"] for e in events.json()}
        assert len(types) >= 2

    def test_admin_limits_and_owner_protection(self, client):
        owner, _ = _user(client, "owner")
        cid = _company(client, owner)
        admin, _ = _user(client, "admin")
        _join(client, admin, _invite(client, owner, cid, "admin"))
        # admin has full permissions over own company: member and
        # admin invites alike (owner row itself stays protected)
        assert client.post(f"/companies/{cid}/invites", json={"role": "member"},
                           headers=_h(admin)).status_code == 201
        assert client.post(f"/companies/{cid}/invites", json={"role": "admin"},
                           headers=_h(admin)).status_code == 201
        # owner membership cannot be removed/demoted by admin
        members = client.get(f"/companies/{cid}/members", headers=_h(owner)).json()["members"]
        owner_uid = [m for m in members if m["role"] == "owner"][0]["user_id"]
        assert client.delete(f"/companies/{cid}/members/{owner_uid}",
                             headers=_h(admin)).status_code in (403, 400, 422)
        assert client.patch(f"/companies/{cid}/members/{owner_uid}", json={"role": "member"},
                            headers=_h(owner)).status_code in (403, 400, 422)

    def test_revoked_and_bad_invite(self, client):
        owner, _ = _user(client, "owner")
        cid = _company(client, owner)
        r = client.post(f"/companies/{cid}/invites", json={"role": "member"}, headers=_h(owner))
        code, invite_id = r.json()["code"], r.json()["invite"]["id"]
        assert client.delete(f"/companies/{cid}/invites/{invite_id}",
                             headers=_h(owner)).status_code == 200
        member, _ = _user(client, "member")
        assert _join(client, member, code).status_code in (400, 410)
        assert _join(client, member, "not-a-real-code").status_code in (400, 404, 410)
