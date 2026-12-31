"""Archived-company freeze.

Yousef's decision (2026-12-29): archiving a company freezes it for
real. Reads, unarchiving and hard delete stay allowed; every other
write or provider-spending action scoped to that company is refused
with 409, whether it arrives through the UI, a direct API call, an
entity-id-only route, an invite token, or the background scheduler.

The guard is middleware on purpose: company scope reaches the API as
a path segment, a query parameter, a JSON field, or only implicitly
through another row (task/employee/thread/... id). Checking each
router by hand is exactly how one route gets missed, so resolution
is centralised here and routers keep their own permission checks.
"""

from __future__ import annotations

import json

from fastapi import Request
from fastapi.responses import JSONResponse
from sqlalchemy import bindparam, text

from app import db
from app.errors import ErrorCodes, error_response

ARCHIVED_FROZEN_MESSAGE = (
    "Company is archived and frozen. Unarchive it to make changes."
)

_MUTATING = {"POST", "PUT", "PATCH", "DELETE"}

# JSON/query field name -> table whose row carries company_id.
_ENTITY_TABLES = {
    "employee_id": "employees",
    "manager_id": "employees",
    "participant_ids": "employees",
    "task_id": "tasks",
    "thread_id": "chat_threads",
    "department_id": "departments",
    "project_id": "projects",
    "memory_id": "memories",
    "grant_id": "tool_grants",
    "approval_id": "approval_requests",
    "proposal_id": "proposals",
    "hr_id": "hiring_requests",
    "request_id": "hiring_requests",
    "meeting_id": "meetings",
    "schedule_id": "work_schedules",
    "card_id": "board_cards",
    "invite_id": "company_invites",
    "notification_id": "notifications",
    "visual_memory_id": "visual_memories",
    "simulation_id": "simulations",
    "mcp_server_id": "mcp_servers",
    "skill_id": "skills",
}

# First path segment -> table for /segment/{entity_id}/... routes.
_PATH_ENTITY_TABLES = {
    "employees": "employees",
    "tasks": "tasks",
    "approvals": "approval_requests",
    "memory": "memories",
    "projects": "projects",
    "skills": "skills",
}


def _collect_ids(value, found: dict[str, set[str]]) -> None:
    if isinstance(value, dict):
        for key, item in value.items():
            if key == "company_id" and isinstance(item, str) and item:
                found.setdefault("companies", set()).add(item)
            elif key in _ENTITY_TABLES:
                table = _ENTITY_TABLES[key]
                if isinstance(item, str) and item:
                    found.setdefault(table, set()).add(item)
                elif isinstance(item, list):
                    for entry in item:
                        if isinstance(entry, str) and entry:
                            found.setdefault(table, set()).add(entry)
            _collect_ids(item, found)
    elif isinstance(value, list):
        for item in value:
            _collect_ids(item, found)


def _path_ids(path: str, found: dict[str, set[str]]) -> None:
    parts = [p for p in path.split("/") if p]
    if not parts:
        return
    # /companies/{id}/... and company-scoped roots /office/{id},
    # /boards/{id}/cards, /budgets?company_id= (query, handled below).
    if (
        parts[0] in ("companies", "office", "boards")
        and len(parts) >= 2
        and parts[1] not in ("from-template", "invites")
    ):
        found.setdefault("companies", set()).add(parts[1])
    if parts[0] in _PATH_ENTITY_TABLES and len(parts) >= 2:
        # /skills/employees/{employee_id}[/{skill_id}] nests the ids.
        if parts[0] == "skills" and parts[1] == "employees" and len(parts) >= 3:
            found.setdefault("employees", set()).add(parts[2])
            if len(parts) >= 4:
                found.setdefault("skills", set()).add(parts[3])
        elif parts[1] not in ("import", "import-zip", "retention"):
            found.setdefault(_PATH_ENTITY_TABLES[parts[0]], set()).add(parts[1])
    if parts[0] == "org" and len(parts) >= 3 and parts[1] == "departments":
        found.setdefault("departments", set()).add(parts[2])
    if parts[0] == "hiring" and len(parts) >= 3 and parts[1] == "requests":
        found.setdefault("hiring_requests", set()).add(parts[2])
    if parts[0] == "actions" and len(parts) >= 3 and parts[1] == "proposals":
        found.setdefault("proposals", set()).add(parts[2])
    if parts[0] == "chat" and len(parts) >= 3 and parts[1] == "threads":
        # /chat/threads/{thread_id}/messages and
        # /chat/threads/{employee_id}/directive share the shape.
        table = "employees" if len(parts) >= 4 and parts[3] == "directive" else "chat_threads"
        found.setdefault(table, set()).add(parts[2])
    if parts[0] == "tools" and len(parts) >= 3:
        if parts[1] == "grants":
            found.setdefault("tool_grants", set()).add(parts[2])
        elif parts[1] == "mcp-servers":
            found.setdefault("mcp_servers", set()).add(parts[2])
    if parts[0] == "budgets" and len(parts) >= 3 and parts[1] == "employees":
        found.setdefault("employees", set()).add(parts[2])


async def _archived_company_ids(found: dict[str, set[str]]) -> set[str]:
    """Resolve every referenced row to its company; return archived ones."""
    company_ids: set[str] = set(found.get("companies", set()))
    async with db.async_session_factory() as session:
        for table, ids in found.items():
            if table == "companies" or not ids:
                continue
            # Table names come only from the fixed maps above.
            rows = (
                await session.execute(
                    text(
                        f"SELECT DISTINCT company_id FROM {table} "
                        "WHERE id IN :ids AND company_id IS NOT NULL"
                    ).bindparams(bindparam("ids", expanding=True)),
                        {"ids": list(ids)},
                )
            ).scalars().all()
            company_ids.update(rows)
        if not company_ids:
            return set()
        rows = (
            await session.execute(
                text(
                    "SELECT id FROM companies WHERE status = 'archived' "
                    "AND id IN :ids"
                ).bindparams(bindparam("ids", expanding=True)),
                    {"ids": list(company_ids)},
            )
        ).scalars().all()
        return set(rows)


async def any_archived_company() -> bool:
    """True when any company is archived (whole-instance freeze)."""
    async with db.async_session_factory() as session:
        row = (
            await session.execute(
                text("SELECT 1 FROM companies WHERE status = 'archived' LIMIT 1")
            )
        ).first()
        return row is not None


async def _invite_company_archived(token: str) -> bool:
    """Invite-join carries only a token; resolve it to its company."""
    if not token:
        return False
    from app.collab.router import hash_code

    async with db.async_session_factory() as session:
        row = (
            await session.execute(
                text(
                    "SELECT c.status FROM company_invites i "
                    "JOIN companies c ON c.id = i.company_id "
                    "WHERE i.code_hash = :hash"
                ),
                {"hash": hash_code(token)},
            )
        ).first()
        return bool(row and row[0] == "archived")


def _is_allowed_company_action(method: str, path: str, body) -> bool:
    """Unarchive / archive / hard-delete of the company itself."""
    parts = [p for p in path.split("/") if p]
    if len(parts) < 2 or parts[0] != "companies":
        return False
    if method == "DELETE" and len(parts) == 2:
        return True
    if method == "POST" and len(parts) == 3 and parts[2] == "archive":
        return True
    if method == "PATCH" and len(parts) == 2 and isinstance(body, dict):
        # Only a pure status flip (unarchive, or re-archive) may pass;
        # renaming/budget edits on a frozen company stay frozen.
        keys = {k for k, v in body.items() if v is not None}
        return keys <= {"status"} and body.get("status") in ("active", "archived")
    return False


async def _caller(request: Request) -> tuple[str, bool] | None:
    """(user_id, is_admin) for a valid access token, else None.

    The freeze 409 must not leak that an archived company exists to
    callers who could not otherwise see it: unauthenticated requests
    and non-members fall through to the routers, which answer with
    their normal 401/403/404. Only members (and instance admins, who
    can see every company) get the frozen response.
    """
    auth = request.headers.get("authorization", "")
    if not auth.lower().startswith("bearer "):
        return None
    try:
        from app.auth import decode_token

        payload = decode_token(auth[7:].strip())
    except Exception:
        return None
    if payload.get("type") != "access":
        return None
    user_id = payload.get("sub")
    if not isinstance(user_id, str) or not user_id:
        return None
    async with db.async_session_factory() as session:
        row = (
            await session.execute(
                text(
                    "SELECT is_admin FROM users "
                    "WHERE id = :id AND is_active = 1"
                ),
                {"id": user_id},
            )
        ).first()
    if row is None:
        return None
    return user_id, bool(row[0])


async def _may_see_frozen(request: Request, frozen_ids: set[str]) -> bool:
    caller = await _caller(request)
    if caller is None:
        return False
    user_id, is_admin = caller
    if is_admin:
        return True
    if not frozen_ids:
        return False
    async with db.async_session_factory() as session:
        row = (
            await session.execute(
                text(
                    "SELECT 1 FROM company_memberships "
                    "WHERE user_id = :uid AND company_id IN :ids LIMIT 1"
                ).bindparams(bindparam("ids", expanding=True)),
                {"uid": user_id, "ids": list(frozen_ids)},
            )
        ).first()
    return row is not None


async def archived_company_guard(request: Request, call_next):
    if request.method not in _MUTATING:
        return await call_next(request)
    path = request.url.path

    body = None
    if "application/json" in request.headers.get("content-type", ""):
        raw = await request.body()
        if raw:
            try:
                body = json.loads(raw)
            except ValueError:
                body = None  # malformed JSON: FastAPI's own 422

    if _is_allowed_company_action(request.method, path, body):
        return await call_next(request)

    # Whole-instance restore/import would rewrite a frozen company
    # along with everything else, so a VALID backup is refused while
    # any company is archived (unarchive/delete first). That check
    # lives in the updates router, after backup validation: checking
    # here first told admins a corrupt upload was an archive problem.
    # The router is admin-only, so non-admins still get 401/403 with
    # no freeze hint. Backup creation (export) is a read, allowed.
    if path in ("/updates/import", "/updates/restore-local"):
        return await call_next(request)

    found: dict[str, set[str]] = {}
    _path_ids(path, found)
    for key, value in request.query_params.items():
        _collect_ids({key: value}, found)
    if body is not None:
        _collect_ids(body, found)

    frozen_ids = await _archived_company_ids(found) if found else set()
    if frozen_ids and await _may_see_frozen(request, frozen_ids):
        return _frozen_response()
    if not frozen_ids and path == "/companies/invites/join" and isinstance(body, dict):
        token = body.get("token") or body.get("invite_token") or body.get("code") or ""
        # The invite holder already knows the company; any signed-in
        # caller gets the frozen answer, anonymous gets 401.
        if await _invite_company_archived(str(token)) and await _caller(request):
            return _frozen_response()
    return await call_next(request)


def _frozen_response() -> JSONResponse:
    return JSONResponse(
        status_code=409,
        content=error_response(409, ErrorCodes.CONFLICT, ARCHIVED_FROZEN_MESSAGE),
    )


async def company_is_archived(session, company_id: str) -> bool:
    row = (
        await session.execute(
            text("SELECT status FROM companies WHERE id = :id"),
            {"id": company_id},
        )
    ).first()
    return bool(row and row[0] == "archived")


async def freeze_inflight_work(session, company_id: str) -> None:
    """Park in-flight work as part of the archive transition itself.

    Running tasks go back to queued (they resume only after unarchive
    + an explicit run/resume) and running meetings back to draft, so
    nothing is left claiming to run inside a frozen company. The
    in-flight loops also re-check archived state before each provider
    call, so no further spend happens after this point.
    """
    await session.execute(
        text(
            "UPDATE tasks SET status = 'queued' "
            "WHERE company_id = :cid AND status = 'running'"
        ),
        {"cid": company_id},
    )
    await session.execute(
        text(
            "UPDATE meetings SET status = 'draft' "
            "WHERE company_id = :cid AND status = 'running'"
        ),
        {"cid": company_id},
    )
