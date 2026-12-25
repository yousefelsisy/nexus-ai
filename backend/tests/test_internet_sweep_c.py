"""Sweep C regressions: proxy env handling, MCP stdio handshake,
provider URL literal-IP forms, malformed provider payloads.

Mocks/fixtures only; no live network, no keys.
"""

import asyncio
import sys
from types import SimpleNamespace

import httpx
import pytest

REAL_ASYNC_CLIENT = httpx.AsyncClient


def _mock_client(handler):
    def factory(*args, **kwargs):
        kwargs.pop("proxy", None)
        kwargs.pop("verify", None)
        kwargs["transport"] = httpx.MockTransport(handler)
        return REAL_ASYNC_CLIENT(*args, **kwargs)

    return factory


# ------------------------------------------------------------------ netenv


def test_proxy_kwargs_public_vs_local(monkeypatch):
    from app.netenv import proxy_kwargs

    monkeypatch.setenv("https_proxy", "http://proxy.example:3128")
    monkeypatch.setenv("http_proxy", "http://proxy.example:3128")
    monkeypatch.setenv("no_proxy", "internal.example,::1")
    monkeypatch.delenv("SSL_CERT_FILE", raising=False)
    monkeypatch.delenv("REQUESTS_CA_BUNDLE", raising=False)

    pub = proxy_kwargs("https://api.github.com/repos/x/y")
    assert pub["proxy"] == "http://proxy.example:3128" and pub["trust_env"] is False
    # Local gateways always connect directly (FreeLLMAPI/Ollama/LAN MCP).
    for url in (
        "http://127.0.0.1:11434",
        "http://localhost:8000",
        "http://192.168.1.10:1234",
        "https://2130706433",  # 127.0.0.1 in decimal form
        "https://api.internal.example",  # NO_PROXY suffix
    ):
        assert "proxy" not in proxy_kwargs(url), url


def test_update_check_uses_explicit_proxy_not_trust_env(monkeypatch):
    """trust_env=True dies on NO_PROXY IPv6 entries (InvalidURL) and the
    update check silently reported checked=false on proxied networks."""
    import app.updates.router as ur

    seen = {}

    def handler(req):
        return httpx.Response(
            200,
            json={
                "tag_name": "v9.9.9",
                "html_url": "https://github.com/yousefelsisy/nexus-ai/releases/tag/v9.9.9",
                "body": "notes",
                "assets": [
                    {"name": "NEXUS-AI-Setup-9.9.9.exe", "browser_download_url": "u1", "size": 1},
                    {"name": "NEXUS-AI-9.9.9-amd64.deb", "browser_download_url": "u2", "size": 2},
                    {"name": "NEXUS-AI-9.9.9-x86_64.AppImage", "browser_download_url": "u3", "size": 3},
                ],
            },
        )

    def factory(*args, **kwargs):
        seen.update(kwargs)
        kwargs.pop("proxy", None)
        kwargs.pop("verify", None)
        kwargs["transport"] = httpx.MockTransport(handler)
        return REAL_ASYNC_CLIENT(*args, **kwargs)

    monkeypatch.setenv("https_proxy", "http://proxy.example:3128")
    monkeypatch.setattr(ur.httpx, "AsyncClient", factory)
    ur._cache.update(at=0.0, data=None)
    admin = SimpleNamespace(is_admin=True)
    data = asyncio.run(ur.check_update(user=admin))
    assert seen.get("proxy") == "http://proxy.example:3128"
    assert seen.get("trust_env") is False
    assert data["checked"] is True and data["update_available"] is True
    assert data["latest_version"] == "9.9.9"
    assert data["windows"]["name"].endswith(".exe")
    assert data["linux_deb"]["name"].endswith(".deb")
    assert data["linux_appimage"]["name"].endswith(".AppImage")
    ur._cache.update(at=0.0, data=None)


# ------------------------------------------------------------- provider URL


def test_validate_provider_url_literal_ip_forms():
    from app.errors import ValidationError
    from app.providers.router import validate_provider_url

    member = SimpleNamespace(is_admin=False)
    admin = SimpleNamespace(is_admin=True)
    for url in (
        "https://2130706433",
        "https://0x7f000001",
        "https://0177.0.0.1",
        "http://127.1:11434",
        "http://localhost.:11434",
        "http://[::1]:11434",
    ):
        with pytest.raises(ValidationError):
            validate_provider_url(url, member)
        assert validate_provider_url(url, admin) == url
    assert validate_provider_url("https://api.example.com", member)
    with pytest.raises(ValidationError):  # public http still refused
        validate_provider_url("http://api.example.com", member)


# ------------------------------------------------------- provider payloads


def test_provider_malformed_payload_and_status_detail(monkeypatch):
    import app.adapters.openai as oa

    def handler(req):
        if req.url.path.endswith("/models"):
            return httpx.Response(200, json={"data": "not-a-list"})
        return httpx.Response(401, json={"error": {"message": "bad key"}})

    monkeypatch.setattr(oa.httpx, "AsyncClient", _mock_client(handler))
    adapter = oa.OpenAIAdapter(oa.OpenAIConfig(base_url="https://api.example.com"))
    with pytest.raises(oa.ProviderError, match="unexpected /models"):
        asyncio.run(adapter.probe_models("k"))
    with pytest.raises(oa.ProviderError, match=r"HTTP 401: bad key"):
        asyncio.run(adapter.chat_completion("s", "hi", "k", "m"))


def test_extract_text_none_and_parts():
    import app.adapters.openai as oa

    adapter = oa.OpenAIAdapter(oa.OpenAIConfig(base_url="https://api.example.com"))
    comp = oa.ChatCompletion(
        id="x", object="chat.completion", created=0, model="m",
        choices=[{"message": {"role": "assistant", "content": None,
                              "tool_calls": [{"id": "1"}]}}],
    )
    assert adapter.extract_text_from_completion(comp) == ""
    comp.choices = [{"message": {"content": [
        {"type": "text", "text": "a"}, {"type": "text", "text": "b"}]}}]
    assert adapter.extract_text_from_completion(comp) == "ab"


# ---------------------------------------------------------------- MCP stdio


STRICT_STDIO_SERVER = """
import json, sys
initialized = False
for line in sys.stdin:
    req = json.loads(line)
    method = req.get("method")
    if method == "initialize":
        print(json.dumps({"jsonrpc": "2.0", "method": "notifications/progress",
                          "params": {}}), flush=True)
        print(json.dumps({"jsonrpc": "2.0", "id": req["id"],
                          "result": {"protocolVersion": "2024-11-05"}}), flush=True)
    elif method == "notifications/initialized":
        initialized = True
    elif method == "tools/list":
        if not initialized:
            print(json.dumps({"jsonrpc": "2.0", "id": req["id"], "error":
                              {"code": -32002, "message": "not initialized"}}), flush=True)
        else:
            print(json.dumps({"jsonrpc": "2.0", "method": "notifications/message",
                              "params": {}}), flush=True)
            print(json.dumps({"jsonrpc": "2.0", "id": req["id"], "result":
                              {"tools": [{"name": "echo"}]}}), flush=True)
"""


def test_stdio_mcp_sends_initialized_and_skips_notifications(tmp_path):
    from app.tools.mcp_client import discover_tools

    server = tmp_path / "strict_mcp.py"
    server.write_text(STRICT_STDIO_SERVER)
    tools = asyncio.run(
        discover_tools(sys.executable, [str(server)], "stdio", timeout=10)
    )
    assert [t["name"] for t in tools] == ["echo"]
