"""Tool execution orchestration with permission checks and audit logging."""

import asyncio
import json
import time

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.mcp_server import McpServer
from app.models.tool_execution import ToolExecution
from app.tools.builtins import execute_builtin
from app.tools.mcp_client import McpConnectionError, call_mcp_tool
from app.tools.permissions import check_grant
from app.tools.registry import get_manifest

MAX_RESULT_CHARS = 20000


def _redact_args(args) -> dict:
    """Recursively redact sensitive keys / long content for the audit log."""
    sensitive_keys = {"key", "secret", "token", "password", "api_key", "apikey", "auth", "content", "code"}
    if isinstance(args, dict):
        out = {}
        for k, v in args.items():
            if any(sk in str(k).lower() for sk in sensitive_keys):
                out[k] = "***REDACTED***"
            else:
                out[k] = _redact_args(v) if isinstance(v, (dict, list)) else (
                    v[:500] + "..." if isinstance(v, str) and len(v) > 500 else v
                )
        return out
    if isinstance(args, list):
        return [_redact_args(v) for v in args[:50]]
    return args


def _truncate_result(result: dict) -> dict:
    """Truncate large text fields in result."""
    if not isinstance(result, dict):
        return result

    def _cut(v, depth=0):
        if isinstance(v, str):
            return v[:MAX_RESULT_CHARS] + "... [truncated]" if len(v) > MAX_RESULT_CHARS else v
        if isinstance(v, dict) and depth < 6:
            return {k: _cut(val, depth + 1) for k, val in list(v.items())[:100]}
        if isinstance(v, list) and depth < 6:
            return [_cut(item, depth + 1) for item in v[:100]]
        return v

    return {k: _cut(v) for k, v in result.items()}


async def _resolve_mcp_server(
    session: AsyncSession,
    tool_namespace: str,
    company_id: str,
    employee_id: str | None = None,
) -> McpServer | None:
    """Resolve MCP server: company-wide or linked to THIS employee only."""
    from sqlalchemy import or_

    stmt = select(McpServer).where(
        McpServer.company_id == company_id,
        McpServer.name == tool_namespace,
        McpServer.enabled == True,
        or_(McpServer.employee_id.is_(None), McpServer.employee_id == employee_id),
    )
    result = await session.execute(stmt)
    servers = result.scalars().all()
    if not servers:
        return None
    # Legacy duplicates (same name company-wide + employee-linked):
    # the employee-linked server wins instead of crashing the call.
    for srv in servers:
        if employee_id and srv.employee_id == employee_id:
            return srv
    return servers[0]


async def execute_tool(
    session: AsyncSession,
    *,
    company_id: str,
    employee_id: str,
    task_id: str | None,
    tool_name: str,
    args: dict,
) -> dict:
    """
    Execute a tool with permission checking and audit logging.

    Supports built-in tools (e.g., "filesystem.read") and MCP tools
    (e.g., "mcp.myserver.echo").

    Returns:
        Dict with: ok (bool), result (dict|None), error (str|None),
                  execution_id (str), duration_ms (int)
    """
    start_time = time.monotonic()

    # Check if tool is an MCP tool
    if tool_name.startswith("mcp."):
        return await _execute_mcp_tool(
            session,
            company_id=company_id,
            employee_id=employee_id,
            task_id=task_id,
            tool_name=tool_name,
            args=args,
            start_time=start_time,
        )

    # Check if tool is built-in
    manifest = get_manifest(tool_name)
    if not manifest:
        duration_ms = int((time.monotonic() - start_time) * 1000)
        execution = ToolExecution(
            company_id=company_id,
            employee_id=employee_id,
            task_id=task_id,
            tool_name=tool_name,
            args_json=json.dumps(_redact_args(args)),
            result_json=None,
            status="error",
            error=f"Unknown tool: {tool_name}",
            duration_ms=duration_ms,
        )
        session.add(execution)
        await session.commit()
        return {
            "ok": False,
            "error": f"Unknown tool: {tool_name}",
            "execution_id": execution.id,
            "duration_ms": duration_ms,
        }

    # Check permissions for built-in tools
    allowed, reason, _grant = await check_grant(session, employee_id, tool_name, args)
    if not allowed:
        duration_ms = int((time.monotonic() - start_time) * 1000)
        execution = ToolExecution(
            company_id=company_id,
            employee_id=employee_id,
            task_id=task_id,
            tool_name=tool_name,
            args_json=json.dumps(_redact_args(args)),
            result_json=None,
            status="denied",
            error=reason,
            duration_ms=duration_ms,
        )
        session.add(execution)
        await session.commit()
        return {
            "ok": False,
            "error": f"PermissionDenied: {reason}",
            "execution_id": execution.id,
            "duration_ms": duration_ms,
        }

    # Execute the built-in tool
    return await _execute_builtin_tool(
        session,
        company_id=company_id,
        employee_id=employee_id,
        task_id=task_id,
        tool_name=tool_name,
        args=args,
        start_time=start_time,
    )


async def _execute_mcp_tool(
    session: AsyncSession,
    *,
    company_id: str,
    employee_id: str,
    task_id: str | None,
    tool_name: str,
    args: dict,
    start_time: float,
) -> dict:
    """Execute an MCP tool with permission checking and audit logging."""
    # Parse tool name: "mcp.{server_name}.{tool_name}"
    parts = tool_name.split(".", 2)
    if len(parts) < 3:
        duration_ms = int((time.monotonic() - start_time) * 1000)
        execution = ToolExecution(
            company_id=company_id,
            employee_id=employee_id,
            task_id=task_id,
            tool_name=tool_name,
            args_json=json.dumps(_redact_args(args)),
            result_json=None,
            status="error",
            error=f"Invalid MCP tool name: {tool_name}",
            duration_ms=duration_ms,
        )
        session.add(execution)
        await session.commit()
        return {
            "ok": False,
            "error": f"Invalid MCP tool name: {tool_name}",
            "execution_id": execution.id,
            "duration_ms": duration_ms,
        }

    server_name = parts[1]
    mcp_tool_name = parts[2]

    # Resolve MCP server
    server = await _resolve_mcp_server(session, server_name, company_id, employee_id)
    if not server:
        duration_ms = int((time.monotonic() - start_time) * 1000)
        execution = ToolExecution(
            company_id=company_id,
            employee_id=employee_id,
            task_id=task_id,
            tool_name=tool_name,
            args_json=json.dumps(_redact_args(args)),
            result_json=None,
            status="error",
            error=f"MCP server not found: {server_name}",
            duration_ms=duration_ms,
        )
        session.add(execution)
        await session.commit()
        return {
            "ok": False,
            "error": f"PermissionDenied: MCP server not found: {server_name}",
            "execution_id": execution.id,
            "duration_ms": duration_ms,
        }

    # Check permission using full namespaced tool name
    allowed, reason, _grant = await check_grant(session, employee_id, tool_name, args)
    if not allowed:
        duration_ms = int((time.monotonic() - start_time) * 1000)
        execution = ToolExecution(
            company_id=company_id,
            employee_id=employee_id,
            task_id=task_id,
            tool_name=tool_name,
            args_json=json.dumps(_redact_args(args)),
            result_json=None,
            status="denied",
            error=reason,
            duration_ms=duration_ms,
        )
        session.add(execution)
        await session.commit()
        return {
            "ok": False,
            "error": f"PermissionDenied: {reason}",
            "execution_id": execution.id,
            "duration_ms": duration_ms,
        }

    # SSRF re-check for HTTP servers: local/private targets are only
    # reachable when the instance admin owns the server configuration
    # (a company admin planting a loopback URL, or a public name that
    # resolves to the LAN, must not turn employee runs into SSRF).
    if server.transport == "http":
        from app.db import User as _User
        from app.netenv import outbound_url_error, resolved_host_is_nonpublic

        _owner = await session.get(_User, server.owner_user_id) if server.owner_user_id else None
        _allow_local = bool(_owner and _owner.is_admin)
        _url_err = outbound_url_error(server.url or "", allow_local=_allow_local, label="MCP server")
        if _url_err or (not _allow_local and await resolved_host_is_nonpublic(server.url or "")):
            duration_ms = int((time.monotonic() - start_time) * 1000)
            execution = ToolExecution(
                company_id=company_id,
                employee_id=employee_id,
                task_id=task_id,
                tool_name=tool_name,
                args_json=json.dumps(_redact_args(args)),
                result_json=None,
                status="denied",
                error=_url_err or "MCP server URL resolves to a non-public address",
                duration_ms=duration_ms,
            )
            session.add(execution)
            await session.commit()
            return {
                "ok": False,
                "error": f"PermissionDenied: {execution.error}",
                "execution_id": execution.id,
                "duration_ms": duration_ms,
            }

    # Execute MCP tool
    try:
        result = await asyncio.wait_for(
            call_mcp_tool(
                server_name=server.name,
                server_command=server.command or "",
                server_args=json.loads(server.args) if server.args else [],
                tool_name=mcp_tool_name,
                args=args,
                transport=server.transport,
                server_url=server.url,
                server_secret=(
                    __import__("app.secret_store", fromlist=["retrieve_secret"]).retrieve_secret(server.secret_ref)
                    if server.secret_ref
                    else None
                ),
                timeout=30.0,
            ),
            timeout=30.0,
        )
        status = "success"
        error = None
        result = _truncate_result(result)

    except McpConnectionError as e:
        duration_ms = int((time.monotonic() - start_time) * 1000)
        execution = ToolExecution(
            company_id=company_id,
            employee_id=employee_id,
            task_id=task_id,
            tool_name=tool_name,
            args_json=json.dumps(_redact_args(args)),
            result_json=None,
            status="error",
            error=str(e),
            duration_ms=duration_ms,
        )
        session.add(execution)
        await session.commit()
        return {
            "ok": False,
            "error": str(e),
            "execution_id": execution.id,
            "duration_ms": duration_ms,
        }
    except TimeoutError:
        duration_ms = int((time.monotonic() - start_time) * 1000)
        execution = ToolExecution(
            company_id=company_id,
            employee_id=employee_id,
            task_id=task_id,
            tool_name=tool_name,
            args_json=json.dumps(_redact_args(args)),
            result_json=None,
            status="timeout",
            error="MCP tool execution timed out",
            duration_ms=duration_ms,
        )
        session.add(execution)
        await session.commit()
        return {
            "ok": False,
            "error": "Execution timed out",
            "execution_id": execution.id,
            "duration_ms": duration_ms,
        }
    except Exception as e:
        duration_ms = int((time.monotonic() - start_time) * 1000)
        execution = ToolExecution(
            company_id=company_id,
            employee_id=employee_id,
            task_id=task_id,
            tool_name=tool_name,
            args_json=json.dumps(_redact_args(args)),
            result_json=None,
            status="error",
            error=str(e),
            duration_ms=duration_ms,
        )
        session.add(execution)
        await session.commit()
        return {
            "ok": False,
            "error": str(e),
            "execution_id": execution.id,
            "duration_ms": duration_ms,
        }

    duration_ms = int((time.monotonic() - start_time) * 1000)

    # Write audit log
    execution = ToolExecution(
        company_id=company_id,
        employee_id=employee_id,
        task_id=task_id,
        tool_name=tool_name,
        args_json=json.dumps(_redact_args(args)),
        result_json=json.dumps({"ok": result.get("ok"), "keys": sorted(result.keys())}),
        status=status,
        error=error,
        duration_ms=duration_ms,
    )
    session.add(execution)
    await session.commit()

    return {
        "ok": result.get("ok", True) if isinstance(result, dict) else True,
        "result": result,
        "error": error,
        "execution_id": execution.id,
        "duration_ms": duration_ms,
    }


def retrieve_server_secret(session: AsyncSession) -> str | None:
    """Retrieve the secret for an MCP server if configured."""
    # This will be called from within a request context where secret_ref is available
    return None  # Will be populated by caller with the actual secret_ref


async def _execute_builtin_tool(
    session: AsyncSession,
    *,
    company_id: str,
    employee_id: str,
    task_id: str | None,
    tool_name: str,
    args: dict,
    start_time: float,
) -> dict:
    """Execute a built-in tool with permission checking and audit logging."""
    # Check permissions for built-in tools
    allowed, reason, _grant = await check_grant(session, employee_id, tool_name, args)
    if not allowed:
        duration_ms = int((time.monotonic() - start_time) * 1000)
        execution = ToolExecution(
            company_id=company_id,
            employee_id=employee_id,
            task_id=task_id,
            tool_name=tool_name,
            args_json=json.dumps(_redact_args(args)),
            result_json=None,
            status="denied",
            error=reason,
            duration_ms=duration_ms,
        )
        session.add(execution)
        await session.commit()
        return {
            "ok": False,
            "error": f"PermissionDenied: {reason}",
            "execution_id": execution.id,
            "duration_ms": duration_ms,
        }

    # Execute the tool with timeout
    try:
        # Use asyncio.wait_for to enforce timeout
        timeout_s = 30.0  # Default timeout for built-in tools
        if tool_name == "code.execute":
            timeout_s = 10.0  # Shorter for code execution

        exec_args = dict(args)
        if tool_name == "web.fetch" and _grant is not None and _grant.constraints:
            try:
                exec_args["_allowed_domains"] = json.loads(_grant.constraints).get("domains", [])
            except Exception:
                exec_args["_allowed_domains"] = []
        result = await asyncio.wait_for(execute_builtin(tool_name, exec_args), timeout=timeout_s)
        status = "success" if result.get("ok") else "error"
        error = None if result.get("ok") else result.get("error")

    except TimeoutError:
        duration_ms = int((time.monotonic() - start_time) * 1000)
        execution = ToolExecution(
            company_id=company_id,
            employee_id=employee_id,
            task_id=task_id,
            tool_name=tool_name,
            args_json=json.dumps(_redact_args(args)),
            result_json=None,
            status="timeout",
            error="Execution timed out",
            duration_ms=duration_ms,
        )
        session.add(execution)
        await session.commit()
        return {
            "ok": False,
            "error": "Execution timed out",
            "execution_id": execution.id,
            "duration_ms": duration_ms,
        }
    except Exception as e:
        duration_ms = int((time.monotonic() - start_time) * 1000)
        execution = ToolExecution(
            company_id=company_id,
            employee_id=employee_id,
            task_id=task_id,
            tool_name=tool_name,
            args_json=json.dumps(_redact_args(args)),
            result_json=None,
            status="error",
            error=str(e),
            duration_ms=duration_ms,
        )
        session.add(execution)
        await session.commit()
        return {
            "ok": False,
            "error": str(e),
            "execution_id": execution.id,
            "duration_ms": duration_ms,
        }

    # Truncate large results
    result = _truncate_result(result)

    duration_ms = int((time.monotonic() - start_time) * 1000)

    # Write audit log
    execution = ToolExecution(
        company_id=company_id,
        employee_id=employee_id,
        task_id=task_id,
        tool_name=tool_name,
        args_json=json.dumps(_redact_args(args)),
        result_json=json.dumps({"ok": result.get("ok"), "keys": sorted(result.keys())}),
        status=status,
        error=error,
        duration_ms=duration_ms,
    )
    session.add(execution)
    await session.commit()

    return {
        "ok": result.get("ok", False),
        "result": result if result.get("ok") else None,
        "error": error,
        "execution_id": execution.id,
        "duration_ms": duration_ms,
    }
