"""Tool execution orchestration with permission checks and audit logging."""

import asyncio
import json
import time
from typing import Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.tool_grant import ToolGrant
from app.models.mcp_server import McpServer
from app.models.tool_execution import ToolExecution
from app.tools.permissions import check_grant
from app.tools.builtins import execute_builtin, BUILTIN_EXECUTORS
from app.tools.registry import get_manifest
from app.tools.mcp_client import call_mcp_tool, McpConnectionError


MAX_RESULT_CHARS = 20000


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


def _truncate_result(result: dict) -> dict:
    """Truncate large text fields in result."""
    if not isinstance(result, dict):
        return result

    truncated = {}
    for k, v in result.items():
        if isinstance(v, str) and len(v) > MAX_RESULT_CHARS:
            truncated[k] = v[:MAX_RESULT_CHARS] + f"... [truncated {len(v) - MAX_RESULT_CHARS} chars]"
        else:
            truncated[k] = v
    return truncated


async def _resolve_mcp_server(
    session: AsyncSession,
    tool_namespace: str,
    company_id: str,
    employee_id: Optional[str] = None,
) -> Optional[McpServer]:
    """Resolve MCP server: company-wide or linked to THIS employee only."""
    from sqlalchemy import or_
    stmt = select(McpServer).where(
        McpServer.company_id == company_id,
        McpServer.name == tool_namespace,
        McpServer.enabled == True,
        or_(McpServer.employee_id.is_(None), McpServer.employee_id == employee_id),
    )
    result = await session.execute(stmt)
    return result.scalar_one_or_none()


async def execute_tool(
    session: AsyncSession,
    *,
    company_id: str,
    employee_id: str,
    task_id: Optional[str],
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
    allowed, reason, grant = await check_grant(session, employee_id, tool_name, args)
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
    task_id: Optional[str],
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
    allowed, reason, grant = await check_grant(session, employee_id, tool_name, args)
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
                server_secret=(__import__("app.secret_store",fromlist=["retrieve_secret"]).retrieve_secret(server.secret_ref) if server.secret_ref else None),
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
    except asyncio.TimeoutError:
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
        result_json=json.dumps(result),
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


def retrieve_server_secret(session: AsyncSession) -> Optional[str]:
    """Retrieve the secret for an MCP server if configured."""
    from app.secret_store import retrieve_secret
    # This will be called from within a request context where secret_ref is available
    return None  # Will be populated by caller with the actual secret_ref


async def _execute_builtin_tool(
    session: AsyncSession,
    *,
    company_id: str,
    employee_id: str,
    task_id: Optional[str],
    tool_name: str,
    args: dict,
    start_time: float,
) -> dict:
    """Execute a built-in tool with permission checking and audit logging."""
    # Check permissions for built-in tools
    allowed, reason, grant = await check_grant(session, employee_id, tool_name, args)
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

        result = await asyncio.wait_for(execute_builtin(tool_name, args), timeout=timeout_s)
        status = "success" if result.get("ok") else "error"
        error = None if result.get("ok") else result.get("error")

    except asyncio.TimeoutError:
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
        result_json=json.dumps(result),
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