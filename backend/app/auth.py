import asyncio
import hashlib
import time
import unicodedata
from datetime import UTC, datetime, timedelta

import bcrypt
import jwt
from fastapi import Depends, Query
from fastapi.security import OAuth2PasswordBearer
from jwt.exceptions import InvalidTokenError as JWTError
from pydantic import BaseModel, ConfigDict, EmailStr, StrictBool, field_validator

from app import db
from app.config import settings
from app.db import RefreshToken, User
from app.errors import UnauthenticatedError

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/auth/login")


class Token(BaseModel):
    access_token: str
    refresh_token: str | None = None
    token_type: str = "bearer"
    # Session choice/duration actually granted, so clients can store
    # the refresh token in the right place (persistent vs session-only)
    # without guessing. Optional for older token-issuing paths.
    remember_me: bool | None = None
    refresh_expires_at: datetime | None = None


class TokenData(BaseModel):
    user_id: str | None = None
    correlation_id: str | None = None


class UserInDB(User):
    pass


class OnboardingPublic(BaseModel):
    """Per-account Getting Started state (see app/account_state.py).

    ``should_show`` is the only auto-open signal the UI needs: true
    exactly once per account (pending / in-progress), never for an
    existing account that finished, skipped, or predates the
    feature. ``path`` is "returning_choice" only for the first-ever
    account on the install (continue/restore may be offered);
    every later new account is "new" (guided setup only, never
    treated as returning). ``done`` once skipped/completed/legacy.
    """

    status: str  # pending | in_progress | skipped | completed
    should_show: bool
    path: str  # new | returning_choice | done
    step: int | None = None
    used_before: bool | None = None
    completed_at: datetime | None = None


class DefaultCompanyPublic(BaseModel):
    id: str
    name: str
    my_role: str  # owner | admin | member | viewer


class UserPublic(BaseModel):
    id: str
    email: str
    is_active: bool
    is_admin: bool
    created_at: datetime
    updated_at: datetime
    # Company-selection contract: an account that already has a
    # company can unlock every company page immediately on login
    # from this payload alone, without waiting for GET /companies
    # or depending on a device-local stored selection. The default
    # is the oldest non-archived owned company, else the oldest
    # non-archived membership company; null when the account has
    # no (non-archived) company yet.
    default_company_id: str | None = None
    default_company: DefaultCompanyPublic | None = None
    company_count: int = 0
    has_company: bool = False
    onboarding: OnboardingPublic | None = None

    class Config:
        from_attributes = True


class UserCreate(BaseModel):
    # extra="forbid": a mistyped field name must 422, not be
    # silently ignored while a default takes its place
    # (cycle hunt 2026-12-30 23:33, backend).
    model_config = ConfigDict(protected_namespaces=(), extra="forbid")

    email: EmailStr
    password: str
    # Defaults to the historical long session for API clients that do
    # not send the field; the web UI always sends the checkbox value.
    # StrictBool: this is a JSON body, so "yes"/1/0 must 422 like
    # every other toggle instead of silently choosing a session
    # lifetime (real-use sweep 2026-12-31 05:54 backend). The login
    # form stays form-encoded, where strings are the wire format.
    remember_me: StrictBool = True
    # Optional label sent by an app client (shown in the devices list
    # instead of OS/browser). Plain label only, never trusted.
    device_name: str | None = None

    @field_validator("email")
    @classmethod
    def _email_local_part_limit(cls, v: str) -> str:
        # EmailStr accepts a >64-char local part, which mail systems
        # reject (RFC 5321 limit is 64) (cycle hunt 2026-12-30 22:56).
        if len(str(v).rsplit("@", 1)[0]) > 64:
            raise ValueError("Email local part must be at most 64 characters")
        return v

    @field_validator("device_name")
    @classmethod
    def _clean_device_name(cls, v: str | None) -> str | None:
        if v is None:
            return None
        v = "".join(ch for ch in v.strip() if ch.isprintable())[:80].strip()
        return v or None

    @field_validator("password")
    @classmethod
    def _password_policy(cls, v: str) -> str:
        # NFC-normalize so the same visible password typed on a device
        # that sends decomposed (NFD) accents still matches (real-use
        # sweep 2026-12-30 12:54: NFD login was refused).
        v = unicodedata.normalize("NFC", v)
        # Control/format characters (NUL, bidi overrides, ...) can be
        # pasted at registration but not typed back at login, locking
        # the account out (cycle hunt 2026-12-30 22:56).
        if any(unicodedata.category(ch).startswith("C") for ch in v):
            raise ValueError("Password must not contain control characters")
        if len(v) < 8:
            raise ValueError("Password must be at least 8 characters")
        if len(v.encode()) > 72:
            raise ValueError("Password must be at most 72 bytes")
        return v


def verify_password(plain_password: str, hashed_password: str) -> bool:
    # Hashes are stored over the NFC form; fall back to the raw form so
    # accounts registered before normalization (hash of an NFD password)
    # can still sign in.
    candidates = [unicodedata.normalize("NFC", plain_password)]
    if candidates[0] != plain_password:
        candidates.append(plain_password)
    for candidate in candidates:
        try:
            if bcrypt.checkpw(candidate.encode(), hashed_password.encode()):
                return True
        except Exception:
            return False
    return False


def get_password_hash(password: str) -> str:
    salt = bcrypt.gensalt(rounds=settings.Bcrypt_ROUNDS)
    normalized = unicodedata.normalize("NFC", password)
    return bcrypt.hashpw(normalized.encode(), salt).decode()


async def verify_password_async(plain_password: str, hashed_password: str) -> bool:
    """bcrypt off the event loop.

    Rounds=12 costs ~0.3s of CPU. Run inline in an async handler it
    froze every other request on every device for that long (the
    tablet register/login hang and the stuck pages). Same cost and
    same hash, just on a worker thread.
    """
    return await asyncio.to_thread(verify_password, plain_password, hashed_password)


async def get_password_hash_async(password: str) -> str:
    return await asyncio.to_thread(get_password_hash, password)


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def create_access_token(data: dict, expires_delta: timedelta | None = None) -> str:
    to_encode = data.copy()
    expire = datetime.now(UTC) + (expires_delta or timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES))
    to_encode.update({"exp": expire.timestamp(), "type": "access"})
    encoded_jwt = jwt.encode(to_encode, settings.SECRET_KEY, algorithm=settings.ALGORITHM)
    return encoded_jwt


def refresh_token_lifetime(remember_me: bool | None) -> timedelta:
    """Server-side refresh-session lifetime for a "Remember me" choice.

    None means a legacy session issued before the choice existed; those
    keep the historical long lifetime. False is the short session-only
    login. Callers must apply this to both the JWT exp and the stored
    RefreshToken.expires_at, and rotation must preserve the choice.
    """
    if remember_me is False:
        return timedelta(hours=settings.SESSION_REFRESH_TOKEN_EXPIRE_HOURS)
    return timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS)


def create_refresh_token(data: dict, expires_delta: timedelta | None = None) -> str:
    to_encode = data.copy()
    expire = datetime.now(UTC) + (expires_delta or refresh_token_lifetime(True))
    to_encode.update({"exp": expire.timestamp(), "type": "refresh"})
    encoded_jwt = jwt.encode(to_encode, settings.SECRET_KEY, algorithm=settings.ALGORITHM)
    return encoded_jwt


def decode_token(token: str) -> dict:
    try:
        payload = jwt.decode(
            token,
            settings.SECRET_KEY,
            algorithms=[settings.ALGORITHM],
            options={"verify_exp": False},  # exp checked manually below (float timestamps)
        )
        exp = payload.get("exp")
        if exp is None or float(exp) < datetime.now(UTC).timestamp():
            raise UnauthenticatedError("Invalid or expired token")
        return payload
    except UnauthenticatedError:
        raise
    except (JWTError, ValueError, Exception):
        raise UnauthenticatedError("Invalid or expired token") from None


async def get_user_by_id(user_id: str) -> User | None:
    async with db.async_session_factory() as session:
        result = await session.get(User, user_id)
        return result


def normalize_email(email: str) -> str:
    """Canonical email form for storage and lookup.

    Registration goes through EmailStr, which NFC-normalizes, so the
    stored address is composed; the login form is a raw string, so
    the same address typed with decomposed (NFD) accents missed the
    row and login failed with 401 (cycle hunt 2026-12-30 23:54).
    Every email entry point (register, login, lookup) must use this.
    """
    return unicodedata.normalize("NFC", email.strip().lower())


async def get_user_by_email(email: str) -> User | None:
    async with db.async_session_factory() as session:
        from sqlalchemy import select

        stmt = select(User).where(User.email == normalize_email(email))
        result = await session.execute(stmt)
        return result.scalar_one_or_none()


# Precomputed rounds=12 hash of a throwaway password. Computing it at
# import blocked startup for ~0.3s and, worse, the first login paid it
# inline; a constant keeps the timing equalization with no cost.
_DUMMY_HASH = "$2b$12$Be5dETi5YMyan/nlgn663OHyU584aMSYkkw66QKSjCc3Up1efvPdi"


async def authenticate_user(email: str, password: str) -> User | None:
    user = await get_user_by_email(email)
    if not user:
        await verify_password_async(password, _DUMMY_HASH)  # equalize timing
        return None
    if not await verify_password_async(password, user.hashed_password):
        return None
    return user


# Throttle for device last_seen writes from the auth hot path: at most
# one DB write per session per interval, best-effort only.
_last_seen_writes: dict[str, float] = {}
_LAST_SEEN_INTERVAL_SECONDS = 60
# In-memory last authenticated activity per device session (sid ->
# epoch). Updated on every authenticated request at zero DB cost, so
# the LAN devices list can drop a disconnected device promptly
# (expiry window in app.lan.devices) instead of showing every
# remember-me session for 30 days. The DB last_seen_at column is the
# durable fallback across restarts, written at most once a minute.
_session_activity: dict[str, float] = {}


def session_last_activity(session_id: str) -> float | None:
    return _session_activity.get(str(session_id))


def _note_session_activity(session_id: str) -> None:
    now = time.time()
    _session_activity[str(session_id)] = now
    if len(_session_activity) > 10000:
        cutoff = now - 3600
        for stale in [k for k, v in _session_activity.items() if v < cutoff]:
            del _session_activity[stale]


async def get_current_user(token: str = Depends(oauth2_scheme)) -> User:
    credentials_exception = UnauthenticatedError("Could not validate credentials")
    try:
        payload = decode_token(token)
        if payload.get("type") != "access":
            raise credentials_exception
        user_id = payload.get("sub")
        if not isinstance(user_id, str) or not user_id:
            raise credentials_exception
        token_data = TokenData(user_id=user_id)
    except JWTError:
        raise credentials_exception from None

    sid = payload.get("sid")
    async with db.async_session_factory() as session:
        user = await session.get(User, token_data.user_id)
        if user is None or not user.is_active:
            raise credentials_exception
        if sid:
            # Access tokens issued for a device session carry its id.
            # An explicit disconnect stamps disconnected_at, which kills
            # the access token now instead of at expiry; refresh
            # rotation revokes without the stamp, so in-flight requests
            # survive a refresh. Legacy tokens have no sid and are
            # accepted until they expire (<= ACCESS_TOKEN_EXPIRE_MINUTES).
            row = await session.get(RefreshToken, str(sid))
            if row is None or str(row.user_id) != str(user.id) or row.disconnected_at is not None:
                raise credentials_exception
            # The refresh session's absolute expiry (remember-me vs
            # session-only cap) also bounds the access token: a short
            # session must not stay usable past its cap just because
            # the last access token has minutes left.
            if row.expires_at is not None:
                expires = row.expires_at
                if expires.tzinfo is None:
                    expires = expires.replace(tzinfo=UTC)
                if expires <= datetime.now(UTC):
                    raise credentials_exception
            _note_session_activity(str(sid))
            now = time.time()
            if now - _last_seen_writes.get(str(sid), 0) >= _LAST_SEEN_INTERVAL_SECONDS:
                _last_seen_writes[str(sid)] = now
                if len(_last_seen_writes) > 10000:
                    _last_seen_writes.clear()
                    _last_seen_writes[str(sid)] = now
                try:
                    row.last_seen_at = datetime.now(UTC).replace(tzinfo=None)
                    await session.commit()
                except Exception:
                    await session.rollback()  # last_seen must never break auth
    return user


oauth2_scheme_optional = OAuth2PasswordBearer(tokenUrl="/auth/login", auto_error=False)


async def get_current_user_from_token(
    token: str | None = Query(None, alias="token"),
    header_token: str | None = Depends(oauth2_scheme_optional),
) -> User:
    """Get current user - supports both Authorization header and ?token= query param.

    Used for SSE endpoints where EventSource cannot set Authorization headers.
    """
    raw = header_token or token
    if not raw:
        raise UnauthenticatedError("Could not validate credentials")
    return await get_current_user(raw)


async def revoke_refresh_token(token_hash: str) -> None:
    async with db.async_session_factory() as session:
        from sqlalchemy import select

        stmt = select(RefreshToken).where(RefreshToken.token_hash == token_hash)
        result = await session.execute(stmt)
        refresh_token = result.scalar_one_or_none()
        if refresh_token:
            refresh_token.is_revoked = True
            session.add(refresh_token)
            await session.commit()


async def delete_all_refresh_tokens(user_id: str) -> None:
    async with db.async_session_factory() as session:
        from sqlalchemy import delete

        stmt = delete(RefreshToken).where(RefreshToken.user_id == user_id)
        await session.execute(stmt)
        await session.commit()
