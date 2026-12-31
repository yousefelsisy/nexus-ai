"""Tools API endpoints: manifests, grants, execution, audit log, MCP servers."""

import json
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, ConfigDict, Field, StrictBool, field_validator
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError

from app import db
from app.auth import get_current_user
from app.collab.permissions import (
    CompanyRole,
    accessible_company_ids,
    require_company_role,
)
from app.db import User
from app.errors import NotFoundError, ValidationError
from app.models.employee import Employee
from app.models.mcp_server import McpServer
from app.models.tool_execution import ToolExecution
from app.models.tool_grant import ToolGrant
from app.text_validation import clean_display_name, clean_secret_value
from app.tools.execution import execute_tool
from app.tools.mcp_client import discover_tools as mcp_discover_tools
from app.tools.mcp_client import sanitize_discovered_tools
from app.tools.registry import get_manifest, list_manifests

router = APIRouter(prefix="/tools", tags=["tools"])


# ============================================================
# Pydantic models
# ============================================================


class ToolManifestPublic(BaseModel):
    model_config = ConfigDict(protected_namespaces=())

    name: str
    description: str
    parameters: dict
    permissions: list[str]
    risk: str
    source: str


class GrantCreate(BaseModel):
    # extra="forbid": a mistyped field name must 422, not be
    # silently ignored while a default takes its place
    # (cycle hunt 2026-12-30 23:33, backend).
    model_config = ConfigDict(protected_namespaces=(), extra="forbid")

    employee_id: str
    tool_name: str = Field(max_length=255)
    constraints: dict | None = None

    @field_validator("tool_name")
    @classmethod
    def validate_tool_name(cls, v: str) -> str:
        # Built-in tools
        if get_manifest(v):
            return v
        # MCP tools (namespaced: mcp.{server_name}.{tool_name})
        if v.startswith("mcp."):
            parts = v.split(".", 2)
            if len(parts) >= 3 and parts[1].strip() and parts[2].strip():
                return v
            raise ValueError(f"Invalid MCP tool name: {v}")
        raise ValueError(f"Unknown tool: {v}")


class GrantUpdate(BaseModel):
    """Edit a grant's access/constraints only.

    Employee and tool are fixed for the life of a grant; sending a
    different value is a 422 (checked in the handler, where the
    existing grant is known), never a silent retarget.
    """

    # extra="forbid": a mistyped field name must 422, not be
    # silently ignored while a default takes its place
    # (cycle hunt 2026-12-30 23:33, backend).
    model_config = ConfigDict(protected_namespaces=(), extra="forbid")

    constraints: dict | None = None
    employee_id: str | None = None
    tool_name: str | None = None


class GrantPublic(BaseModel):
    model_config = ConfigDict(protected_namespaces=(), from_attributes=True)

    id: str
    employee_id: str
    company_id: str
    owner_user_id: str
    tool_name: str
    constraints: str | None = None
    created_at: datetime


class ExecuteRequest(BaseModel):
    # extra="forbid": a mistyped field name must 422, not be
    # silently ignored while a default takes its place
    # (cycle hunt 2026-12-30 23:33, backend).
    model_config = ConfigDict(protected_namespaces=(), extra="forbid")

    employee_id: str
    tool_name: str = Field(max_length=255)
    args: dict
    task_id: str | None = None

    @field_validator("args")
    @classmethod
    def _args_size(cls, v):
        if len(json.dumps(v, ensure_ascii=False, default=str)) > 200_000:
            raise ValueError("args are too large (max 200000 characters)")
        return v


class ExecuteResponse(BaseModel):
    model_config = ConfigDict(protected_namespaces=())

    ok: bool
    result: dict | None = None
    error: str | None = None
    execution_id: str
    duration_ms: int


class ExecutionPublic(BaseModel):
    model_config = ConfigDict(protected_namespaces=(), from_attributes=True)

    id: str
    company_id: str
    employee_id: str
    task_id: str | None = None
    tool_name: str
    args_json: str
    result_json: str | None = None
    status: str
    error: str | None = None
    duration_ms: int
    created_at: datetime


def _reject_nul(value, field: str):
    if isinstance(value, list) and any(isinstance(v, str) and len(v) > 4096 for v in value):
        raise ValueError(f"{field} entries must be at most 4096 characters")
    """A NUL in an MCP command/arg can never execute (execve strings
    are NUL-terminated); reject it at the boundary instead of
    storing a server that only fails when discovered/run."""
    values = value if isinstance(value, list) else [value]
    if any(isinstance(v, str) and "\x00" in v for v in values):
        raise ValueError(f"{field} cannot contain null bytes")
    return value


class McpServerCreate(BaseModel):
    # extra="forbid": a mistyped field name must 422, not be
    # silently ignored while a default takes its place
    # (cycle hunt 2026-12-30 23:33, backend).
    model_config = ConfigDict(protected_namespaces=(), extra="forbid")

    name: str
    transport: str  # stdio | http
    command: str | None = Field(default=None, max_length=4096)
    args: list[str] | None = Field(default=None, max_length=100)
    url: str | None = Field(default=None, max_length=2000)
    secret_ref: str | None = Field(default=None, max_length=255)
    employee_id: str | None = None
    discovered_tools: str | None = Field(default=None, max_length=100_000)
    health_status: str = Field(default="unknown", max_length=32)
    last_checked_at: datetime | None = None
    has_secret: bool = False
    secret_value: str | None = Field(default=None, max_length=8192)
    employee_id: str | None = None
    enabled: StrictBool = True

    @field_validator("transport")
    @classmethod
    def validate_transport(cls, v: str) -> str:
        if v not in ("stdio", "http"):
            raise ValueError("Transport must be 'stdio' or 'http'")
        return v

    @field_validator("name")
    @classmethod
    def validate_name(cls, v: str) -> str:
        # Name is the middle segment of mcp.{name}.{tool}: dots/spaces
        # would make grants resolve to a different server.
        import re as _re

        if not _re.fullmatch(r"[^.\s][^.]{0,63}", (v or "").strip()):
            raise ValueError("MCP server name must be 1-64 chars and contain no dots")
        return clean_display_name(v, "Name")

    @field_validator("command", "args")
    @classmethod
    def validate_command_no_nul(cls, v):
        return _reject_nul(v, "Command")

    @field_validator("secret_value")
    @classmethod
    def validate_secret_value(cls, v: str | None) -> str | None:
        return clean_secret_value(v)


class McpServerUpdate(BaseModel):
    # extra="forbid": a mistyped field name must 422, not be
    # silently ignored while a default takes its place
    # (cycle hunt 2026-12-30 23:33, backend).
    model_config = ConfigDict(protected_namespaces=(), extra="forbid")

    name: str | None = None
    transport: str | None = None

    @field_validator("transport")
    @classmethod
    def validate_transport(cls, v: str | None) -> str | None:
        if v is not None and v not in ("stdio", "http"):
            raise ValueError("Transport must be 'stdio' or 'http'")
        return v

    @field_validator("name")
    @classmethod
    def validate_name(cls, v: str | None) -> str | None:
        import re as _re

        if v is not None and not _re.fullmatch(r"[^.\s][^.]{0,63}", v.strip()):
            raise ValueError("MCP server name must be 1-64 chars and contain no dots")
        return clean_display_name(v, "Name") if v is not None else v

    @field_validator("command", "args")
    @classmethod
    def validate_command_no_nul(cls, v):
        return _reject_nul(v, "Command") if v is not None else v

    @field_validator("secret_value")
    @classmethod
    def validate_secret_value(cls, v: str | None) -> str | None:
        return clean_secret_value(v)

    command: str | None = Field(default=None, max_length=4096)
    args: list[str] | None = Field(default=None, max_length=100)
    url: str | None = Field(default=None, max_length=2000)
    secret_ref: str | None = Field(default=None, max_length=255)
    secret_value: str | None = Field(default=None, max_length=8192)
    employee_id: str | None = None
    enabled: StrictBool | None = None


class McpServerPublic(BaseModel):
    model_config = ConfigDict(protected_namespaces=(), from_attributes=True)

    id: str
    company_id: str
    owner_user_id: str
    name: str
    transport: str
    command: str | None = None
    args: str | None = None
    url: str | None = None
    secret_ref: str | None = None
    employee_id: str | None = None
    discovered_tools: str | None = None
    health_status: str = "unknown"
    last_checked_at: datetime | None = None
    has_secret: bool = False
    enabled: bool
    created_at: datetime


def _mcp_public(server):
    d = {c.name: getattr(server, c.name) for c in server.__table__.columns}
    # secret_ref survives export/import but the secret does not:
    # report only a secret actually present in the local store.
    from app.secret_store import retrieve_secret as _retrieve_secret

    d["has_secret"] = bool(server.secret_ref) and _retrieve_secret(server.secret_ref) is not None
    d["secret_ref"] = None
    return McpServerPublic(**d)


# ============================================================
# Helpers
# ============================================================


async def get_employee_in_company(employee_id: str, company_id: str) -> Employee | None:
    async with db.async_session_factory() as session:
        stmt = select(Employee).where(Employee.id == employee_id, Employee.company_id == company_id)
        result = await session.execute(stmt)
        return result.scalar_one_or_none()


# ============================================================
# Tool Manifests
# ============================================================


@router.get("", response_model=list[ToolManifestPublic])
async def list_tools(
    user: User = Depends(get_current_user),
    employee_id: str | None = Query(None, description="Filter MCP tools for this employee's grants"),
):
    """List all built-in tool manifests, optionally including discovered MCP tools."""
    manifests = list_manifests()
    result = [
        ToolManifestPublic(
            name=m.name,
            description=m.description,
            parameters=m.parameters,
            permissions=m.permissions,
            risk=m.risk,
            source=m.source,
        )
        for m in manifests
    ]

    # If employee_id provided, include discovered MCP tools for enabled servers
    if employee_id:
        async with db.async_session_factory() as session:
            emp = await session.get(Employee, employee_id)
            if emp is None:
                raise NotFoundError("Employee not found")
            try:
                await require_company_role(session, emp.company_id, user, CompanyRole.VIEWER)
            except Exception:
                # Same 404 as a nonexistent employee (no existence leak).
                raise NotFoundError("Employee not found") from None
            # Get employee's grants
            grant_stmt = select(ToolGrant).where(ToolGrant.employee_id == employee_id)
            grants = (await session.execute(grant_stmt)).scalars().all()

            # Find MCP grants
            mcp_grant_tool_names = [g.tool_name for g in grants if g.tool_name.startswith("mcp.")]

            # Get enabled MCP servers for the employee's company
            if mcp_grant_tool_names:
                server_names = set()
                for tool_name in mcp_grant_tool_names:
                    parts = tool_name.split(".", 2)
                    if len(parts) >= 2:
                        server_names.add(parts[1])

                # Get servers
                for server_name in server_names:
                    server_stmt = select(McpServer).where(
                        McpServer.name == server_name,
                        McpServer.company_id == emp.company_id,
                        McpServer.enabled == True,
                    )
                    server = (await session.execute(server_stmt)).scalars().first()
                    if server:
                        try:
                            # Never execute MCP commands on a GET; use cache only.
                            discovered = sanitize_discovered_tools(
                                json.loads(server.discovered_tools) if getattr(server, "discovered_tools", None) else []
                            )
                            for tool in discovered:
                                tool_name_ns = f"mcp.{server_name}.{tool.get('name', '')}"
                                # Check if employee has grant for this tool
                                has_grant = any(g == tool_name_ns for g in mcp_grant_tool_names)
                                if has_grant:
                                    result.append(
                                        ToolManifestPublic(
                                            name=tool_name_ns,
                                            description=tool.get("description", ""),
                                            parameters=tool.get("parameters", {}),
                                            permissions=["mcp"],
                                            risk="medium",  # Default risk for MCP tools
                                            source="mcp",
                                        )
                                    )
                        except Exception:
                            pass  # Skip unreachable servers

    return result


# ============================================================
# MCP Server Tools Discovery
# ============================================================


class DiscoveredTool(BaseModel):
    model_config = ConfigDict(protected_namespaces=())

    name: str
    description: str = ""
    parameters: dict = {}
    source: str = "mcp"


class DiscoverResponse(BaseModel):
    model_config = ConfigDict(protected_namespaces=())

    server_id: str
    server_name: str
    tools: list[DiscoveredTool]
    error: str | None = None


@router.post("/mcp-servers/{server_id}/discover", response_model=DiscoverResponse)
async def discover_mcp_tools(
    server_id: str,
    company_id: str = Query(..., description="Company ID"),
    user: User = Depends(get_current_user),
):
    """Discover tools from an MCP server. Requires admin+ (executes stdio command)."""
    async with db.async_session_factory() as session:
        await require_company_role(session, company_id, user, CompanyRole.ADMIN)

        stmt = select(McpServer).where(
            McpServer.id == server_id,
            McpServer.company_id == company_id,
        )
        server = (await session.execute(stmt)).scalar_one_or_none()
        if not server:
            raise NotFoundError("MCP server not found")

        if server.transport == "stdio" and not getattr(user, "is_admin", False):
            raise ValidationError("stdio MCP discovery requires the instance admin")
        if not server.enabled:
            raise ValidationError("Cannot discover tools from disabled MCP server")

        # Validate transport requirements
        if server.transport == "stdio" and not server.command:
            raise ValidationError("stdio transport requires 'command'")
        if server.transport == "http" and not server.url:
            raise ValidationError("http transport requires 'url'")
        if server.transport == "http":
            # Re-check at call time: rows created before the URL rule
            # (or a public name now resolving to loopback/LAN) must not
            # become an SSRF channel for a company admin. A server the
            # instance admin owns may legitimately be local.
            from app.netenv import outbound_url_error, resolved_host_is_nonpublic

            _owner = await session.get(User, server.owner_user_id) if server.owner_user_id else None
            _allow_local = bool(getattr(user, "is_admin", False) or (_owner and _owner.is_admin))
            _url_err = outbound_url_error(server.url or "", allow_local=_allow_local, label="MCP server")
            if _url_err or (not _allow_local and await resolved_host_is_nonpublic(server.url or "")):
                raise ValidationError(_url_err or "MCP server URL resolves to a non-public address")

        try:
            from app.secret_store import retrieve_secret as _rs

            discovered = await mcp_discover_tools(
                server.command or "",
                json.loads(server.args) if server.args else [],
                server.transport,
                server.url,
                _rs(server.secret_ref) if server.secret_ref else None,
                timeout=10.0,
            )
            server.discovered_tools = json.dumps(discovered)
            server.health_status = "healthy"
            server.last_checked_at = datetime.now(UTC).replace(tzinfo=None)
            session.add(server)
            await session.commit()

            tools = [
                DiscoveredTool(
                    name=f"mcp.{server.name}.{t.get('name', '')}",
                    description=t.get("description", ""),
                    parameters=t.get("parameters", {}),
                    source="mcp",
                )
                for t in discovered
            ]

            return DiscoverResponse(
                server_id=server.id,
                server_name=server.name,
                tools=tools,
            )

        except Exception as e:
            # A failed discovery must not wipe the tools a previous
            # successful discovery found: the stored list stays
            # untouched and is returned alongside the error (a
            # malformed-reply "success" used to overwrite it with
            # [] and mark the server healthy; sweep 2026-12-31
            # 08:44 backend).
            server.health_status = "unhealthy"
            server.last_checked_at = datetime.now(UTC).replace(tzinfo=None)
            session.add(server)
            await session.commit()
            try:
                previous = sanitize_discovered_tools(
                    json.loads(server.discovered_tools)
                    if server.discovered_tools
                    else []
                )
            except (ValueError, RecursionError):
                previous = []
            return DiscoverResponse(
                server_id=server.id,
                server_name=server.name,
                tools=[
                    DiscoveredTool(
                        name=f"mcp.{server.name}.{t.get('name', '')}",
                        description=t.get("description", ""),
                        parameters=t.get("parameters", {}),
                        source="mcp",
                    )
                    for t in previous
                ],
                error=str(e) or "MCP discovery failed",
            )


# ============================================================
# Tool Grants
# ============================================================


async def _require_grant_tool_privilege(session, company_id: str, tool_name: str, user: User):
    """Instance-admin-only tools stay that way for grant create AND edit."""
    if tool_name == "code.execute" and not getattr(user, "is_admin", False):
        raise ValidationError("code.execute grants require the instance admin")
    if tool_name.startswith("mcp.") and not getattr(user, "is_admin", False):
        # A grant for a stdio server is host code execution; a grant
        # planted before the server exists would activate when the
        # instance admin later creates a stdio server with that name.
        _srv_name = tool_name.split(".", 2)[1]
        _srv = (
            await session.execute(
                select(McpServer).where(
                    McpServer.company_id == company_id, McpServer.name == _srv_name
                )
            )
        ).scalars().first()
        if _srv is None or _srv.transport == "stdio":
            raise ValidationError("Grants for stdio MCP servers require the instance admin")


def _normalize_grant_constraints(tool_name: str, constraints: dict | None) -> dict:
    """Validate/normalize grant constraints exactly as at create time.

    Shared by create and edit so an edited grant can never end up in
    a shape creation would have rejected. Returns the dict to store
    ({} means no constraints, stored as NULL by callers).
    """
    # Constraint shapes are enforced here so a malformed grant can
    # never widen access at check time (e.g. domains as a bare string
    # iterating into single characters).
    _cons = constraints or {}
    # Unknown constraint keys were silently stored/ignored: a
    # "commandz" typo on a code.execute grant left the default
    # command list in force while the admin believed theirs applied
    # (cycle hunt 2026-12-30 23:54).
    _unknown = sorted(set(_cons) - {"access", "paths", "domains", "commands"})
    if _unknown:
        raise ValidationError(
            f"Unknown grant constraint field(s): {', '.join(_unknown)}; "
            "allowed: access, commands, domains, paths"
        )
    for _key in ("paths", "domains", "commands"):
        if _key in _cons and (
            not isinstance(_cons[_key], list)
            or len(_cons[_key]) > 100
            or not all(isinstance(_v, str) and _v and len(_v) <= 4096 for _v in _cons[_key])
        ):
            raise ValidationError(
                f"Grant constraint '{_key}' must be a list of at most 100 non-empty strings"
            )
    # Filesystem/web access is the admin's explicit choice:
    # "restricted" (default) limits the employee to the listed
    # folders/domains; "full" is only ever stored when the admin
    # asked for it by name, never implied by empty constraints.
    _is_scoped_tool = tool_name.startswith(("filesystem.", "web."))
    if "access" in _cons and not _is_scoped_tool:
        raise ValidationError("Access mode applies only to filesystem and web tools")
    if _is_scoped_tool:
        _access = _cons.get("access", "restricted")
        if _access not in ("restricted", "full"):
            raise ValidationError("Grant access must be 'restricted' or 'full'")
        if _access == "full":
            # Store the choice alone so the grant list can never
            # show stale folders/domains next to full access.
            _cons = {"access": "full"}
        elif tool_name.startswith("filesystem."):
            if not _cons.get("paths"):
                raise ValidationError(
                    "Restricted filesystem grants need at least one allowed folder; "
                    "choose full access explicitly for unrestricted access"
                )
            # A relative folder would silently resolve against the
            # server's working directory -- never what the admin
            # typed. Require absolute (or ~) paths up front.
            from pathlib import Path as _P2

            for _path in _cons["paths"]:
                if "\x00" in _path:
                    # Path.resolve() raises ValueError on an embedded
                    # null byte; reject it as a clean 422, not a 500.
                    raise ValidationError("Filesystem grant folder contains a null byte")
                if not (_path.startswith("~") or _P2(_path).is_absolute()):
                    raise ValidationError(
                        f"Filesystem grant folder must be an absolute path: {_path!r}"
                    )
                if any(ch in _path for ch in "*?["):
                    # "/tmp/*" was accepted and stored, then never
                    # matched any real path — a silently broken
                    # grant (mega sweep 2026-12-31, cycle C).
                    # Grants are folders, not glob patterns.
                    raise ValidationError(
                        "Filesystem grant folder must be a plain folder "
                        f"path, not a wildcard pattern: {_path!r}"
                    )
            _cons = {"access": "restricted", "paths": _cons["paths"]}
        else:
            if not _cons.get("domains"):
                raise ValidationError(
                    "Restricted web grants need at least one allowed domain; "
                    "choose full access explicitly for unrestricted access"
                )
            # Admins paste URLs ("https://example.com/x",
            # "*.example.com", "example.com:443"); stored raw those
            # never match a hostname and the grant silently does
            # nothing. Normalize to the bare domain, reject garbage.
            import re as _re

            _domains: list[str] = []
            for _raw in _cons["domains"]:
                _d = _raw.strip().lower()
                _d = _re.sub(r"^[a-z][a-z0-9+.-]*://", "", _d)
                _d = _d.split("/")[0].split("?")[0].split("#")[0]
                _d = _d.rsplit("@", 1)[-1].split(":")[0]
                _d = _d.removeprefix("*.").lstrip(".").rstrip(".")
                if not _re.fullmatch(
                    r"[a-z0-9]([a-z0-9-]*[a-z0-9])?(\.[a-z0-9]([a-z0-9-]*[a-z0-9])?)*", _d
                ):
                    raise ValidationError(f"Invalid grant domain: {_raw!r}")
                if _d not in _domains:
                    _domains.append(_d)
            _cons = {"access": "restricted", "domains": _domains}
    if tool_name.startswith("filesystem.") and _cons.get("access") != "full":
        from pathlib import Path as _P

        for _path in _cons.get("paths", []):
            _resolved = _P(_path).expanduser().resolve()
            if str(_resolved) in ("/", str(_P.home()), "/home", "/etc", "/usr", "/var", "/root", "/System", "/Windows") or _resolved == _P(_resolved.anchor) or (len(_resolved.parts) > 1 and _resolved.parts[1] in ("proc", "sys", "dev")):
                raise ValidationError("Filesystem grant path is too broad; choose a specific folder, or full access explicitly")
    return _cons


@router.post("/grants", response_model=GrantPublic, status_code=status.HTTP_201_CREATED)
async def create_grant(
    grant_in: GrantCreate,
    company_id: str = Query(..., description="Company ID"),
    user: User = Depends(get_current_user),
):
    """Create a tool grant for an employee. Requires admin+."""
    async with db.async_session_factory() as session:
        await require_company_role(session, company_id, user, CompanyRole.ADMIN)

        employee = await get_employee_in_company(grant_in.employee_id, company_id)
        if not employee:
            raise NotFoundError("Employee not found")
        await _require_grant_tool_privilege(session, company_id, grant_in.tool_name, user)
        grant_in.constraints = _normalize_grant_constraints(
            grant_in.tool_name, grant_in.constraints
        ) or None

        # Check if grant already exists
        stmt = select(ToolGrant).where(
            ToolGrant.employee_id == grant_in.employee_id,
            ToolGrant.tool_name == grant_in.tool_name,
            ToolGrant.company_id == company_id,
        )
        existing = (await session.execute(stmt)).scalars().first()
        if existing:
            raise ValidationError(f"Grant for tool '{grant_in.tool_name}' already exists for this employee")

        grant = ToolGrant(
            company_id=company_id,
            employee_id=grant_in.employee_id,
            owner_user_id=user.id,
            tool_name=grant_in.tool_name,
            constraints=json.dumps(grant_in.constraints) if grant_in.constraints else None,
        )
        session.add(grant)
        try:
            await session.commit()
        except IntegrityError:
            # Concurrent duplicate creates race past the check above;
            # the unique index turns the loser into a clean 422
            # instead of a duplicate row (which used to 500 every
            # later grant create/execute for that employee+tool).
            await session.rollback()
            raise ValidationError(
                f"Grant for tool '{grant_in.tool_name}' already exists for this employee"
            ) from None
        await session.refresh(grant)

    return GrantPublic.model_validate(grant)


@router.get("/grants", response_model=list[GrantPublic])
async def list_grants(
    company_id: str | None = Query(None, description="Company ID (optional - lists across all accessible companies)"),
    employee_id: str | None = Query(None, description="Filter by employee"),
    user: User = Depends(get_current_user),
):
    """List tool grants for a company, optionally filtered by employee. Requires viewer+."""
    async with db.async_session_factory() as session:
        if company_id:
            await require_company_role(session, company_id, user, CompanyRole.VIEWER)
            stmt = select(ToolGrant).where(ToolGrant.company_id == company_id)
        else:
            accessible = await accessible_company_ids(session, user.id)
            if not accessible:
                return []
            stmt = select(ToolGrant).where(ToolGrant.company_id.in_(accessible))

        if employee_id:
            stmt = stmt.where(ToolGrant.employee_id == employee_id)
        stmt = stmt.order_by(ToolGrant.created_at.desc())
        result = await session.execute(stmt)
        grants = result.scalars().all()

    return [GrantPublic.model_validate(g) for g in grants]


@router.patch("/grants/{grant_id}", response_model=GrantPublic)
async def update_grant(
    grant_id: str,
    grant_in: GrantUpdate,
    company_id: str = Query(..., description="Company ID"),
    user: User = Depends(get_current_user),
):
    """Edit a grant's access/constraints. Requires admin+.

    Employee and tool stay fixed; the new constraints go through
    exactly the create-time validation, so restricted still needs a
    folder/domain and full is stored bare as {"access": "full"}.
    """
    async with db.async_session_factory() as session:
        await require_company_role(session, company_id, user, CompanyRole.ADMIN)

        stmt = select(ToolGrant).where(
            ToolGrant.id == grant_id,
            ToolGrant.company_id == company_id,
        )
        grant = (await session.execute(stmt)).scalar_one_or_none()
        if not grant:
            raise NotFoundError("Grant not found")
        if grant_in.employee_id is not None and grant_in.employee_id != grant.employee_id:
            raise ValidationError("A grant's employee cannot be changed; revoke and re-grant instead")
        if grant_in.tool_name is not None and grant_in.tool_name != grant.tool_name:
            raise ValidationError("A grant's tool cannot be changed; revoke and re-grant instead")
        if "constraints" not in grant_in.model_fields_set:
            raise ValidationError("Nothing to update: send the new constraints")
        await _require_grant_tool_privilege(session, company_id, grant.tool_name, user)
        _cons = _normalize_grant_constraints(grant.tool_name, grant_in.constraints)
        grant.constraints = json.dumps(_cons) if _cons else None
        session.add(grant)
        await session.commit()
        await session.refresh(grant)

    return GrantPublic.model_validate(grant)


@router.delete("/grants/{grant_id}")
async def delete_grant(
    grant_id: str,
    company_id: str = Query(..., description="Company ID"),
    user: User = Depends(get_current_user),
):
    """Delete a tool grant. Requires admin+."""
    async with db.async_session_factory() as session:
        await require_company_role(session, company_id, user, CompanyRole.ADMIN)

        stmt = select(ToolGrant).where(
            ToolGrant.id == grant_id,
            ToolGrant.company_id == company_id,
        )
        grant = (await session.execute(stmt)).scalar_one_or_none()
        if not grant:
            raise NotFoundError("Grant not found")

        # Claim the row: concurrent deletes must not all report
        # success for a grant only one of them removed.
        result = await session.execute(
            delete(ToolGrant).where(
                ToolGrant.id == grant_id,
                ToolGrant.company_id == company_id,
            )
        )
        if result.rowcount != 1:
            await session.rollback()
            raise NotFoundError("Grant not found")
        await session.commit()

    return {"message": "Grant deleted"}


# ============================================================
# Tool Execution
# ============================================================


@router.post("/execute", response_model=ExecuteResponse)
async def execute_tool_endpoint(
    request: ExecuteRequest,
    company_id: str = Query(..., description="Company ID"),
    user: User = Depends(get_current_user),
):
    """Execute a tool for an employee. Requires admin+ for manual execution."""
    async with db.async_session_factory() as session:
        await require_company_role(session, company_id, user, CompanyRole.ADMIN)

        employee = await get_employee_in_company(request.employee_id, company_id)
        if not employee:
            raise NotFoundError("Employee not found")

        # Manual execution of host-level tools is instance-admin only;
        # company admins manage grants/servers but must not run code or
        # stdio MCP commands themselves. (Employee task runs still use
        # the grants the instance admin approved.)
        if not getattr(user, "is_admin", False):
            if request.tool_name == "code.execute":
                raise ValidationError("code.execute requires the instance admin")
            if request.tool_name.startswith("mcp."):
                _srv_name = request.tool_name.split(".", 2)[1] if request.tool_name.count(".") >= 2 else ""
                _srv = (
                    await session.execute(
                        select(McpServer).where(
                            McpServer.company_id == company_id, McpServer.name == _srv_name
                        )
                    )
                ).scalars().first()
                if _srv is not None and _srv.transport == "stdio":
                    raise ValidationError("stdio MCP execution requires the instance admin")

        # Validate task if provided
        if request.task_id:
            from app.models.task import Task

            stmt = select(Task).where(
                Task.id == request.task_id,
                Task.company_id == company_id,
                Task.employee_id == request.employee_id,
            )
            task = (await session.execute(stmt)).scalar_one_or_none()
            if not task:
                raise NotFoundError("Task not found")

        result = await execute_tool(
            session,
            company_id=company_id,
            employee_id=request.employee_id,
            task_id=request.task_id,
            tool_name=request.tool_name,
            args=request.args,
        )
        await session.commit()

    if not result["ok"] and "PermissionDenied" in (result.get("error") or ""):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=result["error"],
        )

    return ExecuteResponse(**result)


# ============================================================
# Tool Execution Audit Log
# ============================================================


@router.get("/executions", response_model=list[ExecutionPublic])
async def list_executions(
    company_id: str | None = Query(None, description="Company ID (optional - lists across all accessible companies)"),
    employee_id: str | None = Query(None, description="Filter by employee"),
    limit: int = Query(100, ge=1, le=1000, description="Max results"),
    user: User = Depends(get_current_user),
):
    """Get tool execution audit log, newest first. Requires viewer+."""
    async with db.async_session_factory() as session:
        if company_id:
            await require_company_role(session, company_id, user, CompanyRole.VIEWER)
            stmt = select(ToolExecution).where(ToolExecution.company_id == company_id)
        else:
            accessible = await accessible_company_ids(session, user.id)
            if not accessible:
                return []
            stmt = select(ToolExecution).where(ToolExecution.company_id.in_(accessible))

        if employee_id:
            stmt = stmt.where(ToolExecution.employee_id == employee_id)
        stmt = stmt.order_by(ToolExecution.created_at.desc()).limit(limit)
        result = await session.execute(stmt)
        executions = result.scalars().all()

    return [ExecutionPublic.model_validate(e) for e in executions]


# ============================================================
# MCP Servers (store only; client in next batch)
# ============================================================


@router.post("/mcp-servers", response_model=McpServerPublic, status_code=status.HTTP_201_CREATED)
async def create_mcp_server(
    server_in: McpServerCreate,
    company_id: str = Query(..., description="Company ID"),
    user: User = Depends(get_current_user),
):
    """Create an MCP server configuration. Requires admin+."""
    async with db.async_session_factory() as session:
        await require_company_role(session, company_id, user, CompanyRole.ADMIN)

        if server_in.transport == "stdio" and not getattr(user, "is_admin", False):
            raise ValidationError("stdio MCP servers require the instance admin")
        # Validate transport-specific fields
        if server_in.transport == "stdio" and not (server_in.command or "").strip():
            raise ValidationError("stdio transport requires 'command'")
        if server_in.transport == "http" and not server_in.url:
            raise ValidationError("http transport requires 'url'")
        if server_in.transport == "http":
            # A company admin must not point the backend at loopback/LAN
            # services (SSRF) or send a bearer secret over plaintext
            # http; same rule as provider base URLs.
            from app.netenv import outbound_url_error

            _url_err = outbound_url_error(
                server_in.url or "",
                allow_local=bool(getattr(user, "is_admin", False)),
                label="MCP server",
            )
            if _url_err:
                raise ValidationError(_url_err)

        if server_in.employee_id:
            emp = await session.get(Employee, server_in.employee_id)
            if not emp or emp.company_id != company_id:
                raise NotFoundError("Employee not found")
        _dup = (
            await session.execute(
                select(McpServer).where(
                    McpServer.company_id == company_id, McpServer.name == server_in.name
                )
            )
        ).scalars().first()
        if _dup:
            raise ValidationError(f"An MCP server named '{server_in.name}' already exists in this company")
        secret_ref = None  # never accept a client-supplied secret_ref
        if server_in.secret_value:
            import uuid as _uuid

            from app.secret_store import store_secret

            secret_ref = f"mcp-{_uuid.uuid4()}"
            store_secret(secret_ref, server_in.secret_value)
        server = McpServer(
            company_id=company_id,
            owner_user_id=user.id,
            name=server_in.name,
            transport=server_in.transport,
            command=server_in.command,
            args=json.dumps(server_in.args) if server_in.args else None,
            url=server_in.url,
            secret_ref=secret_ref,
            employee_id=server_in.employee_id,
            enabled=server_in.enabled,
        )
        session.add(server)
        try:
            await session.commit()
        except Exception:
            await session.rollback()
            if secret_ref:
                from app.secret_store import delete_secret

                delete_secret(secret_ref)
            raise
        await session.refresh(server)

    return _mcp_public(server)


@router.get("/mcp-servers", response_model=list[McpServerPublic])
async def list_mcp_servers(
    company_id: str | None = Query(None, description="Company ID (optional - lists across all accessible companies)"),
    employee_id: str | None = Query(None),
    user: User = Depends(get_current_user),
):
    """List MCP servers for a company. Requires viewer+."""
    async with db.async_session_factory() as session:
        if company_id:
            await require_company_role(session, company_id, user, CompanyRole.VIEWER)
            stmt = select(McpServer).where(McpServer.company_id == company_id)
        else:
            accessible = await accessible_company_ids(session, user.id)
            if not accessible:
                return []
            stmt = select(McpServer).where(McpServer.company_id.in_(accessible))

        if employee_id:
            stmt = stmt.where((McpServer.employee_id == employee_id) | (McpServer.employee_id.is_(None)))
        stmt = stmt.order_by(McpServer.created_at.desc())
        result = await session.execute(stmt)
        servers = result.scalars().all()

    return [_mcp_public(s) for s in servers]


@router.get("/mcp-servers/{server_id}", response_model=McpServerPublic)
async def get_mcp_server(
    server_id: str,
    company_id: str = Query(..., description="Company ID"),
    user: User = Depends(get_current_user),
):
    """Get an MCP server by ID. Requires viewer+."""
    async with db.async_session_factory() as session:
        await require_company_role(session, company_id, user, CompanyRole.ADMIN)

        stmt = select(McpServer).where(
            McpServer.id == server_id,
            McpServer.company_id == company_id,
        )
        server = (await session.execute(stmt)).scalar_one_or_none()
        if not server:
            raise NotFoundError("MCP server not found")

    return _mcp_public(server)


@router.patch("/mcp-servers/{server_id}", response_model=McpServerPublic)
async def update_mcp_server(
    server_id: str,
    server_in: McpServerUpdate,
    company_id: str = Query(..., description="Company ID"),
    user: User = Depends(get_current_user),
):
    """Update an MCP server. Requires admin+."""
    async with db.async_session_factory() as session:
        await require_company_role(session, company_id, user, CompanyRole.ADMIN)

        stmt = select(McpServer).where(
            McpServer.id == server_id,
            McpServer.company_id == company_id,
        )
        server = (await session.execute(stmt)).scalar_one_or_none()
        if not server:
            raise NotFoundError("MCP server not found")

        # Host-level servers (stdio) and secret-bearing servers are
        # instance-admin managed: a company admin must not repoint the
        # URL/name/enabled/employee of a server whose secret would then
        # be sent to an attacker endpoint, or re-enable a stdio server
        # the instance admin disabled.
        _touched = server_in.model_dump(exclude_none=True)
        if (
            (server.transport == "stdio" or server.secret_ref or server_in.transport == "stdio")
            and _touched
            and not getattr(user, "is_admin", False)
        ):
            raise ValidationError("stdio/secret-bearing MCP changes require the instance admin")
        if "url" in _touched or "transport" in _touched:
            _eff_transport = server_in.transport or server.transport
            _eff_url = server_in.url if server_in.url is not None else server.url
            if _eff_transport == "http":
                from app.netenv import outbound_url_error

                _url_err = outbound_url_error(
                    _eff_url or "",
                    allow_local=bool(getattr(user, "is_admin", False)),
                    label="MCP server",
                )
                if _url_err:
                    raise ValidationError(_url_err)
        # Merged-state transport validation, same rule as create:
        # switching http->stdio without a command (or blanking the
        # command of a stdio server) stored a server that could
        # never start and only failed at discover time (real-use
        # sweep 2026-12-31 07:54 backend).
        _eff_transport2 = server_in.transport or server.transport
        _eff_command = server_in.command if server_in.command is not None else server.command
        if _eff_transport2 == "stdio" and not (_eff_command or "").strip():
            raise ValidationError("stdio transport requires 'command'")
        if server_in.name is not None and server_in.name != server.name:
            _dup = (
                await session.execute(
                    select(McpServer).where(
                        McpServer.company_id == company_id, McpServer.name == server_in.name
                    )
                )
            ).scalars().first()
            if _dup:
                raise ValidationError(f"An MCP server named '{server_in.name}' already exists in this company")
        if server_in.employee_id:
            _emp = await session.get(Employee, server_in.employee_id)
            if not _emp or _emp.company_id != company_id:
                raise NotFoundError("Employee not found")
        # Update fields
        if server_in.name is not None:
            server.name = server_in.name
        if server_in.transport is not None:
            server.transport = server_in.transport
        if server_in.command is not None:
            server.command = server_in.command
        if server_in.args is not None:
            server.args = json.dumps(server_in.args)
        if server_in.url is not None:
            server.url = server_in.url
        _old_secret_ref = server.secret_ref
        _new_secret_ref = None
        if "secret_value" in server_in.model_fields_set:
            if server_in.secret_value:
                import uuid as _uuid

                from app.secret_store import store_secret

                _new_secret_ref = f"mcp-{_uuid.uuid4()}"
                store_secret(_new_secret_ref, server_in.secret_value)
                server.secret_ref = _new_secret_ref
            else:
                # Explicit empty/null secret clears the stored key.
                server.secret_ref = None
        if server_in.employee_id is not None:
            server.employee_id = server_in.employee_id or None
        if server_in.enabled is not None:
            server.enabled = server_in.enabled

        session.add(server)
        try:
            await session.commit()
        except Exception:
            await session.rollback()
            if _new_secret_ref:
                from app.secret_store import delete_secret

                delete_secret(_new_secret_ref)
            raise
        if (
            "secret_value" in server_in.model_fields_set
            and _old_secret_ref
            and _old_secret_ref != _new_secret_ref
        ):
            from app.secret_store import delete_secret

            delete_secret(_old_secret_ref)
        await session.refresh(server)

    return _mcp_public(server)


@router.delete("/mcp-servers/{server_id}")
async def delete_mcp_server(
    server_id: str,
    company_id: str = Query(..., description="Company ID"),
    user: User = Depends(get_current_user),
):
    """Delete an MCP server. Requires admin+."""
    async with db.async_session_factory() as session:
        await require_company_role(session, company_id, user, CompanyRole.ADMIN)

        stmt = select(McpServer).where(
            McpServer.id == server_id,
            McpServer.company_id == company_id,
        )
        server = (await session.execute(stmt)).scalar_one_or_none()
        if not server:
            raise NotFoundError("MCP server not found")
        if (server.transport == "stdio" or server.secret_ref) and not getattr(user, "is_admin", False):
            raise ValidationError("Deleting stdio/secret-bearing MCP servers requires the instance admin")
        _secret_ref = server.secret_ref
        result = await session.execute(
            delete(McpServer).where(
                McpServer.id == server_id,
                McpServer.company_id == company_id,
            )
        )
        if result.rowcount != 1:
            await session.rollback()
            raise NotFoundError("MCP server not found")
        await session.commit()
        if _secret_ref:
            from app.secret_store import delete_secret

            delete_secret(_secret_ref)

    return {"message": "MCP server deleted"}
