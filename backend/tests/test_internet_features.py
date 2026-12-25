"""Internet-dependent features, verified with mocks only (2026-12-25 audit).

No real keys, no spend, no live network: provider probe/chat, web.search
parsing, HTTP MCP, and GitHub skill URL handling run against
httpx.MockTransport / realistic fixtures. See docs/INTERNET_FEATURES_CHECK.md.
"""

import asyncio
import json

import httpx
import pytest

REAL_ASYNC_CLIENT = httpx.AsyncClient


def _mock_client(handler):
    def factory(*args, **kwargs):
        # Hermetic: drop operator proxy/CA kwargs (app.netenv) so a
        # proxied dev/CI machine cannot leak mock traffic to the network.
        kwargs.pop("proxy", None)
        kwargs.pop("verify", None)
        kwargs["transport"] = httpx.MockTransport(handler)
        return REAL_ASYNC_CLIENT(*args, **kwargs)

    return factory


# --------------------------------------------------------------- providers


def test_provider_probe_and_chat_mock(monkeypatch):
    import app.adapters.openai as oa

    seen = {}

    def handler(req):
        seen["url"] = str(req.url)
        seen["auth"] = req.headers.get("authorization")
        if req.url.path.endswith("/models"):
            return httpx.Response(200, json={"data": [{"id": "gpt-4o"}, {"id": "llama3.1:8b"}]})
        return httpx.Response(
            200,
            json={
                "id": "x",
                "object": "chat.completion",
                "created": 1,
                "model": "gpt-4o",
                "choices": [{"message": {"role": "assistant", "content": "hi"}}],
                "usage": {"total_tokens": 4},
            },
        )

    monkeypatch.setattr(oa.httpx, "AsyncClient", _mock_client(handler))

    async def run():
        for base in ("https://api.example.com", "https://api.example.com/v1/"):
            adapter = oa.OpenAIAdapter(oa.OpenAIConfig(base_url=base))
            models = await adapter.probe_models("sk-test")
            assert [m.id for m in models] == ["gpt-4o", "llama3.1:8b"]
            assert seen["url"] == "https://api.example.com/v1/models"
            assert seen["auth"] == "Bearer sk-test"
        # Keyless local provider (Ollama-style): no Authorization header.
        adapter = oa.OpenAIAdapter(oa.OpenAIConfig(base_url="http://127.0.0.1:11434"))
        await adapter.probe_models(None)
        assert seen["auth"] is None
        adapter = oa.OpenAIAdapter(oa.OpenAIConfig(base_url="https://api.example.com"))
        comp = await adapter.chat_completion("sys", "hello", "sk-test", "gpt-4o")
        assert adapter.extract_text_from_completion(comp) == "hi"

    asyncio.run(run())


def test_provider_network_errors_wrapped(monkeypatch):
    import app.adapters.openai as oa

    def boom(req):
        raise httpx.ConnectError("refused", request=req)

    monkeypatch.setattr(oa.httpx, "AsyncClient", _mock_client(boom))
    adapter = oa.OpenAIAdapter(oa.OpenAIConfig(base_url="https://api.example.com"))
    with pytest.raises(oa.ProviderError):
        asyncio.run(adapter.probe_models("k"))


# --------------------------------------------------------------- web tools

DDG_HTML = """
<div class="result results_links results_links_deep web-result">
 <div class="links_main links_deep result__body">
  <h2 class="result__title"><a rel="nofollow" class="result__a"
    href="//duckduckgo.com/l/?uddg=https%3A%2F%2Fexample.com%2Fpage&amp;rut=abc">Example Title One</a></h2>
  <a class="result__snippet" href="//duckduckgo.com/l/?uddg=https%3A%2F%2Fexample.com%2Fpage&amp;rut=abc">The <b>snippet</b> text.</a>
 </div>
</div>"""


def test_web_search_parses_realistic_ddg_html(monkeypatch):
    import app.tools.builtins as bi

    monkeypatch.setattr(
        bi.httpx,
        "AsyncClient",
        _mock_client(lambda req: httpx.Response(200, text=DDG_HTML)),
    )
    result = asyncio.run(bi.execute_web_search({"query": "example"}))
    assert result["ok"] and len(result["results"]) == 1
    first = result["results"][0]
    assert first["title"] == "Example Title One"
    assert first["url"] == "https://example.com/page"
    assert first["snippet"] == "The snippet text."


def test_web_fetch_ssrf_and_scheme_blocked():
    import app.tools.builtins as bi

    assert not asyncio.run(bi.execute_web_fetch({"url": "http://127.0.0.1:8000/health"}))["ok"]
    assert not asyncio.run(bi.execute_web_fetch({"url": "file:///etc/passwd"}))["ok"]


# ------------------------------------------------------------------- MCP


def _mcp_handler(calls, sse=False):
    def handler(req):
        body = json.loads(req.content)
        calls.append(body["method"])
        if body["method"] == "initialize":
            payload = {"jsonrpc": "2.0", "id": body["id"], "result": {"protocolVersion": "2024-11-05"}}
            headers = {"Mcp-Session-Id": "sess-1"}
        elif body["method"] == "tools/list":
            assert req.headers.get("mcp-session-id") == "sess-1"
            payload = {
                "jsonrpc": "2.0",
                "id": body["id"],
                "result": {"tools": [{"name": "echo", "description": "echo", "inputSchema": {}}]},
            }
            headers = {}
        elif body["method"] == "tools/call":
            payload = {
                "jsonrpc": "2.0",
                "id": body["id"],
                "result": {"content": [{"type": "text", "text": "echo:hi"}]},
            }
            headers = {}
        else:  # notifications/initialized
            return httpx.Response(202, text="")
        if sse:
            return httpx.Response(
                200,
                text=f"event: message\ndata: {json.dumps(payload)}\n\n",
                headers={**headers, "content-type": "text/event-stream"},
            )
        return httpx.Response(200, json=payload, headers=headers)

    return handler


@pytest.mark.parametrize("sse", [False, True])
def test_http_mcp_discover_and_call_mock(monkeypatch, sse):
    import app.tools.mcp_client as mc

    calls = []
    monkeypatch.setattr(mc.httpx, "AsyncClient", _mock_client(_mcp_handler(calls, sse=sse)))
    tools = asyncio.run(mc.discover_tools("", [], "http", "https://mcp.example.com/mcp", "secret"))
    assert [t["name"] for t in tools] == ["echo"]
    result = asyncio.run(
        mc.call_mcp_tool("mock", "", [], "echo", {"msg": "hi"}, "http", "https://mcp.example.com/mcp", "secret")
    )
    assert result["content"][0]["text"] == "echo:hi"
    assert calls == [
        "initialize",
        "notifications/initialized",
        "tools/list",
        "initialize",
        "notifications/initialized",
        "tools/call",
    ]


# ------------------------------------------------------- GitHub skill URLs


def test_github_raw_candidates():
    from app.skills.service import github_raw_candidates

    assert github_raw_candidates("https://github.com/anthropics/skills") == [
        "https://raw.githubusercontent.com/anthropics/skills/main/SKILL.md",
        "https://raw.githubusercontent.com/anthropics/skills/master/SKILL.md",
    ]
    assert github_raw_candidates(
        "https://github.com/anthropics/skills/blob/main/skills/pdf/SKILL.md"
    ) == ["https://raw.githubusercontent.com/anthropics/skills/main/skills/pdf/SKILL.md"]
    assert github_raw_candidates("https://github.com/anthropics/skills/tree/main/skills/pdf") == [
        "https://raw.githubusercontent.com/anthropics/skills/main/skills/pdf/SKILL.md"
    ]
    assert github_raw_candidates(
        "https://raw.githubusercontent.com/anthropics/skills/main/skills/pdf/SKILL.md"
    ) == ["https://raw.githubusercontent.com/anthropics/skills/main/skills/pdf/SKILL.md"]
    assert github_raw_candidates("https://evil.example.com/x/y") == []
