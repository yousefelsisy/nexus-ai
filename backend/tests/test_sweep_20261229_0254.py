"""Regressions from the 2026-12-29 02:54 real-use backend sweep.

1. Archiving (or renaming) a company at the same moment another
   request permanently deleted it returned 500: the update committed,
   the concurrent DELETE removed the row, and the post-commit
   ``get_company_with_role`` re-fetch returned None, which failed
   response validation. Both endpoints now answer a clean 404.
2. Provider ``base_url`` and MCP server ``url`` accepted embedded
   control characters (NUL, tab, newline). ``urlparse`` silently
   strips tab/CR/LF anywhere, so the stored URL parsed as a
   different URL downstream than the one shown. Rejected 422.
3. An MCP stdio ``command``/``args`` containing a NUL byte was
   stored even though it can never execute. Rejected 422.
4. ``code.execute`` could open() credential files (a planted
   ``.env`` was read back verbatim) even though credential files
   and secret directories stay blocked for every other tool,
   full grant or not. The sandbox child now runs under an audit
   hook enforcing the same policy and refusing child processes.
"""

import itertools

import pytest

_counter = itertools.count(1)


def _user(client, tag):
    n = next(_counter)
    email = f"sweep0254_{tag}_{n}@example.com"
    client.post("/auth/register", json={"email": email, "password": "password123"})
    r = client.post("/auth/login", data={"username": email, "password": "password123"})
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def _company(client, headers):
    r = client.post("/companies", json={"name": "Race Co"}, headers=headers)
    assert r.status_code == 201, r.text
    return r.json()["id"]


@pytest.mark.parametrize("method,path_suffix,payload", [
    ("post", "/archive", None),
    ("patch", "", {"name": "Renamed"}),
])
def test_company_update_racing_delete_is_404_not_500(
    client, monkeypatch, method, path_suffix, payload
):
    import importlib

    # import_module, not `import app.companies.router as ...`: the
    # package __init__ rebinds `router` to the APIRouter object.
    companies_router = importlib.import_module("app.companies.router")

    headers = _user(client, "race")
    cid = _company(client, headers)

    async def deleted_meanwhile(company_id, user):
        return None

    monkeypatch.setattr(
        companies_router, "get_company_with_role", deleted_meanwhile
    )
    r = getattr(client, method)(
        f"/companies/{cid}{path_suffix}", json=payload, headers=headers
    )
    assert r.status_code == 404, r.text
    assert r.json()["error"]["code"] == "not_found"


@pytest.mark.parametrize("base_url", [
    "https://x.example.com/\x00v1",
    "https://x.example.com/v1\nInjected: 1",
    "https://exa\tmple.com/v1",
    "https://x.example.com/v 1",
])
def test_provider_base_url_control_chars_rejected(client, base_url):
    headers = _user(client, "provurl")
    r = client.post(
        "/providers",
        json={"name": "Bad URL", "base_url": base_url},
        headers=headers,
    )
    assert r.status_code == 422, r.text


def test_provider_base_url_control_chars_rejected_on_patch(client):
    headers = _user(client, "provpatch")
    pid = client.post(
        "/providers",
        json={"name": "Good", "base_url": "https://api.example.com/v1"},
        headers=headers,
    ).json()["id"]
    r = client.patch(
        f"/providers/{pid}",
        json={"base_url": "https://api.example.com/v1\r\nInjected: 1"},
        headers=headers,
    )
    assert r.status_code == 422, r.text
    # Stored URL unchanged.
    assert client.get(f"/providers/{pid}", headers=headers).json()["base_url"] == (
        "https://api.example.com/v1"
    )


def test_mcp_url_and_command_nul_rejected(client):
    headers = _user(client, "mcpnul")
    cid = _company(client, headers)
    for payload in (
        {"name": "McpUrl", "transport": "http", "url": "https://example.com/\x00mcp"},
        {"name": "McpCmd", "transport": "stdio", "command": "echo\x00hi"},
        {"name": "McpArgs", "transport": "stdio", "command": "echo", "args": ["a\x00b"]},
    ):
        r = client.post(
            f"/tools/mcp-servers?company_id={cid}", json=payload, headers=headers
        )
        assert r.status_code == 422, (payload, r.text)

    sid = client.post(
        f"/tools/mcp-servers?company_id={cid}",
        json={"name": "McpGood", "transport": "stdio", "command": "echo hi"},
        headers=headers,
    ).json()["id"]
    r = client.patch(
        f"/tools/mcp-servers/{sid}?company_id={cid}",
        json={"command": "echo\x00bye"},
        headers=headers,
    )
    assert r.status_code == 422, r.text


def test_sandbox_cannot_read_credential_files(tmp_path):
    from app.tools.sandbox import run_python_sandboxed

    (tmp_path / ".env").write_text("SECRET=canary-0254")
    (tmp_path / "id_rsa").write_text("key-canary-0254")
    (tmp_path / "hello.txt").write_text("hello-0254")

    ok = run_python_sandboxed(
        f"print(open({str(tmp_path / 'hello.txt')!r}).read())"
    )
    assert ok["exit_code"] == 0 and "hello-0254" in ok["stdout"], ok

    for name in (".env", "id_rsa"):
        r = run_python_sandboxed(
            f"print(open({str(tmp_path / name)!r}).read())"
        )
        assert "canary-0254" not in r["stdout"], r
        assert r["exit_code"] != 0, r

    # Writing a credential file is blocked too, and a child
    # process cannot be used to escape the hook.
    r = run_python_sandboxed(
        f"open({str(tmp_path / '.env')!r}, 'w').write('planted')"
    )
    assert r["exit_code"] != 0, r
    assert (tmp_path / ".env").read_text() == "SECRET=canary-0254"
    r = run_python_sandboxed(
        "import subprocess; print(subprocess.run(['echo', 'hi'],"
        " capture_output=True, text=True).stdout)"
    )
    assert r["exit_code"] != 0 and "hi" not in r["stdout"], r


def test_outbound_url_error_rejects_control_chars():
    from app.netenv import outbound_url_error

    for url in (
        "https://example.com/\x00mcp",
        "https://example.com/mcp\nInjected: 1",
        "https://exa\tmple.com/mcp",
    ):
        assert outbound_url_error(url, allow_local=True) is not None
    assert outbound_url_error("https://example.com/mcp", allow_local=True) is None
