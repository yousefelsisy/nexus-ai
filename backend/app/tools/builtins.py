"""Built-in tool implementations."""

from pathlib import Path

import httpx

from app.netenv import ip_is_local, proxy_kwargs
from app.tools.sandbox import run_python_sandboxed

# Size caps
MAX_READ_SIZE = 1024 * 1024  # 1 MB
MAX_WRITE_SIZE = 1024 * 1024  # 1 MB
MAX_LIST_ENTRIES = 1000
MAX_FETCH_SIZE = 200 * 1024  # 200 KB
FETCH_TIMEOUT = 15.0


def _redact_args(args: dict) -> dict:
    """Redact sensitive keys from args for logging."""
    sensitive_keys = {"key", "secret", "token", "password", "api_key", "apikey", "auth"}
    redacted = {}
    for k, v in args.items():
        if any(sk in k.lower() for sk in sensitive_keys):
            redacted[k] = "***REDACTED***"
        else:
            redacted[k] = v
    return redacted


async def execute_filesystem_read(args: dict) -> dict:
    """Read a file from the filesystem."""
    path = args.get("path")
    if not isinstance(path, str) or not path:
        return {"ok": False, "error": "Missing 'path' argument"}

    # Resolve path
    try:
        resolved = Path(path).resolve()
    except (OSError, ValueError, TypeError) as e:
        return {"ok": False, "error": f"Invalid path: {e}"}

    # Check if file exists
    if not resolved.exists():
        return {"ok": False, "error": f"File not found: {path}"}

    if not resolved.is_file():
        return {"ok": False, "error": f"Not a file: {path}"}

    # Check size
    try:
        size = resolved.stat().st_size
        if size > MAX_READ_SIZE:
            return {"ok": False, "error": f"File too large: {size} bytes (max {MAX_READ_SIZE})"}
    except OSError as e:
        return {"ok": False, "error": f"Cannot stat file: {e}"}

    # Read file
    try:
        content = resolved.read_text(encoding="utf-8", errors="replace")
        return {"ok": True, "content": content, "size": size}
    except OSError as e:
        return {"ok": False, "error": f"Cannot read file: {e}"}


async def execute_filesystem_write(args: dict) -> dict:
    """Write content to a file."""
    path = args.get("path")
    content = args.get("content", "")

    if not isinstance(path, str) or not path:
        return {"ok": False, "error": "Missing 'path' argument"}
    if not isinstance(content, str):
        return {"ok": False, "error": "'content' must be a string"}

    # Check content size
    content_bytes = content.encode("utf-8")
    if len(content_bytes) > MAX_WRITE_SIZE:
        return {"ok": False, "error": f"Content too large: {len(content_bytes)} bytes (max {MAX_WRITE_SIZE})"}

    # Resolve path
    try:
        resolved = Path(path).resolve()
    except (OSError, ValueError, TypeError) as e:
        return {"ok": False, "error": f"Invalid path: {e}"}

    # Create parent directories
    try:
        resolved.parent.mkdir(parents=True, exist_ok=True)
    except OSError as e:
        return {"ok": False, "error": f"Cannot create directory: {e}"}

    # Write file
    try:
        resolved.write_text(content, encoding="utf-8")
        return {"ok": True, "path": str(resolved), "size": len(content_bytes)}
    except OSError as e:
        return {"ok": False, "error": f"Cannot write file: {e}"}


async def execute_filesystem_list(args: dict) -> dict:
    """List files and directories at a path."""
    path = args.get("path")
    if not isinstance(path, str) or not path:
        return {"ok": False, "error": "Missing 'path' argument"}

    try:
        resolved = Path(path).resolve()
    except (OSError, ValueError, TypeError) as e:
        return {"ok": False, "error": f"Invalid path: {e}"}

    if not resolved.exists():
        return {"ok": False, "error": f"Path not found: {path}"}

    if not resolved.is_dir():
        return {"ok": False, "error": f"Not a directory: {path}"}

    try:
        entries = []
        for entry in resolved.iterdir():
            if len(entries) >= MAX_LIST_ENTRIES:
                break
            stat = entry.stat()
            entries.append(
                {
                    "name": entry.name,
                    "is_dir": entry.is_dir(),
                    "is_file": entry.is_file(),
                    "size": stat.st_size if entry.is_file() else None,
                    "modified": stat.st_mtime,
                }
            )
        return {"ok": True, "entries": entries, "truncated": len(entries) >= MAX_LIST_ENTRIES}
    except OSError as e:
        return {"ok": False, "error": f"Cannot list directory: {e}"}


import ipaddress as _ipaddress
import socket as _socket
from urllib.parse import urlparse as _urlparse


def _ssrf_blocked(url: str) -> str | None:
    """Block private/loopback/link-local/reserved targets (SSRF guard)."""
    try:
        host = _urlparse(url).hostname
        if not host:
            return "Missing host"
        infos = _socket.getaddrinfo(host, None)
        for info in infos:
            ip = _ipaddress.ip_address(info[4][0])
            # is_global is the strict test: it also excludes CGNAT
            # 100.64/10, documentation and benchmarking ranges that
            # is_private misses. (Residual DNS-rebinding TOCTOU between
            # this check and httpx's own resolution is documented in
            # docs/SECURITY.md; grants should pin domains.)
            # ip_is_local also unwraps NAT64/mapped/compatible
            # forms embedding a private IPv4, which is_global
            # alone calls public (64:ff9b::127.0.0.1).
            if ip_is_local(ip):
                return f"Blocked non-public address for host {host}"
    except Exception as e:
        return f"Cannot resolve host: {e}"
    return None


async def execute_web_fetch(args: dict) -> dict:
    """Fetch content from a URL (GET only)."""
    url = args.get("url")
    if not isinstance(url, str) or not url:
        return {"ok": False, "error": "Missing 'url' argument"}

    # Only allow HTTP/HTTPS
    if not url.startswith(("http://", "https://")):
        return {"ok": False, "error": "Only http:// and https:// URLs are allowed"}

    blocked = _ssrf_blocked(url)
    if blocked:
        return {"ok": False, "error": blocked}
    allowed_domains = args.get("_allowed_domains") or []
    try:
        async with httpx.AsyncClient(
            timeout=FETCH_TIMEOUT,
            follow_redirects=False,
            **proxy_kwargs(url),
        ) as client:
            hops = 0
            while True:
                async with client.stream("GET", url) as response:
                    if response.is_redirect and hops < 5:
                        loc = response.headers.get("location")
                        if not loc:
                            break
                        from urllib.parse import urljoin as _urljoin

                        url = _urljoin(url, loc)
                        blocked = _ssrf_blocked(url)
                        if blocked:
                            return {"ok": False, "error": blocked}
                        # Redirects must stay inside the grant's domains.
                        if allowed_domains:
                            host = _urlparse(url).hostname or ""
                            if not any(host == d or host.endswith("." + d) for d in allowed_domains):
                                return {"ok": False, "error": f"Redirect to '{host}' outside allowed domains"}
                        hops += 1
                        continue
                    response.raise_for_status()
                    content_type = response.headers.get("content-type", "")
                    if not content_type.startswith(("text/", "application/json", "application/xml")):
                        return {"ok": False, "error": f"Unsupported content type: {content_type}"}
                    chunks: list[bytes] = []
                    total = 0
                    async for chunk in response.aiter_bytes():
                        total += len(chunk)
                        if total > MAX_FETCH_SIZE:
                            return {"ok": False, "error": f"Response too large (max {MAX_FETCH_SIZE} bytes)"}
                        chunks.append(chunk)
                    text = b"".join(chunks).decode("utf-8", errors="replace")
                    return {"ok": True, "content": text, "status_code": response.status_code, "content_type": content_type}

    except httpx.TimeoutException:
        return {"ok": False, "error": f"Request timeout after {FETCH_TIMEOUT}s"}
    except httpx.HTTPStatusError as e:
        return {"ok": False, "error": f"HTTP {e.response.status_code}: {e.response.reason_phrase}"}
    except httpx.RequestError as e:
        return {"ok": False, "error": f"Request failed: {e}"}


def _parse_ddg_html(html: str, limit: int = 10) -> list[dict]:
    """Parse DuckDuckGo HTML results.

    Real markup: the title link is <a class="result__a">, the snippet is
    <a class="result__snippet">, and both hrefs are redirect wrappers
    (//duckduckgo.com/l/?uddg=<urlencoded target>). The previous parser
    required class exactly "result" on the container and used the snippet
    anchor for title+url, so it returned [] on real pages (2026-12-25).
    """
    import html as _html
    import re
    from urllib.parse import parse_qs, unquote, urlparse

    def _clean(fragment: str) -> str:
        return _html.unescape(re.sub(r"<[^>]+>", "", fragment)).strip()

    def _target(href: str) -> str:
        href = _html.unescape(href)
        if href.startswith("//"):
            href = "https:" + href
        qs = parse_qs(urlparse(href).query)
        if qs.get("uddg"):
            return unquote(qs["uddg"][0])
        return href

    titles = re.findall(
        r'<a[^>]*class="result__a"[^>]*href="([^"]*)"[^>]*>(.*?)</a>', html, re.DOTALL
    )
    snippets = re.findall(
        r'<a[^>]*class="result__snippet"[^>]*>(.*?)</a>', html, re.DOTALL
    )
    results = []
    for i, (href, title_html) in enumerate(titles[:limit]):
        results.append(
            {
                "title": _clean(title_html),
                "url": _target(href),
                "snippet": _clean(snippets[i])[:300] if i < len(snippets) else "",
            }
        )
    return results


async def execute_web_search(args: dict) -> dict:
    """Search the web using DuckDuckGo HTML endpoint."""
    query = args.get("query")
    if not isinstance(query, str) or not query.strip():
        return {"ok": False, "error": "Missing 'query' argument"}

    # DuckDuckGo HTML endpoint
    url = "https://html.duckduckgo.com/html/"
    params = {"q": query}

    try:
        async with httpx.AsyncClient(
            timeout=FETCH_TIMEOUT,
            follow_redirects=True,
            **proxy_kwargs(url),
            # DuckDuckGo serves an anomaly/captcha page (or 403) to the
            # default python-httpx user agent.
            headers={
                "User-Agent": (
                    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
                    "(KHTML, like Gecko) Chrome/120.0 Safari/537.36"
                )
            },
        ) as client:
            async with client.stream("POST", url, data=params) as response:
                response.raise_for_status()
                chunks = []
                total = 0
                async for chunk in response.aiter_bytes():
                    total += len(chunk)
                    if total > 1024 * 1024:
                        return {"ok": False, "error": "Search response too large"}
                    chunks.append(chunk)
                html = b"".join(chunks).decode("utf-8", errors="replace")

            results = _parse_ddg_html(html)
            if not results and ("anomaly" in html.lower() or "captcha" in html.lower()):
                return {
                    "ok": False,
                    "error": "DuckDuckGo returned a captcha/anomaly page; search is rate-limited from this IP",
                }
            return {"ok": True, "results": results, "query": query}

    except httpx.TimeoutException:
        return {"ok": False, "error": f"Search timeout after {FETCH_TIMEOUT}s"}
    except httpx.HTTPStatusError as e:
        return {"ok": False, "error": f"HTTP {e.response.status_code}"}
    except httpx.RequestError as e:
        return {"ok": False, "error": f"Search request failed: {e}"}
    except Exception as e:
        return {"ok": False, "error": f"Search failed: {e}"}


async def execute_code_execute(args: dict) -> dict:
    """Execute Python code in sandbox."""
    code = args.get("code")
    if not isinstance(code, str) or not code:
        return {"ok": False, "error": "Missing 'code' argument"}

    language = args.get("language", "python")
    if language != "python":
        return {"ok": False, "error": f"Unsupported language: {language}"}

    # Run in sandbox
    import asyncio as _asyncio

    result = await _asyncio.to_thread(run_python_sandboxed, code)

    if result["timed_out"]:
        return {"ok": False, "error": "Execution timed out", "stdout": result["stdout"], "stderr": result["stderr"]}

    if result["exit_code"] != 0:
        return {
            "ok": False,
            "error": f"Execution failed (exit code {result['exit_code']})",
            "stdout": result["stdout"],
            "stderr": result["stderr"],
        }

    return {"ok": True, "stdout": result["stdout"], "stderr": result["stderr"]}


# Tool executor mapping
BUILTIN_EXECUTORS = {
    "filesystem.read": execute_filesystem_read,
    "filesystem.write": execute_filesystem_write,
    "filesystem.list": execute_filesystem_list,
    "web.fetch": execute_web_fetch,
    "web.search": execute_web_search,
    "code.execute": execute_code_execute,
}


async def execute_builtin(tool_name: str, args: dict) -> dict:
    """Execute a built-in tool by name."""
    executor = BUILTIN_EXECUTORS.get(tool_name)
    if not executor:
        return {"ok": False, "error": f"Unknown built-in tool: {tool_name}"}

    return await executor(args)
