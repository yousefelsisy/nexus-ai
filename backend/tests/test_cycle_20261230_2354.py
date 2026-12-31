"""Cycle hunt 2026-12-30 23:54 backend regressions (cycle 3).

1. Company memory secret scan only knew English labels: Arabic
   phrasings («كلمة السر هي …», «كلمة المرور: …», «الباسورد …») and
   bare "pass: …" were stored while English forms were refused.
2. Login with a decomposed (NFD) email failed 401 although
   registration stored the composed (NFC) form and NFC login worked.
3. Simulation options accepted unknown nested keys silently
   ({"name": "opt1", "cost_usdd": 5} -> 201, estimated_cost_usd
   null); grant constraints and push-subscription keys had the same
   silent-ignore shape.
4. Employee action_permissions accepted/stored unknown keys
   (create_taskk, delete_company) that nothing ever consults.
5. *.localhost was classified as a public host, so a non-admin
   could create an https provider for sub.localhost and the server
   connected to the loopback service (verified live).
"""

import base64
import uuid

from app.memory.service import contains_secret
from app.netenv import is_local_host, outbound_url_error


def _auth(client, email=None):
    email = email or f"cycle3-{uuid.uuid4().hex[:8]}@example.com"
    client.post("/auth/register", json={"email": email, "password": "password123"})
    login = client.post(
        "/auth/login", data={"username": email, "password": "password123"}
    )
    return {"Authorization": f"Bearer {login.json()['access_token']}"}


def _company_employee(client, headers):
    company_id = client.post(
        "/companies", json={"name": "Cycle3 Co"}, headers=headers
    ).json()["id"]
    employee_id = client.post(
        f"/employees?company_id={company_id}",
        json={"name": "Alice", "role": "dev"},
        headers=headers,
    ).json()["id"]
    return company_id, employee_id


# --- 1. Arabic / pass: secret phrasings -------------------------------


def test_arabic_secret_phrasings_detected():
    for text in (
        "كلمة السر هي hunter2hunter2",
        "كلمة المرور: hunter2hunter2",
        "الباسورد hunter2hunter2",
        "كلمه السر هي hunter2hunter2",
        "كلمة الدخول هي hunter2hunter2",
        "الباسورد: الشمس123456",  # noqa: RUF001 Arabic value is the point
        "pass: hunter2hunter2",
    ):
        assert contains_secret(text), text


def test_benign_arabic_and_pass_prose_passes():
    for text in (
        "كلمة السر مطلوبة للدخول",
        "كلمة المرور مطلوبة عند الدخول",
        "الباسورد عند المدير",
        "باسورد الواي فاي عند المدير",
        "نسيت الباسورد",
        "كلمة السر هي المطلوبة",
        "the pass is valid for 30 days",
        "pass: required",
    ):
        assert not contains_secret(text), text


def test_arabic_secret_memory_rejected_benign_accepted(client):
    headers = _auth(client)
    company_id, _ = _company_employee(client, headers)
    rejected = client.post(
        "/memory",
        json={
            "company_id": company_id,
            "title": "wifi",
            "content": "كلمة السر هي hunter2hunter2",
            "scope": "company",
        },
        headers=headers,
    )
    assert rejected.status_code == 400, rejected.text
    accepted = client.post(
        "/memory",
        json={
            "company_id": company_id,
            "title": "policy",
            "content": "كلمة السر مطلوبة للدخول",
            "scope": "company",
        },
        headers=headers,
    )
    assert accepted.status_code == 201, accepted.text


# --- 2. NFD email login ------------------------------------------------


def test_nfd_email_login_matches_nfc_registration(client):
    nfd = "cafe\u0301@example.com"
    nfc = "caf\u00e9@example.com"
    registered = client.post(
        "/auth/register", json={"email": nfd, "password": "password123"}
    )
    assert registered.status_code == 200, registered.text
    for form in (nfc, nfd):
        login = client.post(
            "/auth/login", data={"username": form, "password": "password123"}
        )
        assert login.status_code == 200, (form, login.text)
    duplicate = client.post(
        "/auth/register", json={"email": nfc, "password": "password123"}
    )
    assert duplicate.status_code == 409, duplicate.text


# --- 3. Unknown nested keys -------------------------------------------


def test_simulation_option_unknown_key_refused(client):
    headers = _auth(client)
    company_id, _ = _company_employee(client, headers)
    typo = client.post(
        f"/companies/{company_id}/simulations",
        json={
            "title": "sim",
            "scenario": "what if",
            "options": [{"name": "opt1", "description": "d", "cost_usdd": 5}],
        },
        headers=headers,
    )
    assert typo.status_code == 422, typo.text
    good = client.post(
        f"/companies/{company_id}/simulations",
        json={
            "title": "sim",
            "scenario": "what if",
            "options": [
                {"name": "opt1", "description": "d", "estimated_cost_usd": 5},
                "plain string option",
            ],
        },
        headers=headers,
    )
    assert good.status_code == 201, good.text
    costs = {r["name"]: r["estimated_cost_usd"] for r in good.json()["results"]}
    assert costs["opt1"] == 5


def test_grant_constraint_unknown_key_refused(client):
    headers = _auth(client)
    company_id, employee_id = _company_employee(client, headers)
    typo = client.post(
        f"/tools/grants?company_id={company_id}",
        json={
            "employee_id": employee_id,
            "tool_name": "code.execute",
            "constraints": {"commandz": ["python"]},
        },
        headers=headers,
    )
    assert typo.status_code == 422, typo.text
    good = client.post(
        f"/tools/grants?company_id={company_id}",
        json={
            "employee_id": employee_id,
            "tool_name": "web.fetch",
            "constraints": {"access": "restricted", "domains": ["example.com"]},
        },
        headers=headers,
    )
    assert good.status_code == 201, good.text


def test_push_subscription_unknown_key_refused(client):
    headers = _auth(client)
    company_id, _ = _company_employee(client, headers)
    p256dh = base64.urlsafe_b64encode(b"\x04" + b"\x01" * 64).decode()
    auth = base64.urlsafe_b64encode(b"\x02" * 16).decode()
    typo = client.post(
        f"/companies/{company_id}/notifications/subscribe",
        json={
            "endpoint": "https://push.example.com/x",
            "keys": {"p256d": p256dh, "auth": auth},
        },
        headers=headers,
    )
    assert typo.status_code == 422, typo.text
    good = client.post(
        f"/companies/{company_id}/notifications/subscribe",
        json={
            "endpoint": "https://push.example.com/x",
            "keys": {"p256dh": p256dh, "auth": auth},
        },
        headers=headers,
    )
    assert good.status_code == 201, good.text


# --- 4. action_permissions unknown keys --------------------------------


def test_action_permissions_unknown_keys_refused(client):
    headers = _auth(client)
    company_id, employee_id = _company_employee(client, headers)
    for method, url, payload in (
        (
            "post",
            f"/employees?company_id={company_id}",
            {
                "name": "Bob",
                "role": "dev",
                "action_permissions": {"create_taskk": True},
            },
        ),
        (
            "patch",
            f"/employees/{employee_id}?company_id={company_id}",
            {"action_permissions": {"create_task": True, "delete_company": True}},
        ),
    ):
        r = getattr(client, method)(url, json=payload, headers=headers)
        assert r.status_code == 422, (method, r.text)
    good = client.patch(
        f"/employees/{employee_id}?company_id={company_id}",
        json={"action_permissions": {"can_hire": True, "can_manage_memory": True}},
        headers=headers,
    )
    assert good.status_code == 200, good.text
    assert good.json()["action_permissions"]["can_hire"] is True


# --- 5. *.localhost is local -------------------------------------------


def test_subdomain_localhost_is_local_host():
    for host in ("localhost", "sub.localhost", "deep.sub.localhost", "SUB.LOCALHOST."):
        assert is_local_host(host), host
    for host in ("localhost.example.com", "notlocalhost.example.com", "example.com"):
        assert not is_local_host(host), host
    assert outbound_url_error(
        "https://sub.localhost/v1", allow_local=False, label="provider"
    )
    assert (
        outbound_url_error(
            "https://sub.localhost/v1", allow_local=True, label="provider"
        )
        is None
    )


def test_non_admin_sub_localhost_provider_refused(client):
    _auth(client)  # first account = instance admin
    headers = _auth(client)  # second account = non-admin
    for url in ("https://sub.localhost:19018/v1", "https://deep.sub.localhost/v1"):
        r = client.post(
            "/providers",
            json={"name": "SSRF", "base_url": url, "secret": "k123456789"},
            headers=headers,
        )
        assert r.status_code == 422, (url, r.text)
    public = client.post(
        "/providers",
        json={"name": "OK", "base_url": "https://provider.example.com/v1"},
        headers=headers,
    )
    assert public.status_code == 201, public.text


def test_push_endpoint_sub_localhost_refused(client):
    headers = _auth(client)
    company_id, _ = _company_employee(client, headers)
    for endpoint in ("https://sub.localhost/push/x", "https:///push/x"):
        r = client.post(
            f"/companies/{company_id}/notifications/subscribe",
            json={"endpoint": endpoint, "keys": {}},
            headers=headers,
        )
        assert r.status_code == 422, (endpoint, r.text)
