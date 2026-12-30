"""Regressions from the 2026-12-30 13:54 real-use backend sweep.

- A malformed IPv6 literal in a user-supplied URL ("http://[::1/v1")
  makes urllib's urlparse raise ValueError itself. Provider create and
  HTTP MCP-server create let that escape as a 500 instead of the usual
  422 validation error; the same unguarded parse sat in the push
  subscribe endpoint and the netenv helpers.
"""

import uuid

BAD_URLS = [
    "http://[::1:18738/v1",
    "https://[::1/push",
    "http://[v1.fe80::]/v1",
    "http://[]/v1",
]


def _register(client):
    email = f"s1354-{uuid.uuid4().hex[:10]}@example.com"
    r = client.post("/auth/register", json={"email": email, "password": "password123"})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def test_provider_malformed_ipv6_url_is_422_not_500(client):
    headers = _register(client)
    for url in BAD_URLS:
        r = client.post(
            "/providers",
            json={"name": "Bad6", "base_url": url, "api_key": "sk-x", "models": ["gpt-4"]},
            headers=headers,
        )
        assert r.status_code == 422, (url, r.status_code, r.text)


def test_mcp_malformed_ipv6_url_is_422_not_500(client):
    headers = _register(client)
    company = client.post("/companies", json={"name": "Bad6 Co"}, headers=headers)
    assert company.status_code == 201, company.text
    cid = company.json()["id"]
    for url in BAD_URLS:
        r = client.post(
            f"/tools/mcp-servers?company_id={cid}",
            json={"name": "Bad6MCP", "transport": "http", "url": url},
            headers=headers,
        )
        assert r.status_code == 422, (url, r.status_code, r.text)


def test_push_subscribe_malformed_ipv6_is_422_not_500(client):
    headers = _register(client)
    company = client.post("/companies", json={"name": "Bad6 Push Co"}, headers=headers)
    assert company.status_code == 201, company.text
    cid = company.json()["id"]
    r = client.post(
        f"/companies/{cid}/notifications/subscribe",
        json={"endpoint": "https://[::1/push", "keys": {}},
        headers=headers,
    )
    assert r.status_code == 422, r.text


def test_netenv_helpers_survive_malformed_ipv6():
    import asyncio

    from app.netenv import (
        outbound_url_error,
        proxy_kwargs,
        resolved_host_is_nonpublic,
        url_host_is_local,
    )

    for url in BAD_URLS:
        assert outbound_url_error(url, allow_local=True) is not None
        assert url_host_is_local(url) is False
        assert proxy_kwargs(url)["trust_env"] is False
    # The ones urlparse itself rejects are treated as non-public.
    for url in ["http://[::1:18738/v1", "https://[::1/push", "http://[]/v1"]:
        assert asyncio.run(resolved_host_is_nonpublic(url)) is True
