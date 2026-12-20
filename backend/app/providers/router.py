import structlog
from datetime import datetime
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, ConfigDict, field_validator

from app import db
from app.db import User
from app.auth import get_current_user
from app.errors import (
    ErrorCodes,
    NotFoundError,
    ValidationError,
    PermissionDeniedError,
    ProviderUnavailableError,
    error_response,
)
from app.models.provider_connection import ProviderConnection, ProviderConnectionStatus
from app.secret_store import store_secret, retrieve_secret, delete_secret
from app.models.company import Company
from app.collab.permissions import (
    accessible_company_ids,
    CompanyRole,
)

logger = structlog.get_logger()

router = APIRouter(prefix="/providers", tags=["providers"])


class ProviderCreate(BaseModel):
    model_config = ConfigDict(protected_namespaces=())

    name: str
    base_url: str
    secret: Optional[str] = None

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

    name: Optional[str] = None
    base_url: Optional[str] = None
    secret: Optional[str] = None
    status: Optional[str] = None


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


async def get_provider_by_id(provider_id: str, user: User) -> Optional[ProviderConnection]:
    async with db.async_session_factory() as session:
        from sqlalchemy import select
        stmt = select(ProviderConnection).where(
            ProviderConnection.id == provider_id,
            ProviderConnection.owner_user_id == user.id
        )
        result = await session.execute(stmt)
        return result.scalar_one_or_none()


async def get_provider_in_accessible_companies(provider_id: str, user: User) -> Optional[ProviderConnection]:
    """Get provider if user owns it OR if user is admin+ in the provider's company."""
    async with db.async_session_factory() as session:
        from sqlalchemy import select
        stmt = select(ProviderConnection).where(ProviderConnection.id == provider_id)
        provider = (await session.execute(stmt)).scalar_one_or_none()
        if not provider:
            return None

        # If user owns it, return it
        if provider.owner_user_id == user.id:
            return provider

        # Otherwise check if user has admin+ access to the provider's company
        # This allows admin+ members to reference the provider for employee creation
        from app.collab.permissions import get_user_role_in_company, CompanyRole
        from app.models.company import Company
        stmt = select(Company.id).where(Company.owner_user_id == provider.owner_user_id)
        for (comp_id,) in (await session.execute(stmt)).all():
            role = await get_user_role_in_company(session, comp_id, user.id)
            if role in (CompanyRole.ADMIN, CompanyRole.OWNER):
                return provider

        return None


@router.post("", response_model=ProviderPublic, status_code=status.HTTP_201_CREATED)
async def create_provider(
    provider_in: ProviderCreate,
    user: User = Depends(get_current_user),
):
    """Create a provider. Owner-managed only."""
    secret_ref = None
    if provider_in.secret:
        secret_ref = f"provider-{provider_in.name.lower().replace(' ', '-')}-{hash(provider_in.secret)}"

    async with db.async_session_factory() as session:
        provider = ProviderConnection(
            owner_user_id=user.id,
            name=provider_in.name,
            base_url=provider_in.base_url,
            secret_ref=secret_ref,
            status=ProviderConnectionStatus.UNTESTED.value,
        )
        session.add(provider)
        await session.commit()
        await session.refresh(provider)

        if provider_in.secret and secret_ref:
            store_secret(secret_ref, provider_in.secret)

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


@router.get("", response_model=List[ProviderPublic])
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
            ProviderConnection.id == provider_id,
            ProviderConnection.owner_user_id == user.id
        )
        provider = (await session.execute(stmt)).scalar_one_or_none()
        if not provider:
            raise NotFoundError("Provider not found")

        if provider_in.name is not None:
            provider.name = provider_in.name
        if provider_in.base_url is not None:
            provider.base_url = provider_in.base_url
        if provider_in.secret is not None:
            old_ref = provider.secret_ref
            if old_ref:
                delete_secret(old_ref)
            new_ref = f"provider-{provider.name.lower().replace(' ', '-')}-{hash(provider_in.secret)}"
            provider.secret_ref = new_ref
            store_secret(new_ref, provider_in.secret)
        if provider_in.status is not None:
            provider.status = provider_in.status

        session.add(provider)
        await session.commit()
        await session.refresh(provider)

    logger.info("provider_updated", provider_id=provider.id, user_id=user.id)
    provider.has_secret = provider.secret_ref is not None
    return ProviderPublic.model_validate(provider)


@router.delete("/{provider_id}")
async def delete_provider(provider_id: str, user: User = Depends(get_current_user)):
    """Delete a provider. Owner-managed only."""
    async with db.async_session_factory() as session:
        from sqlalchemy import select, delete
        stmt = select(ProviderConnection).where(
            ProviderConnection.id == provider_id,
            ProviderConnection.owner_user_id == user.id
        )
        provider = (await session.execute(stmt)).scalar_one_or_none()
        if not provider:
            raise NotFoundError("Provider not found")

        if provider.secret_ref:
            delete_secret(provider.secret_ref)

        stmt = delete(ProviderConnection).where(ProviderConnection.id == provider_id)
        await session.execute(stmt)
        await session.commit()

    logger.info("provider_deleted", provider_id=provider_id, user_id=user.id)
    return {"message": "Provider deleted"}


@router.post("/{provider_id}/probe", response_model=List[ModelInfo])
async def probe_provider(provider_id: str, user: User = Depends(get_current_user)):
    """Probe a provider for models. Owner can probe; admin+ in provider's company can also probe."""
    provider = await get_provider_in_accessible_companies(provider_id, user)
    if not provider:
        raise NotFoundError("Provider not found")

    if not provider.secret_ref:
        raise ValidationError("Provider has no secret configured")

    secret_value = retrieve_secret(provider.secret_ref)
    if not secret_value:
        raise ValidationError("Failed to retrieve provider secret")

    from app.adapters.openai import OpenAIAdapter, OpenAIConfig

    config = OpenAIConfig(
        base_url=provider.base_url,
        secret_ref=provider.secret_ref,
    )
    adapter = OpenAIAdapter(config)

    try:
        models = await adapter.probe_models(secret_value)
        return [ModelInfo(
            id=m.id,
            display_name=m.display_name,
            provider_model_id=m.provider_model_id,
            capabilities=m.capabilities,
        ) for m in models]
    except Exception as e:
        raise ProviderUnavailableError(f"Failed to probe provider: {str(e)}") from e