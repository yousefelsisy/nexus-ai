"""Regressions from the 2026-12-28 16:54 real-use backend sweep.

The 15:54 display-name guard (control/bidi chars rejected) covered
companies/departments/employees/providers, but other entry points
bypassed it: the retail-COD template created a company with a
U+202E name, hiring approval turned a bidi proposed_name into an
employee, and project/MCP/schedule/skill names plus
task/meeting/memory/hiring/simulation/board/directive titles all
accepted control characters. The guard now applies at every
name/title boundary, including internal creation paths (action
execution, skill import), while Arabic/emoji names stay valid.
"""

BAD = "Bad\u202eName\u0007"
GOOD = "شركة القاهرة 🚀"


def _register(client, email):
    client.post("/auth/register", json={"email": email, "password": "password123"})
    r = client.post("/auth/login", data={"username": email, "password": "password123"})
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def _setup(client, email="names1654@example.com"):
    h = _register(client, email)
    cid = client.post("/companies", json={"name": "NameCo"}, headers=h).json()["id"]
    pid = client.post(
        "/providers",
        json={"name": "P", "base_url": "http://localhost:9", "secret": "k"},
        headers=h,
    ).json()["id"]
    eid = client.post(
        f"/employees?company_id={cid}",
        json={"name": "E", "role": "A", "provider_connection_id": pid, "provider_model_id": "gpt-4"},
        headers=h,
    ).json()["id"]
    return h, cid, eid


def test_name_guard_covers_all_entry_points(client):
    h, cid, eid = _setup(client)
    bad_calls = [
        ("project create", client.post("/projects", json={"name": BAD, "company_id": cid}, headers=h)),
        ("mcp create", client.post(f"/tools/mcp-servers?company_id={cid}",
                                   json={"name": BAD, "transport": "http", "url": "http://127.0.0.1:9/mcp"}, headers=h)),
        ("schedule create", client.post(f"/companies/{cid}/schedules",
                                        json={"name": BAD, "cron_or_time": "0 9 * * *", "employee_id": eid}, headers=h)),
        ("simulation title", client.post(f"/companies/{cid}/simulations",
                                         json={"title": BAD, "options": ["a"]}, headers=h)),
        ("meeting title", client.post(f"/companies/{cid}/meetings",
                                      json={"title": BAD, "participant_ids": [eid]}, headers=h)),
        ("task title", client.post(f"/tasks?company_id={cid}",
                                   json={"title": BAD, "prompt": "x", "employee_id": eid}, headers=h)),
        ("memory title", client.post(f"/memory?company_id={cid}",
                                     json={"title": BAD, "content": "x", "scope": "company", "company_id": cid}, headers=h)),
        ("hiring title", client.post(f"/hiring/requests?company_id={cid}",
                                     json={"title": BAD, "role_needed": "Dev"}, headers=h)),
        ("skill name", client.post("/skills",
                                   json={"company_id": cid, "name": BAD, "instructions": "i"}, headers=h)),
        ("retail template company", client.post("/companies/from-template/retail-cod",
                                                json={"name": BAD}, headers=h)),
        ("board card title", client.post(f"/boards/{cid}/cards",
                                         json={"board": "tasks", "column": "todo", "title": BAD}, headers=h)),
        ("directive title", client.post(f"/chat/threads/{eid}/directive?company_id={cid}",
                                        json={"kind": "department", "title": BAD}, headers=h)),
    ]
    for label, r in bad_calls:
        assert r.status_code == 422, f"{label}: {r.status_code} {r.text[:200]}"


def test_hiring_proposed_name_cannot_bypass_employee_guard(client):
    h, cid, _eid = _setup(client, "hire1654@example.com")
    hr = client.post(f"/hiring/requests?company_id={cid}",
                     json={"title": "Hire", "role_needed": "Dev"}, headers=h).json()
    r = client.post(f"/hiring/requests/{hr['id']}/propose?company_id={cid}",
                    json={"proposed_name": BAD, "proposed_system_prompt": "x"}, headers=h)
    assert r.status_code == 422, r.text[:200]


def test_arabic_and_emoji_names_still_valid(client):
    h, cid, eid = _setup(client, "arabic1654@example.com")
    assert client.post("/projects", json={"name": GOOD, "company_id": cid}, headers=h).status_code == 201
    assert client.post(f"/tasks?company_id={cid}",
                       json={"title": GOOD, "prompt": "x", "employee_id": eid}, headers=h).status_code == 201
    assert client.post("/companies/from-template/retail-cod",
                       json={"name": GOOD}, headers=h).status_code == 201
    # Blank template name still falls back to the default.
    r = client.post("/companies/from-template/retail-cod", json={"name": "  "}, headers=h)
    assert r.status_code == 201, r.text[:200]
