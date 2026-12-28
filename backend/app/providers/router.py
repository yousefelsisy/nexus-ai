import uuid
from datetime import datetime
from urllib.parse import urlparse

import structlog
from fastapi import APIRouter, Depends, status
from pydantic import BaseModel, ConfigDict, field_validator

from app import db
from app.auth import get_current_user
from app.db import User
from app.errors import (
    NotFoundError,
    ProviderUnavailableError,
    ValidationError,
)
from app.models.provider_connection import ProviderConnection, ProviderConnectionStatus
from app.netenv import literal_ip
from app.secret_store import delete_secret, retrieve_secret, store_secret

logger = structlog.get_logger()

router = APIRouter(prefix="/providers", tags=["providers"])


class ProviderCreate(BaseModel):
    model_config = ConfigDict(protected_namespaces=())

    name: str
    base_url: str
    secret: str | None = None

    @field_validator("name")
    @classmethod
    def validate_name(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("Name cannot be empty")
        return v.strip()

    @field_validator("base_url")
    @classmethod
    def validate_base_url(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("Base URL cannot be empty")
        return v.strip()


class ProviderUpdate(BaseModel):
    model_config = ConfigDict(protected_namespaces=())

    name: str | None = None
    base_url: str | None = None
    secret: str | None = None
    status: str | None = None


class ProviderPublic(BaseModel):
    id: str
    name: str
    base_url: str
    status: str
    created_at: datetime
    updated_at: datetime
    has_secret: bool = False

    class Config:
        from_attributes = True


class ModelInfo(BaseModel):
    id: str
    display_name: str
    provider_model_id: str
    capabilities: dict


async def get_provider_by_id(provider_id: str, user: User) -> ProviderConnection | None:
    async with db.async_session_factory() as session:
        from sqlalchemy import select

        stmt = select(ProviderConnection).where(
            ProviderConnection.id == provider_id, ProviderConnection.owner_user_id == user.id
        )
        result = await session.execute(stmt)
        return result.scalar_one_or_none()


async def get_provider_in_accessible_companies(provider_id: str, user: User) -> ProviderConnection | None:
    """Get provider if user owns it OR if user is admin+ in the provider's company."""
    async with db.async_session_factory() as session:
        from sqlalchemy import select

        stmt = select(ProviderConnection).where(ProviderConnection.id == provider_id)
        provider = (await session.execute(stmt)).scalar_one_or_none()
        if not provider:
            return None

        # Owner, or the instance (global) admin with full
        # permission over every company.
        if provider.owner_user_id == user.id or getattr(user, "is_admin", False):
            return provider

        # Otherwise check if user has admin+ access to the provider's company
        # This allows admin+ members to reference the provider for employee creation
        from app.collab.permissions import CompanyRole, get_user_role_in_company
        from app.models.company import Company

        stmt = select(Company.id).where(Company.owner_user_id == provider.owner_user_id)
        for (comp_id,) in (await session.execute(stmt)).all():
            role = await get_user_role_in_company(session, comp_id, user.id)
            if role in (CompanyRole.ADMIN, CompanyRole.OWNER):
                return provider

        return None



def validate_provider_url(url: str, user: User) -> str:
    """Reject key-leak / SSRF shapes. Private/local targets (Ollama,
    FreeLLMAPI) stay possible for the instance admin only; public targets
    must be https so the API key is never sent in plaintext."""
    parsed = urlparse(url.strip())
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        raise ValidationError("Base URL must be an http(s) URL with a host")
    if parsed.username or parsed.password:
        raise ValidationError("Base URL must not contain embedded credentials")
    if parsed.query or parsed.fragment:
        raise ValidationError("Base URL must not contain a query string or fragment")
    host = parsed.hostname.lower().rstrip(".")
    is_local_name = host in ("localhost",) or host.endswith((".local", ".internal"))
    # Literal IPs in any resolver-accepted form (2130706433, 0x7f000001,
    # 0177.0.0.1, 127.1 all mean 127.0.0.1) count as private targets.
    ip = literal_ip(host)
    is_private_ip = ip is not None and not ip.is_global
    if is_local_name or is_private_ip:
        if not getattr(user, "is_admin", False):
            raise ValidationError("Local/private provider URLs require the instance admin")
    elif parsed.scheme != "https":
        raise ValidationError("Public provider URLs must use https")
    return url.strip()

@router.post("", response_model=ProviderPublic, status_code=status.HTTP_201_CREATED)
async def create_provider(
    provider_in: ProviderCreate,
    user: User = Depends(get_current_user),
):
    """Create a provider. Owner-managed only."""
    provider_in.base_url = validate_provider_url(provider_in.base_url, user)
    secret_ref = None
    if provider_in.secret:
        secret_ref = f"provider-{uuid.uuid4()}"

    async with db.async_session_factory() as session:
        provider = ProviderConnection(
            owner_user_id=user.id,
            name=provider_in.name,
            base_url=provider_in.base_url,
            secret_ref=secret_ref,
            status=ProviderConnectionStatus.UNTESTED.value,
        )
        # Store the secret first: committing first could leave a
        # provider pointing at a secret that never got stored.
        if provider_in.secret and secret_ref:
            store_secret(secret_ref, provider_in.secret)
        session.add(provider)
        try:
            await session.commit()
        except Exception:
            await session.rollback()
            if secret_ref:
                delete_secret(secret_ref)
            raise
        await session.refresh(provider)

    logger.info("provider_created", provider_id=provider.id, user_id=user.id)
    return ProviderPublic(
        id=provider.id,
        name=provider.name,
        base_url=provider.base_url,
        status=provider.status,
        created_at=provider.created_at,
        updated_at=provider.updated_at,
        has_secret=secret_ref is not None,
    )


@router.get("", response_model=list[ProviderPublic])
async def list_providers(user: User = Depends(get_current_user)):
    """List providers owned by the user. Secrets never shared."""
    async with db.async_session_factory() as session:
        from sqlalchemy import select

        stmt = select(ProviderConnection).where(ProviderConnection.owner_user_id == user.id)
        result = await session.execute(stmt)
        providers = result.scalars().all()

    for p in providers:
        p.has_secret = p.secret_ref is not None
    return [ProviderPublic.model_validate(p) for p in providers]


@router.get("/{provider_id}", response_model=ProviderPublic)
async def get_provider(provider_id: str, user: User = Depends(get_current_user)):
    """Get a provider by ID. Owner can access; admin+ in provider's company can also access."""
    provider = await get_provider_in_accessible_companies(provider_id, user)
    if not provider:
        raise NotFoundError("Provider not found")

    provider.has_secret = provider.secret_ref is not None
    return ProviderPublic.model_validate(provider)


@router.patch("/{provider_id}", response_model=ProviderPublic)
async def update_provider(
    provider_id: str,
    provider_in: ProviderUpdate,
    user: User = Depends(get_current_user),
):
    """Update a provider. Owner-managed only."""
    async with db.async_session_factory() as session:
        from sqlalchemy import select

        stmt = select(ProviderConnection).where(
            ProviderConnection.id == provider_id, ProviderConnection.owner_user_id == user.id
        )
        provider = (await session.execute(stmt)).scalar_one_or_none()
        if not provider:
            raise NotFoundError("Provider not found")

        # Validate all fields BEFORE touching the secret store: an
        # invalid status used to delete the old key, then 422.
        new_base_url = (
            validate_provider_url(provider_in.base_url, user)
            if provider_in.base_url is not None
            else None
        )
        if provider_in.status is not None and provider_in.status not in [
            st.value for st in ProviderConnectionStatus
        ]:
            raise ValidationError("Invalid provider status")

        if provider_in.name is not None:
            provider.name = provider_in.name
        if new_base_url is not None:
            provider.base_url = new_base_url
        old_ref = provider.secret_ref
        new_ref = None
        if provider_in.secret is not None:
            if provider_in.secret:
                new_ref = f"provider-{uuid.uuid4()}"
                store_secret(new_ref, provider_in.secret)
                provider.secret_ref = new_ref
            else:
                # Explicit empty secret clears the stored key.
                provider.secret_ref = None
        if provider_in.status is not None:
            provider.status = provider_in.status

        session.add(provider)
        try:
            await session.commit()
        except Exception:
            await session.rollback()
            if new_ref:
                delete_secret(new_ref)
            raise
        if provider_in.secret is not None and old_ref and old_ref != new_ref:
            delete_secret(old_ref)
        await session.refresh(provider)

    logger.info("provider_updated", provider_id=provider.id, user_id=user.id)
    provider.has_secret = provider.secret_ref is not None
    return ProviderPublic.model_validate(provider)


@router.delete("/{provider_id}")
async def delete_provider(provider_id: str, user: User = Depends(get_current_user)):
    """Delete a provider. Owner-managed only."""
    async with db.async_session_factory() as session:
        from sqlalchemy import delete, select

        stmt = select(ProviderConnection).where(
            ProviderConnection.id == provider_id, ProviderConnection.owner_user_id == user.id
        )
        provider = (await session.execute(stmt)).scalar_one_or_none()
        if not provider:
            raise NotFoundError("Provider not found")

        # Detach employees using this provider, else the FK constraint
        # (foreign_keys=ON in production) makes the delete fail.
        from sqlalchemy import update as _update

        from app.models.employee import Employee as _Employee

        await session.execute(
            _update(_Employee)
            .where(_Employee.provider_connection_id == provider_id)
            .values(provider_connection_id=None, provider_model_id=None)
        )
        secret_ref = provider.secret_ref
        stmt = delete(ProviderConnection).where(ProviderConnection.id == provider_id)
        await session.execute(stmt)
        await session.commit()
        if secret_ref:
            delete_secret(secret_ref)

    logger.info("provider_deleted", provider_id=provider_id, user_id=user.id)
    return {"message": "Provider deleted"}


@router.post("/{provider_id}/probe", response_model=list[ModelInfo])
async def probe_provider(provider_id: str, user: User = Depends(get_current_user)):
    """Probe a provider for models. Owner can probe; admin+ in provider's company can also probe."""
    provider = await get_provider_in_accessible_companies(provider_id, user)
    if not provider:
        raise NotFoundError("Provider not found")

    # Secret is optional: keyless local providers (e.g. Ollama) can be
    # probed without one, matching the adapter (secret=None).
    secret_value = retrieve_secret(provider.secret_ref) if provider.secret_ref else None
    if provider.secret_ref and not secret_value:
        raise ValidationError("Failed to retrieve provider secret")

    from app.adapters.openai import OpenAIAdapter, OpenAIConfig

    config = OpenAIConfig(
        base_url=provider.base_url,
        secret_ref=provider.secret_ref,
    )
    adapter = OpenAIAdapter(config)

    try:
        models = await adapter.probe_models(secret_value)
        return [
            ModelInfo(
                id=m.id,
                display_name=m.display_name,
                provider_model_id=m.provider_model_id,
                capabilities=m.capabilities,
            )
            for m in models
        ]
    except Exception as e:
        raise ProviderUnavailableError(f"Failed to probe provider: {e!s}") from e
