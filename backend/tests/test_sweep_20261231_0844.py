"""Sweep 2026-12-31 08:44 backend regressions.

1. NAT64 SSRF: https://[64:ff9b::127.0.0.1]/v1 (dotted form) was
   accepted for a plain user as provider/MCP/push URL because
   ipaddress calls NAT64 is_global; the hex form was refused only
   by accident. All NAT64/transition forms embedding a private or
   local IPv4 are local now, in every outbound-URL path.
2. MCP malformed replies (deeply nested, empty body, no result,
   notifications with no initialize answer) read as a silent
   success: discover returned tools:[] error:None, wiped the
   previously discovered tools and marked the server healthy.
   They are clear errors now and previous tools survive.
3. Sandbox sockets: code.execute connected to ::ffff:127.0.0.1
   and :: past the private-address guard.
"""

import asyncio
import json
import sys
import uuid

import httpx
import pytest

from app.netenv import is_local_host, outbound_url_error
from app.tools.mcp_client import HttpMcpSession, McpConnectionError, discover_tools
from app.tools.sandbox import run_python_sandboxed

REAL_ASYNC_CLIENT = httpx.AsyncClient


def _auth(client, tag="sweep0844"):
    email = f"{tag}-{uuid.uuid4().hex[:8]}@example.com"
    client.post("/auth/register", json={"email": email, "password": "password123"})
    login = client.post(
        "/auth/login", data={"username": email, "password": "password123"}
    )
    return {"Authorization": f"Bearer {login.json()['access_token']}"}


# --- 1. NAT64 / transition SSRF ------------------------------------------


@pytest.mark.parametrize(
    "host",
    [
        "64:ff9b::127.0.0.1",
        "64:ff9b::7f00:1",
        "64:ff9b::a9fe:a9fe",  # 169.254.169.254
        "64:ff9b::192.168.1.1",
        "64:ff9b::10.0.0.1",
        "64:ff9b::100.64.0.1",
        "64:ff9b:1::127.0.0.1",
        "64:ff9b:1:7f00::1",
        "64:ff9b:1::8.8.8.8",  # local-use NAT64 is never public
        "::ffff:127.0.0.1",
        "::127.0.0.1",
        "::a00:1",
        "::",
        "::1",
    ],
)
def test_nat64_and_transition_hosts_are_local(host):
    assert is_local_host(host), host
    assert outbound_url_error(f"https://[{host}]/v1", allow_local=False), host


@pytest.mark.parametrize(
    "host", ["64:ff9b::8.8.8.8", "2606:4700:4700::1111", "example.com"]
)
def test_public_hosts_stay_public(host):
    assert not is_local_host(host), host


def test_non_admin_nat64_refused_provider_mcp_push(client):
    _auth(client)  # first account is the instance admin
    headers = _auth(client)
    company_id = client.post(
        "/companies", json={"name": "Plain Co"}, headers=headers
    ).json()["id"]
    for url in (
        "https://[64:ff9b::127.0.0.1]/v1",
        "https://[64:ff9b::7f00:1]/v1",
        "https://[64:ff9b:1::a00:1]/v1",
    ):
        r = client.post(
            "/providers", json={"name": "ssrf", "base_url": url}, headers=headers
        )
        assert r.status_code == 422, (url, r.text)
        r = client.post(
            f"/tools/mcp-servers?company_id={company_id}",
            json={"name": "ssrf", "transport": "http", "url": url},
            headers=headers,
        )
        assert r.status_code == 422, (url, r.text)
        r = client.post(
            f"/companies/{company_id}/notifications/subscribe",
            json={"endpoint": url.replace("/v1", "/push"), "keys": {}},
            headers=headers,
        )
        assert r.status_code == 422, (url, r.text)


# --- 2. MCP malformed replies ---------------------------------------------


def _http_mcp(mode):
    def handler(req):
        body = json.loads(req.content)
        method, rid = body.get("method"), body.get("id")
        if method == "notifications/initialized":
            return httpx.Response(202, text="")
        if mode == "empty":
            return httpx.Response(200, text="")
        if mode == "nested":
            deep = '{"a":' * 3000 + "1" + "}" * 3000
            return httpx.Response(
                200,
                text=f'{{"jsonrpc":"2.0","id":{rid},"result":{deep}}}',
                headers={"content-type": "application/json"},
            )
        if mode == "hugeint":
            return httpx.Response(
                200,
                text='{"jsonrpc":"2.0","id":' + str(rid)
                + ',"result":{"n":' + "9" * 6000 + "}}",
                headers={"content-type": "application/json"},
            )
        if mode == "no-result":
            return httpx.Response(200, json={"jsonrpc": "2.0", "id": rid})
        if mode == "no-tools" and method == "tools/list":
            return httpx.Response(
                200, json={"jsonrpc": "2.0", "id": rid, "result": {"x": 1}}
            )
        if method == "initialize":
            payload = {
                "jsonrpc": "2.0",
                "id": rid,
                "result": {"protocolVersion": "2024-11-05", "capabilities": {}},
            }
        else:
            payload = {
                "jsonrpc": "2.0",
                "id": rid,
                "result": {"tools": [{"name": "echo", "inputSchema": {}}]},
            }
        return httpx.Response(200, json=payload)

    def factory(*args, **kwargs):
        kwargs.pop("proxy", None)
        kwargs.pop("verify", None)
        kwargs["transport"] = httpx.MockTransport(handler)
        return REAL_ASYNC_CLIENT(*args, **kwargs)

    return factory


@pytest.mark.parametrize(
    "mode", ["empty", "nested", "hugeint", "no-result", "no-tools"]
)
def test_http_mcp_malformed_reply_is_error(monkeypatch, mode):
    import app.tools.mcp_client as mc

    monkeypatch.setattr(mc.httpx, "AsyncClient", _http_mcp(mode))
    with pytest.raises(McpConnectionError):
        asyncio.run(
            discover_tools("", [], "http", "https://mcp.example.com/mcp")
        )


def test_http_mcp_ok_still_discovers(monkeypatch):
    import app.tools.mcp_client as mc

    monkeypatch.setattr(mc.httpx, "AsyncClient", _http_mcp("ok"))
    tools = asyncio.run(
        discover_tools("", [], "http", "https://mcp.example.com/mcp")
    )
    assert [t["name"] for t in tools] == ["echo"]


def test_mcp_parse_body_empty_and_missing_id():
    with pytest.raises(McpConnectionError):
        HttpMcpSession._parse_body("", expected_id=1)
    assert HttpMcpSession._parse_body("", expected_id=None) == {}
    with pytest.raises(McpConnectionError):
        HttpMcpSession._parse_body('{"result":{}}', expected_id=1)
    with pytest.raises(McpConnectionError):
        HttpMcpSession._parse_body(
            'data: {"jsonrpc":"2.0","method":"notifications/progress"}\n\n',
            expected_id=2,
        )


_STDIO_SERVER = """
import json, sys
mode = open(sys.argv[1]).read().strip()
for line in sys.stdin:
    try:
        req = json.loads(line)
    except Exception:
        continue
    method, rid = req.get("method"), req.get("id")
    if rid is None:
        continue
    if mode == "notif-flood" and method == "initialize":
        for i in range(15):
            print(json.dumps({"jsonrpc": "2.0",
                              "method": "notifications/progress"}), flush=True)
        continue
    if mode == "nested":
        print('{"jsonrpc":"2.0","id":%s,"result":' % rid
              + '{"a":' * 3000 + "1" + "}" * 3000 + "}", flush=True)
        continue
    if mode == "no-result":
        print(json.dumps({"jsonrpc": "2.0", "id": rid}), flush=True)
        continue
    if method == "initialize":
        result = {"protocolVersion": "2024-11-05", "capabilities": {}}
    elif method == "tools/list":
        result = {"tools": [{"name": "echo", "inputSchema": {}}]}
    else:
        result = {}
    print(json.dumps({"jsonrpc": "2.0", "id": rid, "result": result}),
          flush=True)
"""


@pytest.mark.parametrize("mode", ["notif-flood", "nested", "no-result"])
def test_stdio_mcp_malformed_reply_is_error(tmp_path, mode):
    server = tmp_path / "stdio_mcp.py"
    server.write_text(_STDIO_SERVER)
    mode_file = tmp_path / "mode.txt"
    mode_file.write_text(mode)
    with pytest.raises(McpConnectionError):
        asyncio.run(
            discover_tools(
                sys.executable, [str(server), str(mode_file)], "stdio", timeout=10
            )
        )


def test_failed_discover_keeps_previous_tools(client, tmp_path):
    headers = _auth(client)  # instance admin (stdio discovery)
    company_id = client.post(
        "/companies", json={"name": "MCP Co"}, headers=headers
    ).json()["id"]
    server = tmp_path / "stdio_mcp.py"
    server.write_text(_STDIO_SERVER)
    mode_file = tmp_path / "mode.txt"
    mode_file.write_text("ok")
    r = client.post(
        f"/tools/mcp-servers?company_id={company_id}",
        json={
            "name": "flip",
            "transport": "stdio",
            "command": sys.executable,
            "args": [str(server), str(mode_file)],
        },
        headers=headers,
    )
    assert r.status_code == 201, r.text
    server_id = r.json()["id"]
    r = client.post(
        f"/tools/mcp-servers/{server_id}/discover?company_id={company_id}",
        headers=headers,
    )
    assert r.status_code == 200, r.text
    assert [t["name"] for t in r.json()["tools"]] == ["mcp.flip.echo"]
    assert r.json()["error"] is None

    mode_file.write_text("no-result")
    r = client.post(
        f"/tools/mcp-servers/{server_id}/discover?company_id={company_id}",
        headers=headers,
    )
    assert r.status_code == 200, r.text
    assert r.json()["error"], r.text
    # Previous tools are neither wiped from the reply nor the row.
    assert [t["name"] for t in r.json()["tools"]] == ["mcp.flip.echo"]
    r = client.get(
        f"/tools/mcp-servers?company_id={company_id}", headers=headers
    )
    row = r.json()[0]
    assert row["health_status"] == "unhealthy"
    assert "echo" in json.dumps(row.get("discovered_tools"))


# --- 3. Sandbox sockets ----------------------------------------------------


def test_sandbox_socket_transition_forms_blocked():
    code = """
import socket
for host in ["::ffff:127.0.0.1", "::", "::1", "::127.0.0.1",
             "64:ff9b::127.0.0.1", "64:ff9b:1::127.0.0.1",
             "::ffff:10.0.0.1", "127.0.0.1"]:
    s = socket.socket(socket.AF_INET6 if ":" in host else socket.AF_INET)
    s.settimeout(0.3)
    try:
        s.connect((host, 9))
        print(host, "CONNECTED")
    except PermissionError:
        print(host, "BLOCKED")
    except OSError as e:
        print(host, "OSERR", type(e).__name__)
    s.close()
"""
    result = run_python_sandboxed(code, timeout_s=10)
    assert result["exit_code"] == 0, result
    assert "CONNECTED" not in result["stdout"], result["stdout"]
    assert result["stdout"].count("BLOCKED") == 8, result["stdout"]
