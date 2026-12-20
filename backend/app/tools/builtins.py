"""Built-in tool implementations."""

import asyncio
import json
import os
import re
from pathlib import Path
from typing import Any

import httpx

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
    if not path:
        return {"ok": False, "error": "Missing 'path' argument"}

    # Resolve path
    try:
        resolved = Path(path).resolve()
    except (OSError, ValueError) as e:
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

    if not path:
        return {"ok": False, "error": "Missing 'path' argument"}

    # Check content size
    content_bytes = content.encode("utf-8")
    if len(content_bytes) > MAX_WRITE_SIZE:
        return {"ok": False, "error": f"Content too large: {len(content_bytes)} bytes (max {MAX_WRITE_SIZE})"}

    # Resolve path
    try:
        resolved = Path(path).resolve()
    except (OSError, ValueError) as e:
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
    if not path:
        return {"ok": False, "error": "Missing 'path' argument"}

    try:
        resolved = Path(path).resolve()
    except (OSError, ValueError) as e:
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
            entries.append({
                "name": entry.name,
                "is_dir": entry.is_dir(),
                "is_file": entry.is_file(),
                "size": stat.st_size if entry.is_file() else None,
                "modified": stat.st_mtime,
            })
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
            if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast or ip.is_unspecified:
                return f"Blocked non-public address for host {host}"
    except Exception as e:
        return f"Cannot resolve host: {e}"
    return None

async def execute_web_fetch(args: dict) -> dict:
    """Fetch content from a URL (GET only)."""
    url = args.get("url")
    if not url:
        return {"ok": False, "error": "Missing 'url' argument"}

    # Only allow HTTP/HTTPS
    if not url.startswith(("http://", "https://")):
        return {"ok": False, "error": "Only http:// and https:// URLs are allowed"}

    blocked = _ssrf_blocked(url)
    if blocked:
        return {"ok": False, "error": blocked}
    try:
        async with httpx.AsyncClient(
            timeout=FETCH_TIMEOUT,
            trust_env=False,
            follow_redirects=False,
        ) as client:
            response = await client.get(url)
            # Follow redirects manually, re-checking each hop
            hops = 0
            while response.is_redirect and hops < 5:
                loc = response.headers.get("location")
                if not loc:
                    break
                from urllib.parse import urljoin as _urljoin
                url = _urljoin(url, loc)
                blocked = _ssrf_blocked(url)
                if blocked:
                    return {"ok": False, "error": blocked}
                response = await client.get(url)
                hops += 1
            response.raise_for_status()

            # Check content type - only allow text
            content_type = response.headers.get("content-type", "")
            if not content_type.startswith(("text/", "application/json", "application/xml")):
                return {"ok": False, "error": f"Unsupported content type: {content_type}"}

            # Limit response size
            content = response.content
            if len(content) > MAX_FETCH_SIZE:
                return {"ok": False, "error": f"Response too large: {len(content)} bytes (max {MAX_FETCH_SIZE})"}

            # Decode
            text = content.decode("utf-8", errors="replace")
            return {"ok": True, "content": text, "status_code": response.status_code, "content_type": content_type}

    except httpx.TimeoutException:
        return {"ok": False, "error": f"Request timeout after {FETCH_TIMEOUT}s"}
    except httpx.HTTPStatusError as e:
        return {"ok": False, "error": f"HTTP {e.response.status_code}: {e.response.reason_phrase}"}
    except httpx.RequestError as e:
        return {"ok": False, "error": f"Request failed: {e}"}


async def execute_web_search(args: dict) -> dict:
    """Search the web using DuckDuckGo HTML endpoint."""
    query = args.get("query")
    if not query:
        return {"ok": False, "error": "Missing 'query' argument"}

    # DuckDuckGo HTML endpoint
    url = "https://html.duckduckgo.com/html/"
    params = {"q": query}

    try:
        async with httpx.AsyncClient(
            timeout=FETCH_TIMEOUT,
            trust_env=False,
            follow_redirects=True,
        ) as client:
            response = await client.post(url, data=params)
            response.raise_for_status()

            html = response.text

            # Simple parsing for result titles and links
            # DuckDuckGo results are in <a class="result__snippet"> or similar
            results = []
            # Pattern for result links
            link_pattern = r'<a[^>]*class="result__snippet"[^>]*href="([^"]*)"[^>]*>(.*?)</a>'
            snippet_pattern = r'<a[^>]*class="result__snippet"[^>]*>(.*?)</a>'
            title_pattern = r'<a[^>]*class="result__url"[^>]*>(.*?)</a>'

            # Simpler approach: find all result snippets
            import re
            # Find result containers
            result_divs = re.findall(r'<div[^>]*class="result"[^>]*>.*?</div>', html, re.DOTALL)

            for div in result_divs[:10]:  # Limit to 10 results
                # Extract title/link
                link_match = re.search(r'<a[^>]*class="result__snippet"[^>]*href="([^"]*)"', div)
                title_match = re.search(r'<a[^>]*class="result__snippet"[^>]*>(.*?)</a>', div)
                snippet_match = re.search(r'<a[^>]*class="result__snippet"[^>]*>(.*?)</a>', div)

                if link_match and title_match:
                    link = link_match.group(1)
                    title = re.sub(r"<[^>]+>", "", title_match.group(1)).strip()
                    snippet = re.sub(r"<[^>]+>", "", snippet_match.group(1)).strip() if snippet_match else ""
                    results.append({
                        "title": title,
                        "url": link,
                        "snippet": snippet[:200],
                    })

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
    if not code:
        return {"ok": False, "error": "Missing 'code' argument"}

    language = args.get("language", "python")
    if language != "python":
        return {"ok": False, "error": f"Unsupported language: {language}"}

    # Run in sandbox
    result = run_python_sandboxed(code)

    if result["timed_out"]:
        return {"ok": False, "error": "Execution timed out", "stdout": result["stdout"], "stderr": result["stderr"]}

    if result["exit_code"] != 0:
        return {"ok": False, "error": f"Execution failed (exit code {result['exit_code']})", "stdout": result["stdout"], "stderr": result["stderr"]}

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