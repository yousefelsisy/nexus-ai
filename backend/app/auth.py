import hashlib
from datetime import UTC, datetime, timedelta

import bcrypt
import jwt
from fastapi import Depends, Query
from fastapi.security import OAuth2PasswordBearer
from jwt.exceptions import InvalidTokenError as JWTError
from pydantic import BaseModel, EmailStr, field_validator

from app import db
from app.config import settings
from app.db import RefreshToken, User
from app.errors import UnauthenticatedError

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/auth/login")


class Token(BaseModel):
    access_token: str
    refresh_token: str | None = None
    token_type: str = "bearer"


class TokenData(BaseModel):
    user_id: str | None = None
    correlation_id: str | None = None


class UserInDB(User):
    pass


class UserPublic(BaseModel):
    id: str
    email: str
    is_active: bool
    is_admin: bool
    created_at: datetime
    updated_at: datetime

    class Config:
        from_attributes = True


class UserCreate(BaseModel):
    email: EmailStr
    password: str

    @field_validator("password")
    @classmethod
    def _password_policy(cls, v: str) -> str:
        if len(v) < 8:
            raise ValueError("Password must be at least 8 characters")
        if len(v.encode()) > 72:
            raise ValueError("Password must be at most 72 bytes")
        return v

    class Config:
        from_attributes = True


def verify_password(plain_password: str, hashed_password: str) -> bool:
    try:
        return bcrypt.checkpw(plain_password.encode(), hashed_password.encode())
    except Exception:
        return False


def get_password_hash(password: str) -> str:
    salt = bcrypt.gensalt(rounds=settings.Bcrypt_ROUNDS)
    return bcrypt.hashpw(password.encode(), salt).decode()


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def create_access_token(data: dict, expires_delta: timedelta | None = None) -> str:
    to_encode = data.copy()
    expire = datetime.now(UTC) + (expires_delta or timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES))
    to_encode.update({"exp": expire.timestamp(), "type": "access"})
    encoded_jwt = jwt.encode(to_encode, settings.SECRET_KEY, algorithm=settings.ALGORITHM)
    return encoded_jwt


def create_refresh_token(data: dict, expires_delta: timedelta | None = None) -> str:
    to_encode = data.copy()
    expire = datetime.now(UTC) + (expires_delta or timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS))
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


async def get_user_by_email(email: str) -> User | None:
    async with db.async_session_factory() as session:
        from sqlalchemy import select

        stmt = select(User).where(User.email == email)
        result = await session.execute(stmt)
        return result.scalar_one_or_none()


_DUMMY_HASH = bcrypt.hashpw(b"nexus-dummy-password", bcrypt.gensalt(rounds=12)).decode()


async def authenticate_user(email: str, password: str) -> User | None:
    user = await get_user_by_email(email.strip().lower())
    if not user:
        verify_password(password, _DUMMY_HASH)  # equalize timing, no enumeration
        return None
    if not verify_password(password, user.hashed_password):
        return None
    return user


async def get_current_user(token: str = Depends(oauth2_scheme)) -> User:
    credentials_exception = UnauthenticatedError("Could not validate credentials")
    try:
        payload = decode_token(token)
        if payload.get("type") != "access":
            raise credentials_exception
        user_id: str = payload.get("sub")
        if user_id is None:
            raise credentials_exception
        token_data = TokenData(user_id=user_id)
    except JWTError:
        raise credentials_exception from None

    user = await get_user_by_id(token_data.user_id)
    if user is None or not user.is_active:
        raise credentials_exception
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
