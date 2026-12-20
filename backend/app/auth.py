import bcrypt
import hashlib
import uuid
from datetime import datetime, timedelta, timezone
from typing import Optional

from fastapi import Depends, HTTPException, Query, status
from fastapi.security import OAuth2PasswordBearer, OAuth2PasswordRequestForm
from jose import JWTError, jws
from pydantic import BaseModel, EmailStr, field_validator

from app.config import settings
from app import db
from app.db import User, RefreshToken
from app.errors import UnauthenticatedError

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/auth/login")


class Token(BaseModel):
    access_token: str
    refresh_token: str | None = None
    token_type: str = "bearer"


class TokenData(BaseModel):
    user_id: Optional[str] = None
    correlation_id: Optional[str] = None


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


def create_access_token(data: dict, expires_delta: Optional[timedelta] = None) -> str:
    to_encode = data.copy()
    expire = datetime.now(timezone.utc) + (expires_delta or timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES))
    to_encode.update({"exp": expire.timestamp(), "type": "access"})
    encoded_jwt = jws.sign(to_encode, settings.SECRET_KEY, algorithm=settings.ALGORITHM)
    return encoded_jwt


def create_refresh_token(data: dict, expires_delta: Optional[timedelta] = None) -> str:
    to_encode = data.copy()
    expire = datetime.now(timezone.utc) + (expires_delta or timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS))
    to_encode.update({"exp": expire.timestamp(), "type": "refresh"})
    encoded_jwt = jws.sign(to_encode, settings.SECRET_KEY, algorithm=settings.ALGORITHM)
    return encoded_jwt


def decode_token(token: str) -> dict:
    try:
        import json
        payload_bytes = jws.verify(token, settings.SECRET_KEY, algorithms=[settings.ALGORITHM])
        if isinstance(payload_bytes, bytes):
            payload = json.loads(payload_bytes.decode('utf-8'))
        else:
            payload = payload_bytes
        exp = payload.get("exp")
        if exp is None or float(exp) < datetime.now(timezone.utc).timestamp():
            raise UnauthenticatedError("Invalid or expired token")
        return payload
    except UnauthenticatedError:
        raise
    except (JWTError, ValueError, Exception):
        raise UnauthenticatedError("Invalid or expired token")


async def get_user_by_id(user_id: str) -> Optional[User]:
    async with db.async_session_factory() as session:
        result = await session.get(User, user_id)
        return result


async def get_user_by_email(email: str) -> Optional[User]:
    async with db.async_session_factory() as session:
        from sqlalchemy import select
        stmt = select(User).where(User.email == email)
        result = await session.execute(stmt)
        return result.scalar_one_or_none()


async def authenticate_user(email: str, password: str) -> Optional[User]:
    user = await get_user_by_email(email)
    if not user:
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
        raise credentials_exception

    user = await get_user_by_id(token_data.user_id)
    if user is None or not user.is_active:
        raise credentials_exception
    return user


oauth2_scheme_optional = OAuth2PasswordBearer(tokenUrl="/auth/login", auto_error=False)


async def get_current_user_from_token(
    token: Optional[str] = Query(None, alias="token"),
    header_token: Optional[str] = Depends(oauth2_scheme_optional),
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
        from sqlalchemy import select, update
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