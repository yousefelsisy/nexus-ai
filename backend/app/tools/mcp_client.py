"""MCP (Model Context Protocol) client implementation.

Supports stdio and HTTP transports for JSON-RPC 2.0 communication.
"""

import asyncio
import json
import os


def _scrubbed_env() -> dict:
    keep = ("PATH", "HOME", "LANG", "LC_ALL", "TZ", "SystemRoot", "TEMP", "TMP")
    return {k: os.environ[k] for k in keep if k in os.environ}


import httpx
from pydantic import BaseModel

from app.version import APP_VERSION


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

        # Read responses - first may be notification, second is actual response
        # We need to read until we get the response with our id
        for _ in range(3):  # Read a few messages
            response = await self._read_response(timeout=5.0)
            # Check if this is the initialized notification
            if response.get("method") == "initialized":
                continue  # Skip notification, read next
            # This should be the initialize response
            if response.get("id") == msg["id"]:
                return response.get("result", {})
            # Could also be the response we're waiting for
            if "result" in response:
                return response.get("result", {})

        return {}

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

        return await self._read_response()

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

        if not line:
            raise McpConnectionError("Process terminated unexpectedly")

        try:
            return json.loads(line.decode().strip())
        except json.JSONDecodeError as e:
            raise McpConnectionError(f"Invalid JSON response: {e}") from None

    async def list_tools(self) -> list[dict]:
        """Get list of tools from the MCP server."""
        response = await self._send_request("tools/list")
        if "result" in response:
            return response["result"].get("tools", [])
        return []

    async def call_tool(self, name: str, arguments: dict) -> dict:
        """Call a tool on the MCP server."""
        response = await self._send_request(
            "tools/call",
            {
                "name": name,
                "arguments": arguments,
            },
        )
        if "result" in response:
            return response["result"]
        if "error" in response:
            raise McpConnectionError(f"Tool call error: {response['error']}")
        return {}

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
    """MCP session over HTTP transport."""

    def __init__(self, url: str, timeout: float = 30.0, secret: str | None = None):
        self.url = url.rstrip("/")
        self.timeout = timeout
        self.secret = secret
        self._client: httpx.AsyncClient | None = None
        self._initialized = False

    async def connect(self) -> dict:
        """Connect to MCP server and send initialize handshake."""
        headers = {}
        if self.secret:
            headers["Authorization"] = f"Bearer {self.secret}"

        self._client = httpx.AsyncClient(
            timeout=self.timeout,
            headers=headers,
            trust_env=False,
        )

        try:
            response = await self._client.post(
                f"{self.url}/",
                json={
                    "jsonrpc": "2.0",
                    "method": "initialize",
                    "params": {
                        "protocolVersion": "2024-11-05",
                        "capabilities": {"tools": {}},
                        "clientInfo": {"name": "nexus-ai", "version": APP_VERSION},
                    },
                    "id": 1,
                },
            )
            response.raise_for_status()
            data = response.json()

            if data.get("method") == "initialized":
                self._initialized = True
                return data.get("params", {})

            self._initialized = True
            return {}
        except httpx.HTTPStatusError as e:
            raise McpConnectionError(f"HTTP error during init: {e}") from e
        finally:
            await self.close()

    async def _send_request(self, method: str, params: dict | None = None) -> dict:
        """Send a JSON-RPC request via HTTP."""
        if self._client is None:
            raise McpConnectionError("Client not connected")

        headers = {}
        if self.secret:
            headers["Authorization"] = f"Bearer {self.secret}"

        try:
            response = await self._client.post(
                f"{self.url}/",
                json={
                    "jsonrpc": "2.0",
                    "method": method,
                    "params": params or {},
                    "id": 2,
                },
                headers=headers,
            )
            response.raise_for_status()
            data = response.json()

            # Handle SSE streaming for some servers
            if isinstance(data, str):
                # Try to parse as JSON from SSE-like format
                lines = data.strip().split("\n")
                for line in lines:
                    line = line.strip()
                    if line.startswith("data: "):
                        line = line[6:]
                    if line:
                        try:
                            data = json.loads(line)
                            break
                        except json.JSONDecodeError:
                            continue

            if "result" in data:
                return data["result"]
            return data
        except httpx.HTTPStatusError as e:
            raise McpConnectionError(f"HTTP error: {e}") from e
        except json.JSONDecodeError as e:
            raise McpConnectionError(f"Invalid JSON response: {e}") from e
        finally:
            await self.close()

    async def list_tools(self) -> list[dict]:
        """Get list of tools from the MCP server."""
        result = await self._send_request("tools/list")
        return result.get("tools", [])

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
        return tools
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
