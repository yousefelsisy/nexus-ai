import os
from datetime import UTC, datetime
from pathlib import Path

import structlog
from fastapi import Depends, FastAPI, Form, HTTPException, Request, status
from fastapi.responses import FileResponse, JSONResponse
from fastapi.security import OAuth2PasswordRequestForm
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictInt
from starlette.requests import ClientDisconnect

from app import db
from app.actions.router import router as actions_router
from app.admin_board.router import router as admin_board_router
from app.approvals.router import router as approvals_router
from app.auth import (
    Token,
    UserCreate,
    UserPublic,
    authenticate_user,
    create_access_token,
    create_refresh_token,
    decode_token,
    get_current_user,
    get_user_by_id,
    hash_token,
    normalize_email,
    refresh_token_lifetime,
)
from app.boards.router import router as boards_router
from app.budgets.router import router as budgets_router
from app.chat.router import router as chat_router
from app.collab.router import router as collab_router

# Import routers
from app.companies import router as companies_router
from app.config import settings
from app.db import Base, RefreshToken, User, engine
from app.employees import router as employees_router
from app.errors import (
    ErrorCodes,
    UnauthenticatedError,
    add_exception_handlers,
    error_response,
)
from app.features7.router import router as features7_router
from app.features7.router import scheduler_loop as _features7_scheduler_loop
from app.hiring.router import router as hiring_router
from app.lan.devices import issue_tokens, request_meta
from app.lan.router import router as lan_router
from app.logging import CorrelationIdMiddleware, configure_logging
from app.memory.router import router as memory_router
from app.netenv import rate_limit_host
from app.office.router import router as office_router
from app.org.router import router as org_router
from app.pairing.router import router as pairing_router
from app.projects.router import router as projects_router
from app.providers import router as providers_router
from app.skills.router import router as skills_router
from app.tasks import router as tasks_router
from app.tools.router import router as tools_router
from app.updates.router import router as updates_router
from app.ux.router import router as ux_router
from app.version import APP_VERSION

logger = structlog.get_logger()

# --- Simple in-memory auth rate limiting (per email+IP) ---
import time as _time

_auth_attempts: dict[str, list[float]] = {}

import asyncio as _asyncio

_register_lock = _asyncio.Lock()


def _auth_rate_check(key: str, limit: int) -> None:
    """Reject when `limit` FAILED attempts already sit in the window.

    Only failures are recorded (see _auth_rate_record callers) and a
    success clears the key, so a legitimate owner who fumbles on a
    fresh install is not locked out by their own successful or
    validation-error attempts.
    """
    now = _time.time()
    window = settings.LOCKOUT_DURATION_MINUTES * 60
    # Prune globally so attacker-chosen keys cannot grow the dict unbounded.
    if len(_auth_attempts) > 10000:
        for stale in [k for k, v in _auth_attempts.items() if not v or now - v[-1] >= window]:
            del _auth_attempts[stale]
        # Attacker-chosen keys with fresh hits must not grow this
        # unbounded within the window: evict oldest-seen keys.
        while len(_auth_attempts) > 10000:
            _auth_attempts.pop(next(iter(_auth_attempts)))
    hits = [t for t in _auth_attempts.get(key, []) if now - t < window]
    _auth_attempts[key] = hits
    if len(hits) >= limit:
        retry_after = max(1, int(window - (now - hits[0])) + 1)
        minutes = max(1, -(-retry_after // 60))
        raise HTTPException(
            status_code=429,
            detail=(
                "Too many failed attempts. "
                f"Try again in about {minutes} minute{'s' if minutes != 1 else ''}."
            ),
            headers={"Retry-After": str(retry_after)},
        )


def _auth_rate_record(key: str) -> None:
    """Record one FAILED attempt. Never call this for a success or a
    request rejected by input validation (422) before the handler."""
    _auth_attempts.setdefault(key, []).append(_time.time())


def _auth_rate_clear(key: str) -> None:
    _auth_attempts.pop(key, None)


class HealthResponse(BaseModel):
    status: str = "healthy"
    version: str = APP_VERSION


class RefreshRequest(BaseModel):
    # extra="forbid": a mistyped field name must 422, not be
    # silently ignored while a default takes its place
    # (cycle hunt 2026-12-30 23:33, backend).
    model_config = ConfigDict(protected_namespaces=(), extra="forbid")

    refresh_token: str = Field(min_length=1, max_length=8192)


class LogoutRequest(BaseModel):
    # extra="forbid": a mistyped field name must 422, not be
    # silently ignored while a default takes its place
    # (cycle hunt 2026-12-30 23:33, backend).
    model_config = ConfigDict(protected_namespaces=(), extra="forbid")

    # Optional: logout also identifies the session by the access
    # token's sid claim, and a client with neither token left must
    # still get the always-ok answer ({} / null), not a 422.
    refresh_token: str | None = Field(default=None, max_length=8192)


class TokensResponse(BaseModel):
    # Account state rides along with the tokens so the UI can
    # unlock company pages (default_company_id) and decide on
    # Getting Started (onboarding) immediately on login/register,
    # without a follow-up round trip or device-local state.
    user: UserPublic | None = None
    default_company_id: str | None = None
    onboarding_should_show: bool = False
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    remember_me: bool = True
    refresh_expires_at: datetime | None = None


app = FastAPI(
    title="NEXUS AI API",
    version=APP_VERSION,
    description="Local-first platform for virtual companies",
)

app.add_middleware(CorrelationIdMiddleware)

from app.archived_guard import archived_company_guard as _archived_guard

app.middleware("http")(_archived_guard)


@app.middleware("http")
async def _security_headers(request, call_next):
    # DNS-rebinding guard: only loopback / private-LAN Host values (or
    # localhost) may talk to this local-first API. A public hostname that
    # rebinds to 127.0.0.1 is rejected before routing.
    import ipaddress as _ipa

    host = (request.url.hostname or "").lower()
    if host not in ("localhost",):
        try:
            if _ipa.ip_address(host).is_global:
                return JSONResponse(status_code=400, content={"detail": "Invalid host"})
        except ValueError:
            return JSONResponse(status_code=400, content={"detail": "Invalid host"})
    response = await call_next(request)
    # API responses carry tokens, company data and backup downloads;
    # without an explicit directive a browser/proxy on the LAN may
    # heuristically cache them (login + export had no Cache-Control
    # at all, 2026-12-30 19:54 sweep). Default to no-store; routes
    # that set their own policy (hashed static assets, visual-memory
    # images) keep it via setdefault.
    response.headers.setdefault("Cache-Control", "no-store")
    if request.url.scheme == "https":
        response.headers.setdefault(
            "Strict-Transport-Security", "max-age=31536000; includeSubDomains"
        )
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "no-referrer")
    response.headers.setdefault(
        "Content-Security-Policy",
        "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
        "img-src 'self' data: blob:; connect-src 'self' ws: wss:; font-src 'self' data:; "
        "worker-src 'self'; frame-ancestors 'none'",
    )
    return response


def _has_lone_surrogate(value) -> bool:
    """True if any string (or dict key) in parsed JSON holds a lone
    surrogate (U+D800-U+DFFF, from a ``\\ud800``-style escape).

    Pydantic rejects those in plain ``str`` fields, but they slip
    through ``dict``/``Any`` fields (schedule task_template,
    simulation options, employee action_permissions/memory_scopes)
    and fields with a ``mode="before"`` validator (chat content).
    Stored as JSON text they then break every later read of the row
    (response serialization cannot UTF-8-encode a surrogate), and
    written to a TEXT column they 500 on insert. Reject at the door.
    """
    # Iterative walk: a recursive scan 500s (RecursionError) on
    # deeply nested JSON, and json.loads itself raises RecursionError
    # past ~1000 levels. Depth is capped by the caller.
    stack = [value]
    while stack:
        item = stack.pop()
        if isinstance(item, str):
            if any(0xD800 <= ord(ch) <= 0xDFFF for ch in item):
                return True
        elif isinstance(item, dict):
            stack.extend(item.keys())
            stack.extend(item.values())
        elif isinstance(item, list):
            stack.extend(item)
    return False


_MAX_JSON_DEPTH = 100


def _json_depth_exceeded(value) -> bool:
    """True if parsed JSON nests deeper than _MAX_JSON_DEPTH levels
    (iterative, so the check itself cannot RecursionError). No legit
    payload nests anywhere near this deep; unbounded nesting 500s in
    downstream validation/serialization."""
    stack = [(value, 0)]
    while stack:
        item, depth = stack.pop()
        if depth > _MAX_JSON_DEPTH:
            return True
        if isinstance(item, dict):
            stack.extend((v, depth + 1) for v in item.values())
        elif isinstance(item, list):
            stack.extend((v, depth + 1) for v in item)
    return False


@app.middleware("http")
async def _reject_lone_surrogates(request, call_next):
    # FastAPI parses JSON for any "+json" suffix / any casing, so the
    # guard must recognize the same content types or it is bypassable
    # (e.g. application/vnd.api+json, Application/JSON).
    _ct = request.headers.get("content-type", "").split(";")[0].strip().lower()
    if request.method in ("POST", "PUT", "PATCH") and (
        _ct == "application/json" or _ct.endswith("+json")
    ):
        try:
            body = await request.body()
        except ClientDisconnect:
            # Client hung up mid-body (phone dropped off Wi-Fi, aborted
            # upload): nothing to validate, nobody to answer. A clean
            # 400, not an unhandled-exception traceback in the log.
            return JSONResponse(
                status_code=400,
                content=error_response(
                    400,
                    ErrorCodes.VALIDATION_FAILED,
                    "Request body was not fully received",
                ),
            )
        if body:
            import json as _json

            try:
                parsed = _json.loads(body)
            except ValueError:
                parsed = None  # malformed JSON: FastAPI's own 422
            except RecursionError:
                return JSONResponse(
                    status_code=422,
                    content=error_response(
                        422,
                        ErrorCodes.VALIDATION_FAILED,
                        "Request JSON is nested too deeply",
                    ),
                )
            if parsed is not None and _json_depth_exceeded(parsed):
                return JSONResponse(
                    status_code=422,
                    content=error_response(
                        422,
                        ErrorCodes.VALIDATION_FAILED,
                        "Request JSON is nested too deeply",
                    ),
                )
            if parsed is not None and _has_lone_surrogate(parsed):
                return JSONResponse(
                    status_code=422,
                    content=error_response(
                        422,
                        ErrorCodes.VALIDATION_FAILED,
                        "Request contains invalid Unicode (lone surrogate) characters",
                    ),
                )
    return await call_next(request)


@app.middleware("http")
async def _body_size_guard(request, call_next):
    # Reject oversized JSON bodies up front (Content-Length). Backup
    # import has its own 500MB streaming cap; everything else fits in
    # 12MB (largest legit payload is a 5MB image as base64).
    if request.url.path != "/updates/import":
        length = request.headers.get("content-length")
        if length and length.isdigit() and int(length) > 12 * 1024 * 1024:
            return JSONResponse(status_code=413, content={"detail": "Request body too large"})
    return await call_next(request)


# CORS: in the same-origin build the backend serves the frontend itself,
# so no CORS allowance is needed for the phone. Only the vite dev origin
# (localhost / private-LAN) is allowed; never public internet and never a
# blanket "null" origin (that would let any sandboxed/file page call the
# API). A future APK-bundled UI must add an explicit, narrow allowance
# after its own security review (docs/MOBILE_PAIRING.md).
from fastapi.middleware.cors import CORSMiddleware

app.add_middleware(
    CORSMiddleware,
    allow_origin_regex=(
        r"https?://(localhost|127\.0\.0\.1|\[::1\]"
        r"|192\.168\.\d{1,3}\.\d{1,3}|10\.\d{1,3}\.\d{1,3}\.\d{1,3}"
        r"|172\.(1[6-9]|2\d|3[01])\.\d{1,3}\.\d{1,3})(:\d+)?"
    ),
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Gzip for API JSON + the served frontend (JS/CSS/fonts/GLB shrink ~4x,
# which matters on the phone-over-LAN path). SSE streams are excluded:
# compressing them only adds latency to each event.
from starlette.middleware.gzip import GZipMiddleware


class _GZipExceptEvents:
    def __init__(self, app):
        self._gzip = GZipMiddleware(app, minimum_size=1024)
        self._app = app

    async def __call__(self, scope, receive, send):
        if scope.get("type") == "http" and scope.get("path", "").endswith("/events"):
            await self._app(scope, receive, send)
        else:
            await self._gzip(scope, receive, send)


app.add_middleware(_GZipExceptEvents)


class _HeadAsGet:
    """HEAD behaves like GET without a body (RFC 9110).

    FastAPI/Starlette routes registered with @app.get answer HEAD with
    405 here, which breaks uptime monitors, LAN health probes and
    `curl -I` against /health and every other GET endpoint (real-use
    sweep 2026-12-30 12:54). Rewrite HEAD to GET and drop the body,
    keeping status and headers (incl. Content-Length) intact.
    """

    def __init__(self, app):
        self._app = app

    async def __call__(self, scope, receive, send):
        if scope.get("type") != "http" or scope.get("method") != "HEAD":
            await self._app(scope, receive, send)
            return
        scope = dict(scope, method="GET")

        sent_body = False

        async def send_no_body(message):
            nonlocal sent_body
            if message["type"] == "http.response.body":
                if sent_body:
                    return  # streaming GET: swallow chunks after closing
                sent_body = True
                message = dict(message, body=b"", more_body=False)
            await send(message)

        await self._app(scope, receive, send_no_body)


app.add_middleware(_HeadAsGet)

# Include routers (features7 first: /companies/from-template/retail-cod)
app.include_router(features7_router)
app.include_router(companies_router)
app.include_router(providers_router)
app.include_router(employees_router)
app.include_router(tasks_router)
app.include_router(approvals_router)
app.include_router(budgets_router)
app.include_router(tools_router)
app.include_router(memory_router)
app.include_router(office_router)
app.include_router(collab_router)
app.include_router(pairing_router)
app.include_router(org_router)
app.include_router(boards_router)
app.include_router(hiring_router)
app.include_router(actions_router)
app.include_router(chat_router)
app.include_router(skills_router)
app.include_router(admin_board_router)
app.include_router(projects_router)
app.include_router(updates_router)
app.include_router(lan_router)
app.include_router(ux_router)


@app.on_event("startup")
async def startup_event():
    configure_logging(debug=settings.DEBUG)
    # Apply a staged import/restore before any table is touched.
    try:
        from app.updates.service import apply_pending_restore
        if apply_pending_restore():
            await engine.dispose()
            logger.info("pending_restore_applied")
    except Exception:
        logger.exception("pending_restore_failed")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
        # Upgrade old databases: add columns create_all cannot add.
        added = await conn.run_sync(db.sync_missing_columns)
        if added:
            logger.info("schema_columns_added", columns=added)
        if not await conn.run_sync(db.sync_tool_grant_unique_index):
            logger.warning("tool_grant_unique_index_blocked_by_duplicates")
        if not await conn.run_sync(db.sync_skill_unique_index):
            logger.warning("skill_unique_index_blocked_by_duplicates")
        from app.memory.fts import ensure_memory_fts

        await conn.run_sync(ensure_memory_fts)
    if settings.HOST not in ("127.0.0.1", "localhost", "::1"):
        logger.warning(
            "lan_bind_active",
            host=settings.HOST,
            lan_mode=settings.LAN_MODE,
            message="WARNING: backend bound beyond localhost. LAN only - never port-forward to the public internet.",
        )
    logger.info("startup_complete", message="Database initialized")
    # Refresh data/nexus-data.json (best effort, background): the
    # file in the project files the owner can return to. Never
    # blocks startup; skipped outside a source checkout unless
    # NEXUS_DATA_FILE is set.
    try:
        import asyncio as _data_aio

        from app.project_data import refresh_instance_data_file as _refresh_data

        app.state.data_snapshot_task = _data_aio.create_task(_refresh_data())
    except Exception:
        logger.exception("data_snapshot_schedule_failed")
    # Resume the in-app LAN server if the owner left it enabled
    # (~/.nexus-ai/lan.json). Never crashes startup on a busy port.
    try:
        from app.lan.manager import manager as _lan_manager

        _lan_manager.autostart(app)
    except Exception:
        logger.exception("lan_autostart_failed")
    # Workday scheduler: creates draft tasks for due daily schedules only.
    if os.environ.get("NEXUS_SCHEDULER", "1") == "1":
        import asyncio as _sched_aio

        app.state.scheduler_task = _sched_aio.create_task(_features7_scheduler_loop())
    # Background resilience: interrupted running tasks -> queued, then resume queued.
    if os.environ.get("NEXUS_RESUME_TASKS", "1") == "1":
        import asyncio as _aio

        async def _resume():
            try:
                from sqlalchemy import select as _sel

                from app.models.company import Company as _Company
                from app.models.task import Task as _Task
                from app.models.task import TaskStatus as _TS

                jobs = []
                async with db.async_session_factory() as _s:
                    rows = (
                        (await _s.execute(_sel(_Task).where(_Task.status.in_([_TS.RUNNING.value, _TS.QUEUED.value]))))
                        .scalars()
                        .all()
                    )
                    for _t in rows:
                        if _t.status == _TS.RUNNING.value:
                            _t.status = _TS.QUEUED.value
                        _c = await _s.get(_Company, _t.company_id)
                        # Archived companies are frozen: queued work
                        # stays queued, never resumes or spends.
                        if _c is not None and _c.status == "archived":
                            continue
                        _u = await get_user_by_id(_c.owner_user_id) if _c else None
                        if _u:
                            jobs.append((_t.id, _t.company_id, _u))
                    await _s.commit()
                from app.tasks.router import run_task as _run

                for _tid, _cid, _u in jobs:
                    try:
                        await _run(_tid, _cid, _u)
                    except Exception:
                        logger.warning("resume_task_failed", task_id=_tid)
            except Exception:
                logger.warning("resume_tasks_failed")

        app.state.resume_task = _aio.create_task(_resume())


@app.get("/health", response_model=HealthResponse)
async def health_check():
    return HealthResponse()


async def _tokens_response(user, access_token, refresh_token, session_row) -> TokensResponse:
    from app.account_state import build_user_public

    public = await build_user_public(user)
    return TokensResponse(
        access_token=access_token,
        refresh_token=refresh_token,
        remember_me=bool(session_row.remember_me),
        refresh_expires_at=session_row.expires_at,
        user=public,
        default_company_id=public.default_company_id,
        onboarding_should_show=bool(public.onboarding and public.onboarding.should_show),
    )


@app.post("/auth/register", response_model=TokensResponse)
async def register(user_in: UserCreate, request: Request):
    """Registration is always open, on computer, tablet and phone.

    The first account becomes instance admin. Every later account is
    a plain non-admin user: it can found its own company, but host
    tools stay admin-only (LAN control, updates/backup, MCP stdio,
    code.execute and mcp.* grants, private provider URLs, global
    skills). Only failed attempts count against the rate limit.
    """
    email = normalize_email(user_in.email)
    _host = rate_limit_host(request)
    _rate_key = f"register:{_host}:{email}"
    _auth_rate_check(_rate_key, settings.MAX_REGISTER_ATTEMPTS)

    # Hash before taking the lock and off the event loop: bcrypt
    # rounds=12 is ~0.3s of CPU. The old path hashed inline while
    # holding a global lock, so one tablet registration froze every
    # request on every device and queued the next registration
    # behind it. Duplicate-email requests pay the hash too; the
    # failed-attempt cap bounds that probing.
    from app.auth import get_password_hash_async

    hashed_password = await get_password_hash_async(user_in.password)

    # The lock now covers only the count + insert, so two concurrent
    # first registrations cannot both become admin. One session, one
    # count query (the old path opened four sessions and counted
    # twice, plus a separate email lookup).
    from sqlalchemy import func as _func
    from sqlalchemy import select as _sel
    from sqlalchemy.exc import IntegrityError

    async with _register_lock, db.async_session_factory() as session:
        existing = (
            await session.execute(_sel(User.id).where(User.email == email))
        ).scalar_one_or_none()
        if existing is not None:
            _auth_rate_record(_rate_key)
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Email already registered. Log in instead.",
            )
        user_count = (
            await session.execute(_sel(_func.count()).select_from(User))
        ).scalar() or 0
        user = User(
            email=email,
            hashed_password=hashed_password,
            is_admin=(user_count == 0),  # only the first account is admin
            # Per-account Getting Started, first-ever only: the
            # first account on the install may be a reinstall and
            # gets the returning/restore choice; every later new
            # account is guided setup, never treated as returning.
            onboarding_status="pending",
            onboarding_path="returning_choice" if user_count == 0 else "new",
        )
        session.add(user)
        try:
            await session.commit()
        except IntegrityError:
            await session.rollback()
            _auth_rate_record(_rate_key)
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Email already registered. Log in instead.",
            ) from None
        await session.refresh(user)

    # Device session: records ip/user-agent, links access token via sid.
    access_token, refresh_token, _session = await issue_tokens(
        user, request, remember_me=user_in.remember_me, device_name=user_in.device_name
    )

    # Success is never counted and wipes earlier fumbles for this
    # email, including any login failures recorded before registering.
    _auth_rate_clear(_rate_key)
    _auth_rate_clear(f"login:{_host}:{email}")
    logger.info("user_registered", user_id=str(user.id), is_admin=bool(user.is_admin))

    return await _tokens_response(user, access_token, refresh_token, _session)


@app.post("/auth/login", response_model=TokensResponse)
async def login(
    request: Request,
    form_data: OAuth2PasswordRequestForm = Depends(),
    # Extra form field next to the OAuth2 username/password pair.
    # Default keeps the historical long session for API clients that
    # omit it; the web UI always sends the checkbox value.
    remember_me: bool = Form(True),
    device_name: str | None = Form(None, max_length=80),
):
    _rate_key = f"login:{rate_limit_host(request)}:{normalize_email(form_data.username)}"
    _auth_rate_check(_rate_key, settings.MAX_LOGIN_ATTEMPTS)
    user = await authenticate_user(form_data.username, form_data.password)
    if not user:
        _auth_rate_record(_rate_key)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect email or password",
            headers={"WWW-Authenticate": "Bearer"},
        )

    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Account is deactivated",
        )

    # Device session: records ip/user-agent, links access token via sid.
    access_token, refresh_token, _session = await issue_tokens(
        user, request, remember_me=remember_me, device_name=device_name
    )

    # A correct password proves the earlier failures were fumbles,
    # not an ongoing guess: reset the counter instead of letting one
    # later typo trip a lockout earned before this success.
    _auth_rate_clear(_rate_key)
    logger.info("user_login", user_id=str(user.id))

    return await _tokens_response(user, access_token, refresh_token, _session)


@app.post("/auth/refresh", response_model=Token)
async def refresh_token(body: RefreshRequest, request: Request):
    try:
        payload = decode_token(body.refresh_token)
        if payload.get("type") != "refresh":
            raise UnauthenticatedError("Invalid token type")
    except UnauthenticatedError:
        raise
    except Exception:
        raise UnauthenticatedError("Invalid refresh token") from None

    user_id = payload.get("sub")
    if not isinstance(user_id, str) or not user_id:
        raise UnauthenticatedError("Invalid refresh token")
    user = await get_user_by_id(user_id)
    if not user or not user.is_active:
        raise UnauthenticatedError("User not found or inactive")

    token_hash = hash_token(body.refresh_token)

    # Single session for all DB operations to ensure proper transaction
    async with db.async_session_factory() as session:
        from sqlalchemy import select

        # Check if token is valid and not revoked
        stmt = select(RefreshToken).where(RefreshToken.token_hash == token_hash)
        result = await session.execute(stmt)
        stored_token = result.scalar_one_or_none()

        if not stored_token:
            raise UnauthenticatedError("Refresh token revoked")
        if stored_token.is_revoked and stored_token.disconnected_at is not None:
            # Explicitly disconnected device (owner action in LAN/devices
            # settings, or an earlier theft response): its next automatic
            # refresh is expected, not theft. Plain 401 — never revoke
            # the owner's other devices for it.
            raise UnauthenticatedError("Refresh token revoked")
        if stored_token.is_revoked:
            # Grace window: a second tab/device refreshing with the
            # same token moments after rotation loses the race below
            # and lands here. That is not theft — plain 401, and the
            # winner's fresh session must survive. Rotation stamps
            # last_seen_at on the old row to mark when it happened.
            _now = datetime.now(UTC).replace(tzinfo=None)
            if (
                stored_token.last_seen_at is not None
                and (_now - stored_token.last_seen_at).total_seconds() <= 10
            ):
                raise UnauthenticatedError("Refresh token revoked")
            # Reuse of a rotated/revoked refresh token = possible theft:
            # revoke every refresh token for the user (force re-login).
            from sqlalchemy import update as _update

            await session.execute(
                _update(RefreshToken)
                .where(RefreshToken.user_id == str(user.id))
                .values(
                    is_revoked=True,
                    # Theft response: also kill live access tokens (sid).
                    disconnected_at=datetime.now(UTC).replace(tzinfo=None),
                )
            )
            await session.commit()
            raise UnauthenticatedError("Refresh token revoked")

        # SQLite returns naive datetime, compare with naive UTC
        now_utc = datetime.now(UTC).replace(tzinfo=None)
        if stored_token.expires_at < now_utc:
            raise UnauthenticatedError("Refresh token expired")

        # Create new tokens, linked to the rotated device session.
        # The "Remember me" choice is read from the stored session,
        # never from the client, and the lifetime is an absolute cap
        # from when the session started: rotation cannot extend a
        # short session-only login into a long one, nor keep a long
        # session alive forever by refreshing.
        remember_me = stored_token.remember_me is not False  # legacy NULL = long
        lifetime = refresh_token_lifetime(remember_me)
        session_started = stored_token.created_at or now_utc
        if stored_token.remember_me is None:
            # Legacy sessions slid forward on every refresh, so their
            # created_at may predate the cap; start their absolute
            # window at this first post-upgrade refresh instead of
            # expiring them on the spot.
            session_started = now_utc
        new_expires_at = min(now_utc + lifetime, session_started + lifetime)
        if new_expires_at <= now_utc:
            raise UnauthenticatedError("Refresh token expired")

        import uuid as _uuid

        _ip, _ua = request_meta(request)
        new_session_id = str(_uuid.uuid4())
        access_token = create_access_token({"sub": str(user.id), "sid": new_session_id})
        new_refresh_token = create_refresh_token(
            {"sub": str(user.id), "sid": new_session_id, "remember_me": remember_me},
            expires_delta=new_expires_at - now_utc,
        )
        new_token_hash = hash_token(new_refresh_token)

        # Create new refresh token record. Same device: keep the
        # original created_at so the devices list shows device age
        # (and the absolute session cap stays anchored), refresh
        # ip/user-agent/last_seen from this request.
        new_rt = RefreshToken(
            id=new_session_id,
            user_id=str(user.id),
            token_hash=new_token_hash,
            expires_at=new_expires_at,
            created_at=session_started,
            ip_address=_ip or stored_token.ip_address,
            user_agent=_ua or stored_token.user_agent,
            last_seen_at=now_utc,
            remember_me=remember_me,
            device_name=getattr(stored_token, "device_name", None),
            family_id=getattr(stored_token, "family_id", None) or stored_token.id,
        )
        # Claim the old token atomically: concurrent refreshes with
        # the same token (two tabs, or a stolen copy racing the real
        # client) used to ALL succeed — each read is_revoked=False,
        # each minted a fresh session, and reuse detection never
        # fired. Exactly one claim wins; losers get a plain 401
        # (grace path above) without killing the winner's session.
        # Rotation only: no disconnected_at stamp, so the previous
        # access token keeps working until it expires. last_seen_at
        # stamps the rotation moment for the grace window.
        from sqlalchemy import update as _claim_update

        claim = await session.execute(
            _claim_update(RefreshToken)
            .where(
                RefreshToken.id == stored_token.id,
                RefreshToken.is_revoked == False,
            )
            .values(is_revoked=True, last_seen_at=now_utc)
        )
        if claim.rowcount != 1:
            await session.rollback()
            raise UnauthenticatedError("Refresh token revoked")

        session.add(new_rt)
        await session.commit()

    logger.info("token_refreshed", user_id=str(user.id))

    return Token(
        access_token=access_token,
        refresh_token=new_refresh_token,
        remember_me=remember_me,
        refresh_expires_at=new_expires_at,
    )


@app.post("/auth/logout")
async def logout(request: Request, body: LogoutRequest | None = None):
    """Revoke the current refresh session server-side.

    Logout used to be client-only (discard tokens), so a copied
    refresh token stayed usable for its full lifetime (up to the
    remember-me cap) after the owner signed out. The session is
    identified by the presented refresh token and/or the access
    token's sid claim, so the UI can log out with either. Revoking
    stamps disconnected_at, which also kills the session's live
    access token (sid check) and makes a later refresh a plain
    401 — not the theft response that would revoke the owner's
    other devices. Always answers ok: no oracle for whether a
    token existed.
    """
    from sqlalchemy import or_, select, update

    conditions = []
    if body is not None and body.refresh_token:
        conditions.append(RefreshToken.token_hash == hash_token(body.refresh_token))
    auth = request.headers.get("authorization", "")
    if auth.lower().startswith("bearer "):
        try:
            payload = decode_token(auth[7:].strip())
        except Exception:
            payload = {}
        if payload.get("type") == "access" and isinstance(payload.get("sid"), str):
            conditions.append(RefreshToken.id == payload["sid"])
    if not conditions:
        return {"ok": True}
    async with db.async_session_factory() as session:
        # The two identifiers may name different sessions (stale tab);
        # revoke every match instead of assuming exactly one row.
        rows = (
            await session.execute(select(RefreshToken).where(or_(*conditions)))
        ).scalars().all()
        # A rotated-out refresh token names a revoked row, but its
        # session lives on in the successor row (same family).
        # Logout must kill the whole family, not skip the revoked
        # row and leave the successor's access+refresh working
        # (mega sweep 2026-12-31, backend cycle D).
        family_ids = {
            (getattr(r, "family_id", None) or r.id) for r in rows
        }
        if family_ids:
            fam_rows = (
                await session.execute(
                    select(RefreshToken).where(
                        or_(
                            RefreshToken.family_id.in_(family_ids),
                            RefreshToken.id.in_(family_ids),
                        )
                    )
                )
            ).scalars().all()
            seen = {r.id for r in rows}
            rows = rows + [r for r in fam_rows if r.id not in seen]
        for stored in rows:
            if stored.is_revoked and stored.disconnected_at is not None:
                continue
            await session.execute(
                update(RefreshToken)
                .where(RefreshToken.id == stored.id)
                .values(
                    is_revoked=True,
                    disconnected_at=datetime.now(UTC).replace(tzinfo=None),
                )
            )
            logger.info("user_logout", user_id=str(stored.user_id))
        if rows:
            await session.commit()
    return {"ok": True}


@app.get("/auth/me", response_model=UserPublic)
async def get_current_user_endpoint(current_user: User = Depends(get_current_user)):
    """Current account + default_company_id (unlock company pages
    immediately on login) + per-account onboarding state."""
    from app.account_state import build_user_public

    logger.info("auth_me", user_id=str(current_user.id))
    return await build_user_public(current_user)


class OnboardingUpdate(BaseModel):
    # extra="forbid": a mistyped field name must 422, not be
    # silently ignored while a default takes its place
    # (cycle hunt 2026-12-30 23:33, backend).
    model_config = ConfigDict(protected_namespaces=(), extra="forbid")

    status: str | None = Field(default=None, max_length=20)
    # StrictInt: JSON true/"2" must not coerce to a step (the
    # reject_bool BeforeValidator alone still accepted "2").
    step: StrictInt | None = Field(default=None, ge=0, le=64)
    # StrictBool: "yes"/1 silently coerced (and then read back as
    # used_before=false/null), the same silent-success lie
    # extra="forbid" exists to prevent (sweep 2026-12-31 03:54
    # backend). The wizard only ever sends a real boolean.
    used_before: StrictBool | None = None


@app.patch("/auth/me/onboarding")
async def update_my_onboarding(
    body: OnboardingUpdate, current_user: User = Depends(get_current_user)
):
    """Persist Getting Started progress for this account only.

    Terminal states (skipped/completed, incl. legacy accounts) are
    sticky: auto-open never resurrects. used_before=true is only
    honoured for the first-ever account; later accounts stay on
    the guided new path. Returns the onboarding state object.
    """
    from app.account_state import update_onboarding

    return await update_onboarding(
        current_user, status=body.status, step=body.step, used_before=body.used_before
    )


add_exception_handlers(app)


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception):
    if isinstance(exc, ClientDisconnect):
        # Client went away while we were reading the body (form login,
        # backup import, ...): expected on LAN/phone use, not a server
        # error. Answer 400 quietly instead of logging a 500 traceback.
        return JSONResponse(
            status_code=400,
            content=error_response(
                status_code=400,
                code=ErrorCodes.VALIDATION_FAILED,
                message="Request body was not fully received",
            ),
        )
    logger.error("unhandled_exception", error=str(exc), path=request.url.path)
    return JSONResponse(
        status_code=500,
        content=error_response(
            status_code=500,
            code=ErrorCodes.INTERNAL_ERROR,
            message="Internal server error",
        ),
    )


# Serve built frontend from NEXUS_FRONTEND_DIST if set
# This must come after all API routes so the SPA fallback doesn't intercept them
_frontend_dist = os.environ.get("NEXUS_FRONTEND_DIST")
if _frontend_dist:
    _dist_path = Path(_frontend_dist).expanduser().resolve()
    if _dist_path.exists() and _dist_path.is_dir():
        _assets_path = _dist_path / "assets"
        _has_assets = _assets_path.exists() and _assets_path.is_dir()
        if _has_assets:
            # Vite asset filenames are content-hashed: cache them forever.
            # (fonts/models keep etag revalidation - their names are stable
            # across releases, so a new model/font must not be masked.)
            class _ImmutableStaticFiles(StaticFiles):
                def file_response(self, *args, **kwargs):
                    response = super().file_response(*args, **kwargs)
                    response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
                    return response

            app.mount("/assets", _ImmutableStaticFiles(directory=str(_assets_path)), name="assets")
        _fonts_path = _dist_path / "fonts"
        if _fonts_path.exists() and _fonts_path.is_dir():
            app.mount("/fonts", StaticFiles(directory=str(_fonts_path)), name="fonts")
        # 3D office character model (frontend/public/models -> dist/models)
        _models_path = _dist_path / "models"
        if _models_path.exists() and _models_path.is_dir():
            app.mount("/models", StaticFiles(directory=str(_models_path)), name="models")

        @app.get("/")
        async def serve_index():
            index_path = _dist_path / "index.html"
            if index_path.exists():
                return FileResponse(str(index_path))
            raise HTTPException(status_code=404, detail="Frontend not built")

        # SPA fallback for non-API paths - must come after all API routes
        @app.get("/{full_path:path}")
        async def spa_fallback(full_path: str):
            # Don't interfere with API routes - let them 404 normally
            # full_path doesn't include leading slash in FastAPI path params
            if full_path.startswith(
                (
                    "api/",
                    "auth/",
                    "health",
                    "ws",
                    "static/",
                    "companies",
                    "providers",
                    "employees",
                    "tasks",
                    "approvals",
                    "budgets",
                    "tools",
                    "memory",
                    "office",
                    "collab",
                    "org",
                    "boards",
                    "hiring",
                    "pairing",
                    "projects",
                    "lan/",
                    "actions",
                    "chat",
                    "skills",
                    "admin-board",
                    "updates",
                )
            ):
                raise HTTPException(status_code=404, detail="Not found")
            # /assets should 404 if not mounted (no assets dir in dist)
            if full_path.startswith(("assets/", "models/")):
                raise HTTPException(status_code=404, detail="Not found")
            # Real files at the dist root (sw.js, manifest.webmanifest,
            # icons/...) must be served as themselves: returning
            # index.html for /sw.js broke service-worker registration
            # ("unsupported MIME type text/html") and the PWA manifest.
            candidate = (_dist_path / full_path).resolve()
            if candidate.is_file() and _dist_path in candidate.parents:
                return FileResponse(str(candidate))
            index_path = _dist_path / "index.html"
            if index_path.exists():
                return FileResponse(str(index_path))
            raise HTTPException(status_code=404, detail="Frontend not built")
