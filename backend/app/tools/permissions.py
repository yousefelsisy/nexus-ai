"""Tool permission checking logic."""

import json
from pathlib import Path
from urllib.parse import urlparse

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.tool_grant import ToolGrant


async def check_grant(
    session: AsyncSession,
    employee_id: str,
    tool_name: str,
    args: dict,
) -> tuple[bool, str, ToolGrant | None]:
    """
    Check if an employee has a grant for a tool and if the arguments satisfy constraints.

    Returns:
        (allowed: bool, reason: str, grant: ToolGrant | None)
    """
    # Find the grant
    stmt = select(ToolGrant).where(
        ToolGrant.employee_id == employee_id,
        ToolGrant.tool_name == tool_name,
    )
    result = await session.execute(stmt.order_by(ToolGrant.created_at))
    # first(), not scalar_one_or_none(): a legacy database may hold
    # duplicate grants (created before the unique index existed);
    # executing a tool must never 500 on that broken state. The
    # earliest grant wins deterministically.
    grant = result.scalars().first()

    if not grant:
        return False, f"No grant found for tool '{tool_name}'", None

    # Parse constraints
    constraints = {}
    if grant.constraints:
        try:
            constraints = json.loads(grant.constraints)
        except json.JSONDecodeError:
            return False, "Invalid grant constraints (malformed JSON)", grant
        if not isinstance(constraints, dict):
            return False, "Invalid grant constraints (not an object)", grant
    if not isinstance(args, dict):
        return False, "Tool arguments must be an object", grant

    # Check constraints based on tool prefix
    if tool_name.startswith("filesystem."):
        return _check_filesystem_constraints(grant, constraints, args)
    elif tool_name.startswith("web."):
        return _check_web_constraints(grant, constraints, args)
    elif tool_name == "code.execute":
        return _check_code_execute_constraints(grant, constraints, args)

    # No specific constraints for this tool type
    return True, "Grant allows execution", grant


def _access_mode(constraints: dict) -> str | None:
    """Admin-chosen access: "restricted" (default) or "full"; None if invalid."""
    access = constraints.get("access", "restricted")
    return access if access in ("restricted", "full") else None


def _check_filesystem_constraints(grant: ToolGrant, constraints: dict, args: dict) -> tuple[bool, str, ToolGrant]:
    """Check filesystem path constraints.

    Restricted grants (the default) only allow the listed folders.
    A full grant is an explicit admin choice and allows any path --
    except credential files, sensitive directories, and the app
    database, which stay blocked either way.
    """
    access = _access_mode(constraints)
    if access is None:
        return False, "Grant access mode is malformed", grant
    allowed_paths = constraints.get("paths", [])
    if access == "restricted":
        if not isinstance(allowed_paths, list) or not all(isinstance(p, str) for p in allowed_paths):
            return False, "Grant paths constraint is malformed", grant
        if not allowed_paths:
            return False, "Grant has no allowed paths configured", grant

    path = args.get("path")
    if not path or not isinstance(path, str):
        return False, "Missing 'path' argument", grant

    # Resolve absolute path, following symlinks
    try:
        requested_path = Path(path).expanduser().resolve()
    except (OSError, ValueError) as e:
        return False, f"Invalid path: {e}", grant

    # Check for path traversal attempts
    try:
        requested_path.relative_to(requested_path.anchor)
    except ValueError:
        return False, "Path traversal attempt detected", grant

    # Credential files are blocked wherever they live: reading
    # jwt.secret forges instance-admin tokens, and writing it plants a
    # known secret for the next restart. Same for the app database.
    import re as _re

    _name = requested_path.name.lower()
    if (
        _name in (
            "jwt.secret", "secrets.json", "secret.key", ".env",
            ".npmrc", ".netrc", ".pypirc", ".git-credentials",
            ".dockercfg", "credentials",
        )
        or _name.startswith((".env.", "credentials"))
        # secret/password as a name component (app-secret.txt,
        # passwords.json) -- not a substring, so secretary-notes.txt
        # stays readable.
        or _re.search(r"(^|[._-])secrets?([._-]|$)", _name)
        or _re.search(r"(^|[._-])passwords?([._-]|$)", _name)
        or _name.endswith((".pem", ".key", ".keystore", ".pfx", ".p12"))
        or _name.startswith(("id_rsa", "id_ed25519", "id_ecdsa"))
    ):
        return False, "Path is a credential file", grant
    import os as _os

    from app.config import settings as _settings

    _db_match = _re.match(r"sqlite(?:\+aiosqlite)?:///(.+)", _settings.DATABASE_URL or "")
    if _db_match and _db_match.group(1) != ":memory:":
        from urllib.parse import unquote as _unquote

        _db_path = Path(_unquote(_db_match.group(1))).expanduser().resolve()
        if requested_path in (_db_path, Path(str(_db_path) + "-wal"), Path(str(_db_path) + "-shm")):
            return False, "Path is the application database", grant

    # /proc, /sys, /dev are never grantable, even restricted/full:
    # /proc/<pid>/environ leaks the server process environment
    # (API keys passed via env), /dev holds raw disks, and /sys
    # exposes kernel/device state (real-use sweep 2026-12-31
    # 07:54 backend: a restricted /proc/self grant read environ).
    _sensitive = [Path.home() / ".ssh", Path.home() / ".nexus-ai", Path.home() / ".aws", Path.home() / ".gnupg", Path.home() / ".kube", Path.home() / ".docker", Path("/proc"), Path("/sys"), Path("/dev")]
    # The packaged desktop app keeps jwt.secret/secrets.json/nexus.db
    # under its userData data dir (NEXUS_SECRET_DIR/NEXUS_DATA_DIR),
    # not ~/.nexus-ai; those locations are just as sensitive.
    for _env in ("NEXUS_SECRET_DIR", "NEXUS_DATA_DIR"):
        if _os.environ.get(_env):
            _sensitive.append(Path(_os.environ[_env]).expanduser())
    # Managed project folders live under ~/.nexus-ai/projects and are a
    # legitimate grant target; the rest of ~/.nexus-ai (jwt.secret,
    # secrets.json, secret.key) stays blocked.
    _projects_root = Path(_os.environ.get("NEXUS_PROJECTS_DIR") or Path.home() / ".nexus-ai" / "projects").expanduser().resolve()
    _in_projects = requested_path == _projects_root or _projects_root in requested_path.parents
    for _sp in _sensitive:
        try:
            requested_path.relative_to(_sp.resolve())
            if _in_projects and _sp.resolve() in (_projects_root, *_projects_root.parents):
                continue
            return False, "Path is in a sensitive directory", grant
        except ValueError:
            continue
    if access == "full":
        return True, "Full filesystem access granted by admin", grant
    # Check if requested path is within any allowed path
    for allowed in allowed_paths:
        try:
            allowed_path = Path(allowed).expanduser().resolve()
            # Check if requested path is inside allowed path
            requested_path.relative_to(allowed_path)
            return True, "Path allowed by grant", grant
        except ValueError:
            # requested_path is not relative to allowed_path
            continue

    return False, f"Path '{path}' not within any allowed grant paths", grant


def _check_web_constraints(grant: ToolGrant, constraints: dict, args: dict) -> tuple[bool, str, ToolGrant]:
    """Check web domain constraints.

    Restricted grants (the default) only allow the listed domains.
    A full grant is an explicit admin choice and allows any public
    site; the SSRF guard in the fetcher still blocks private,
    loopback, and reserved addresses either way.
    """
    access = _access_mode(constraints)
    if access is None:
        return False, "Grant access mode is malformed", grant
    allowed_domains = constraints.get("domains", [])
    if access == "restricted":
        if not isinstance(allowed_domains, list) or not all(isinstance(d, str) for d in allowed_domains):
            return False, "Grant domains constraint is malformed", grant
        allowed_domains = [d.lower().lstrip(".") for d in allowed_domains]
        if not allowed_domains:
            return False, "Grant has no allowed domains configured", grant

    url = args.get("url") or args.get("query")
    if not url or not isinstance(url, str):
        return False, "Missing 'url' or 'query' argument", grant
    if access == "full":
        return True, "Full web access granted by admin", grant

    # For web.search, we need to extract domain from search results
    # For now, we allow search if any domain is allowed
    if "://" not in url:
        # It's a search query, allow if any domain is configured
        return True, "Search query allowed (domain check on results)", grant

    try:
        parsed = urlparse(url)
        host = parsed.hostname or ""
    except Exception:
        return False, "Invalid URL", grant

    # Check if host matches any allowed domain (exact or subdomain)
    for allowed in allowed_domains:
        if host == allowed or host.endswith("." + allowed):
            return True, f"Domain '{host}' allowed by grant", grant

    return False, f"Domain '{host}' not in allowed domains: {allowed_domains}", grant


def _check_code_execute_constraints(grant: ToolGrant, constraints: dict, args: dict) -> tuple[bool, str, ToolGrant]:
    """Check code execution constraints."""
    allowed_commands = constraints.get("commands", ["python"])
    if not isinstance(allowed_commands, list):
        return False, "Grant commands constraint is malformed", grant
    language = args.get("language", "python")

    if language not in allowed_commands:
        return False, f"Language '{language}' not in allowed commands: {allowed_commands}", grant

    return True, "Code execution allowed", grant
