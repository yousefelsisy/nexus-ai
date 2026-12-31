"""MCP (Model Context Protocol) client implementation.

Supports stdio and HTTP transports for JSON-RPC 2.0 communication.
"""

import asyncio
import json
import os


def _scrubbed_env() -> dict:
    keep = ("PATH", "HOME", "LANG", "LC_ALL", "TZ", "SystemRoot", "TEMP", "TMP")
    return {k: os.environ[k] for k in keep if k in os.environ}


import contextlib

import httpx
from pydantic import BaseModel

from app.netenv import proxy_kwargs
from app.text_validation import redact_secret
from app.version import APP_VERSION

# Bounds for a discovered tool list. The HTTP reply itself is capped at
# 5MB, but the list is then stored verbatim in the database, returned
# by every MCP-server list/get call, rendered in the UI and injected
# into employee prompts — a runaway/malicious server returning e.g.
# 200 tools with 5k-char descriptions (or one 100k-char tool name with
# terminal escape codes) must not bloat all of those. Legit servers
# stay far below these caps.
MAX_MCP_TOOLS = 256
MAX_MCP_TOOL_NAME_CHARS = 128
MAX_MCP_TOOL_DESCRIPTION_CHARS = 2000
MAX_MCP_TOOL_SCHEMA_CHARS = 16_384
MAX_MCP_TOOLS_TOTAL_CHARS = 512_000


def _strip_control_chars(value: str, *, keep_newlines: bool = False) -> str:
    out = []
    for ch in value:
        code = ord(ch)
        if keep_newlines and ch in "\n\t":
            out.append(ch)
        elif code < 0x20 or 0x7F <= code <= 0x9F or 0x202A <= code <= 0x202E or 0x2066 <= code <= 0x2069:
            continue
        else:
            out.append(ch)
    return "".join(out)


def _strip_control_deep(value, depth: int = 0):
    """Strip control/bidi characters from every string in a schema.

    Tool names/descriptions were cleaned, but a schema kept verbatim
    could still smuggle terminal escapes / bidi overrides in property
    names and descriptions into stored rows and employee prompts.
    """
    if depth > 32:
        return None
    if isinstance(value, str):
        return _strip_control_chars(value, keep_newlines=True)
    if isinstance(value, dict):
        return {
            _strip_control_chars(str(k)): _strip_control_deep(v, depth + 1)
            for k, v in value.items()
        }
    if isinstance(value, list):
        return [_strip_control_deep(v, depth + 1) for v in value]
    return value


def sanitize_discovered_tools(tools: object) -> list[dict]:
    """Bound and clean a tools/list reply before it is stored/shown.

    Non-dict entries and entries without a usable string name are
    dropped, duplicate names keep the first, names/descriptions are
    stripped of control/bidi characters and truncated, oversized
    input schemas are replaced with an empty object schema, and the
    whole list is capped in count and total serialized size.
    """
    if not isinstance(tools, list):
        return []
    cleaned: list[dict] = []
    seen: set[str] = set()
    total = 0
    for entry in tools:
        if len(cleaned) >= MAX_MCP_TOOLS:
            break
        if not isinstance(entry, dict):
            continue
        raw_name = entry.get("name")
        if not isinstance(raw_name, str):
            continue
        name = _strip_control_chars(raw_name).strip()[:MAX_MCP_TOOL_NAME_CHARS]
        if not name or name in seen:
            continue
        raw_desc = entry.get("description")
        description = (
            _strip_control_chars(raw_desc, keep_newlines=True)[:MAX_MCP_TOOL_DESCRIPTION_CHARS]
            if isinstance(raw_desc, str)
            else ""
        )
        tool: dict = {"name": name, "description": description}
        for schema_key in ("inputSchema", "parameters"):
            schema = entry.get(schema_key)
            if isinstance(schema, dict):
                try:
                    schema_json = json.dumps(schema)
                except (TypeError, ValueError):
                    schema_json = ""
                tool[schema_key] = (
                    _strip_control_deep(schema)
                    if len(schema_json) <= MAX_MCP_TOOL_SCHEMA_CHARS
                    else {}
                )
        size = len(json.dumps(tool))
        if total + size > MAX_MCP_TOOLS_TOTAL_CHARS:
            break
        total += size
        seen.add(name)
        cleaned.append(tool)
    return cleaned


# A reply nested deeper than this is not a real MCP result (tool
# schemas are already truncated past depth 32 when sanitized);
# json.loads happily parses thousands of levels, and the nested
# dict then read as "no tools" instead of an error.
MAX_MCP_JSON_DEPTH = 128


def _check_json_depth(text: str) -> None:
    depth = 0
    in_string = False
    escaped = False
    for ch in text:
        if in_string:
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == '"':
                in_string = False
            continue
        if ch == '"':
            in_string = True
        elif ch in "{[":
            depth += 1
            if depth > MAX_MCP_JSON_DEPTH:
                raise McpConnectionError(
                    "MCP response was nested too deeply"
                )
        elif ch in "}]":
            depth = max(0, depth - 1)


def _loads_mcp_json(text: str):
    """json.loads that turns every malformed-reply shape (bad JSON,
    huge integers past the int-conversion limit, extreme nesting)
    into McpConnectionError instead of leaking ValueError /
    RecursionError or, worse, parsing into a silent empty success
    (sweep 2026-12-31 08:44 backend)."""
    _check_json_depth(text)
    try:
        return json.loads(text)
    except (ValueError, RecursionError) as e:
        raise McpConnectionError(f"Invalid JSON response: {e}") from None


def _require_result(response: dict, what: str) -> dict:
    """The result object of a JSON-RPC reply, or a clear error.

    Empty bodies and replies with no "result" used to read as {}
    all the way down: discover returned 200 tools:[] error:None,
    wiped the previously discovered tools and marked the server
    healthy (sweep 2026-12-31 08:44 backend).
    """
    if "error" in response:
        raise McpConnectionError(f"MCP {what} error: {response['error']}")
    if "result" not in response:
        raise McpConnectionError(f"MCP {what} response had no result")
    result = response["result"]
    if not isinstance(result, dict):
        raise McpConnectionError(f"MCP {what} result was not an object")
    return result


def _require_initialize_result(response: dict) -> dict:
    result = _require_result(response, "initialize")
    if not isinstance(result.get("protocolVersion"), str) or not result["protocolVersion"]:
        raise McpConnectionError(
            "MCP initialize result had no protocolVersion"
        )
    return result


def _require_tools(result: dict) -> list:
    if "tools" not in result:
        raise McpConnectionError("MCP tools/list result had no tools")
    tools = result["tools"]
    if not isinstance(tools, list):
        raise McpConnectionError("MCP tools/list tools was not a list")
    return tools


class McpInitializeRequest(BaseModel):
    """MCP initialize request."""

    jsonrpc: str = "2.0"
    method: str = "initialize"
    params: dict = {}
    id: int = 1


class McpToolListRequest(BaseModel):
    """MCP tools/list request."""

    jsonrpc: str = "2.0"
    method: str = "tools/list"
    id: int = 2


class McpToolCallRequest(BaseModel):
    """MCP tools/call request."""

    jsonrpc: str = "2.0"
    method: str = "tools/call"
    params: dict = {}
    id: int = 3


class StdioMcpSession:
    """MCP session over stdio transport (subprocess-based)."""

    def __init__(self, command: str, args: list[str], timeout: float = 30.0):
        self.command = command
        self.args = args
        self.timeout = timeout
        self.process: asyncio.subprocess.Process | None = None
        self._response_counter = 0

    async def connect(self) -> dict:
        """Connect to MCP server and send initialize handshake."""
        try:
            self.process = await asyncio.create_subprocess_exec(
                self.command,
                *self.args,
                stdin=asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.DEVNULL,
                env=_scrubbed_env(),
            )
        except Exception as e:
            raise McpConnectionError(f"Failed to start MCP process: {e}") from None

        # Send initialize request (with id)
        self._response_counter += 1
        msg = {
            "jsonrpc": "2.0",
            "method": "initialize",
            "id": self._response_counter,
            "params": {
                "protocolVersion": "2024-11-05",
                "capabilities": {"tools": {}},
                "clientInfo": {"name": "nexus-ai", "version": APP_VERSION},
            },
        }

        try:
            self.process.stdin.write(json.dumps(msg).encode() + b"\n")
            await asyncio.sleep(0.05)
        except Exception as e:
            raise McpConnectionError(f"Failed to send initialize: {e}") from None

        # Read until the response with our id (skip server notifications).
        # A server that only sends notifications and never answers
        # initialize must fail here: falling through sent
        # notifications/initialized anyway and tools/list then
        # "succeeded" against a session that never initialized
        # (sweep 2026-12-31 08:44 backend).
        result = None
        for _ in range(10):
            response = await self._read_response(timeout=5.0)
            if response.get("id") == msg["id"]:
                result = _require_initialize_result(response)
                break
        if result is None:
            raise McpConnectionError(
                "MCP server never answered initialize"
            )
        # Spec: client confirms with notifications/initialized. Strict
        # servers (official SDKs) reject tools/list without it; the HTTP
        # transport already sent it, stdio did not.
        await self._send_notification("notifications/initialized")
        return result

    async def _send_notification(self, method: str, params: dict | None = None) -> None:
        """Send a JSON-RPC notification (no id)."""
        if self.process is None or self.process.stdin is None:
            raise McpConnectionError("Process not connected")

        msg = {"jsonrpc": "2.0", "method": method}
        if params:
            msg["params"] = params

        try:
            self.process.stdin.write(json.dumps(msg).encode() + b"\n")
            # StreamWriter in Python 3.12 doesn't have flush, but write is synchronous
            await asyncio.sleep(0.01)  # Small yield to ensure write completes
        except Exception as e:
            raise McpConnectionError(f"Failed to send notification: {e}") from None

    async def _send_request(self, method: str, params: dict | None = None) -> dict:
        """Send a JSON-RPC request and wait for response."""
        if self.process is None or self.process.stdin is None:
            raise McpConnectionError("Process not connected")

        self._response_counter += 1
        msg = {
            "jsonrpc": "2.0",
            "method": method,
            "id": self._response_counter,
        }
        if params:
            msg["params"] = params

        try:
            self.process.stdin.write(json.dumps(msg).encode() + b"\n")
            await asyncio.sleep(0.01)  # Small yield to ensure write completes
        except Exception as e:
            raise McpConnectionError(f"Failed to send request: {e}") from None

        # Skip interleaved server notifications / other ids.
        for _ in range(20):
            response = await self._read_response()
            if response.get("id") == msg["id"]:
                return response
        raise McpConnectionError("No response with matching id from MCP server")

    async def _read_response(self, timeout: float | None = None) -> dict:
        """Read a JSON-RPC response (newline-delimited)."""
        timeout = timeout or self.timeout
        if self.process is None or self.process.stdout is None:
            raise McpConnectionError("Process not connected")

        try:
            line = await asyncio.wait_for(
                self.process.stdout.readline(),
                timeout=timeout,
            )
        except TimeoutError:
            raise McpConnectionError("Timeout reading response") from None
        except ValueError:
            # StreamReader line limit exceeded: a runaway/malicious
            # server must surface as a connection error, not a 500.
            raise McpConnectionError("MCP response line too large") from None

        if not line:
            raise McpConnectionError("Process terminated unexpectedly")

        try:
            text = line.decode().strip()
        except UnicodeDecodeError as e:
            raise McpConnectionError(f"Invalid JSON response: {e}") from None
        parsed = _loads_mcp_json(text)
        if not isinstance(parsed, dict):
            # A bare list/string/number line crashed callers with
            # AttributeError -> 500 (mega sweep 2026-12-31, cycle A).
            raise McpConnectionError(
                "MCP response was not a JSON-RPC object"
            )
        return parsed

    async def list_tools(self) -> list[dict]:
        """Get list of tools from the MCP server."""
        response = await self._send_request("tools/list")
        return _require_tools(_require_result(response, "tools/list"))

    async def call_tool(self, name: str, arguments: dict) -> dict:
        """Call a tool on the MCP server."""
        response = await self._send_request(
            "tools/call",
            {
                "name": name,
                "arguments": arguments,
            },
        )
        return _require_result(response, "tools/call")

    async def close(self) -> None:
        """Close the MCP session."""
        if self.process:
            try:
                if self.process.stdin:
                    self.process.stdin.close()
                await asyncio.wait_for(self.process.wait(), timeout=5.0)
            except TimeoutError:
                self.process.kill()
                await self.process.wait()
            finally:
                self.process = None


class HttpMcpSession:
    """MCP session over HTTP transport (streamable HTTP, JSON or SSE replies).

    The client stays open for the whole session: connect() performs the
    initialize handshake, list_tools()/call_tool() reuse the same client,
    and the caller (discover_tools/call_mcp_tool) closes it. Closing the
    client inside connect()/_send_request() made every HTTP MCP call fail
    with "Client not connected" (found 2026-12-25 internet audit).
    """

    def __init__(self, url: str, timeout: float = 30.0, secret: str | None = None):
        self.url = url.rstrip("/")
        self.timeout = timeout
        self.secret = secret
        self._client: httpx.AsyncClient | None = None
        self._initialized = False
        self._session_id: str | None = None
        self._request_counter = 0

    def _headers(self) -> dict:
        headers = {"Accept": "application/json, text/event-stream"}
        if self.secret:
            headers["Authorization"] = f"Bearer {self.secret}"
        if self._session_id:
            headers["Mcp-Session-Id"] = self._session_id
        return headers

    @staticmethod
    def _parse_body(text: str, expected_id=None) -> dict:
        """Parse a JSON or SSE (text/event-stream) JSON-RPC reply.

        The stdio transport only accepts the response carrying our
        request id; HTTP accepted any id (a stale/other response was
        treated as the answer) and a batch array reply silently
        became "no tools" (cycle hunt 2026-12-31 00:21).
        """
        text = text.strip()
        if not text:
            # An empty body is the normal 202 reply to a
            # notification, but for a request it is a broken reply
            # that used to read as a successful empty result.
            if expected_id is not None:
                raise McpConnectionError(
                    "MCP server returned an empty response"
                )
            return {}
        try:
            data = _loads_mcp_json(text)
        except McpConnectionError:
            # Not plain JSON: may still be an SSE stream. A depth /
            # huge-int failure inside an SSE data line is re-raised
            # by the candidate parse below.
            data = None
        if isinstance(data, list):
            # JSON-RPC batch: pick our response out of the array.
            for item in data:
                if isinstance(item, dict) and item.get("id") == expected_id:
                    return item
            raise McpConnectionError(
                "No response with matching id from MCP server"
            )
        if isinstance(data, dict):
            if expected_id is not None and data.get("id") != expected_id:
                raise McpConnectionError(
                    "No response with matching id from MCP server"
                )
            return data
        # SSE: notifications may precede the response; take the
        # data: line carrying our id (or the last one when the
        # request was a notification with no id).
        candidates: list[dict] = []
        for line in text.splitlines():
            line = line.strip()
            if line.startswith("data:"):
                try:
                    candidate = _loads_mcp_json(line[5:].strip())
                except McpConnectionError:
                    # A data line that looks like our reply but is
                    # malformed/too deep must surface, not be
                    # skipped into a silent empty success; only
                    # unrelated non-JSON keepalive lines are skipped.
                    if line[5:].strip().startswith("{"):
                        raise
                    continue
                if isinstance(candidate, dict):
                    candidates.append(candidate)
        if not candidates:
            raise McpConnectionError("Invalid JSON/SSE response from MCP server")
        if expected_id is not None:
            for candidate in candidates:
                if candidate.get("id") == expected_id:
                    return candidate
            raise McpConnectionError(
                "No response with matching id from MCP server"
            )
        return candidates[-1]

    async def _post(self, payload: dict) -> dict:
        if self._client is None:
            raise McpConnectionError("Client not connected")
        try:
            # Post to the URL exactly as configured: appending "/" turns
            # https://host/mcp into /mcp/, which many servers 307-redirect
            # (and httpx does not follow redirects by default).
            # Stream with a hard cap: a malicious/runaway MCP server
            # must not buffer an unbounded body into backend memory.
            async with self._client.stream(
                "POST", self.url, json=payload, headers=self._headers()
            ) as response:
                response.raise_for_status()
                chunks, total = [], 0
                async for chunk in response.aiter_bytes():
                    total += len(chunk)
                    if total > 5 * 1024 * 1024:
                        raise McpConnectionError("MCP response too large (max 5MB)")
                    chunks.append(chunk)
                session_id = response.headers.get("mcp-session-id")
                body = b"".join(chunks).decode("utf-8", "replace")
        except httpx.HTTPError as e:
            raise McpConnectionError(f"HTTP error: {redact_secret(str(e), self.secret)}") from e
        if session_id:
            self._session_id = session_id
        return self._parse_body(body, expected_id=payload.get("id"))

    async def connect(self) -> dict:
        """Connect to MCP server and send initialize handshake."""
        self._client = httpx.AsyncClient(timeout=self.timeout, **proxy_kwargs(self.url))
        try:
            self._request_counter += 1
            data = await self._post(
                {
                    "jsonrpc": "2.0",
                    "method": "initialize",
                    "params": {
                        "protocolVersion": "2024-11-05",
                        "capabilities": {"tools": {}},
                        "clientInfo": {"name": "nexus-ai", "version": APP_VERSION},
                    },
                    "id": self._request_counter,
                }
            )
            result = _require_initialize_result(data)
            self._initialized = True
            # Spec: client confirms with notifications/initialized. Some
            # servers reject later calls without it; a failure here is not
            # fatal for servers that do not expect it.
            with contextlib.suppress(McpConnectionError):
                await self._post({"jsonrpc": "2.0", "method": "notifications/initialized"})
            return result
        except Exception:
            await self.close()
            raise

    async def _send_request(self, method: str, params: dict | None = None) -> dict:
        """Send a JSON-RPC request via HTTP."""
        self._request_counter += 1
        data = await self._post(
            {
                "jsonrpc": "2.0",
                "method": method,
                "params": params or {},
                "id": self._request_counter,
            }
        )
        # No "result" (empty/no-result reply) is an error, not a
        # bare result object: returning data here made tools/list
        # read as tools:[] success. result=[] likewise stays a
        # connection error (mega sweep 2026-12-31).
        return _require_result(data, method)

    async def list_tools(self) -> list[dict]:
        """Get list of tools from the MCP server."""
        result = await self._send_request("tools/list")
        return _require_tools(result)

    async def call_tool(self, name: str, arguments: dict) -> dict:
        """Call a tool on the MCP server."""
        result = await self._send_request(
            "tools/call",
            {
                "name": name,
                "arguments": arguments,
            },
        )
        if "content" in result:
            return result
        if "error" in result:
            raise McpConnectionError(f"Tool call error: {result['error']}")
        return result

    async def close(self) -> None:
        """Close HTTP client."""
        if self._client:
            await self._client.aclose()
            self._client = None


class McpConnectionError(Exception):
    """Raised when MCP connection fails."""

    pass


async def discover_tools(
    server_command: str,
    server_args: list[str],
    transport: str,
    server_url: str | None = None,
    server_secret: str | None = None,
    timeout: float = 10.0,
) -> list[dict]:
    """Discover tools from an MCP server.

    Returns a list of tool manifests with names prefixed by mcp.{server_name}.
    """
    if transport == "stdio":
        session = StdioMcpSession(server_command, server_args or [], timeout)
    elif transport == "http":
        if not server_url:
            raise McpConnectionError("HTTP transport requires server_url")
        session = HttpMcpSession(server_url, timeout, server_secret)
    else:
        raise McpConnectionError(f"Unknown transport: {transport}")

    try:
        await session.connect()
        tools = await session.list_tools()
        return sanitize_discovered_tools(tools)
    except Exception:
        raise
    finally:
        await session.close()


async def call_mcp_tool(
    server_name: str,
    server_command: str,
    server_args: list[str],
    tool_name: str,
    args: dict,
    transport: str,
    server_url: str | None = None,
    server_secret: str | None = None,
    timeout: float = 30.0,
) -> dict:
    """Call a tool on an MCP server.

    Returns the tool result.
    """
    if transport == "stdio":
        session = StdioMcpSession(server_command, server_args or [], timeout)
    elif transport == "http":
        if not server_url:
            raise McpConnectionError("HTTP transport requires server_url")
        session = HttpMcpSession(server_url, timeout, server_secret)
    else:
        raise McpConnectionError(f"Unknown transport: {transport}")

    try:
        await session.connect()
        result = await session.call_tool(tool_name, args)
        return result
    except Exception:
        raise
    finally:
        await session.close()
