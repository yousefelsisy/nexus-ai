import uuid
from datetime import datetime
from urllib.parse import urlparse

import structlog
from fastapi import APIRouter, Depends, status
from pydantic import BaseModel, ConfigDict, Field, field_validator

from app import db
from app.auth import get_current_user
from app.db import User
from app.errors import (
    NotFoundError,
    ProviderUnavailableError,
    ValidationError,
)
from app.models.provider_connection import ProviderConnection, ProviderConnectionStatus
from app.netenv import invalid_bracketed_host, is_local_host
from app.secret_store import delete_secret, retrieve_secret, store_secret
from app.text_validation import clean_display_name, clean_secret_value

logger = structlog.get_logger()

router = APIRouter(prefix="/providers", tags=["providers"])


class ProviderCreate(BaseModel):
    # extra="forbid": a mistyped field name must 422, not be
    # silently ignored while a default takes its place
    # (cycle hunt 2026-12-30 23:33, backend).
    model_config = ConfigDict(protected_namespaces=(), extra="forbid")

    # Caps match the rest of the API (names 255, URLs 2000); these were
    # unbounded, so a 10k-char name/URL or 100k-char secret was stored.
    name: str = Field(min_length=1, max_length=255)
    base_url: str = Field(min_length=1, max_length=2000)
    secret: str | None = Field(default=None, max_length=8192)

    @field_validator("name")
    @classmethod
    def validate_name(cls, v: str) -> str:
        return clean_display_name(v)

    @field_validator("base_url")
    @classmethod
    def validate_base_url(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("Base URL cannot be empty")
        return v.strip()

    @field_validator("secret")
    @classmethod
    def validate_secret(cls, v: str | None) -> str | None:
        return clean_secret_value(v)


class ProviderUpdate(BaseModel):
    # extra="forbid": a mistyped field name must 422, not be
    # silently ignored while a default takes its place
    # (cycle hunt 2026-12-30 23:33, backend).
    model_config = ConfigDict(protected_namespaces=(), extra="forbid")

    name: str | None = Field(default=None, max_length=255)
    base_url: str | None = Field(default=None, max_length=2000)
    secret: str | None = Field(default=None, max_length=8192)
    status: str | None = Field(default=None, max_length=32)

    @field_validator("name")
    @classmethod
    def validate_name(cls, v: str | None) -> str | None:
        return clean_display_name(v) if v is not None else v

    @field_validator("secret")
    @classmethod
    def validate_secret(cls, v: str | None) -> str | None:
        return clean_secret_value(v)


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
    # urlparse strips tab/CR/LF anywhere, so control characters
    # would make the stored URL parse differently downstream.
    if any(ord(ch) <= 0x20 or ord(ch) == 0x7F for ch in url.strip()):
        raise ValidationError("Base URL must not contain control characters or spaces")
    try:
        parsed = urlparse(url.strip())
    except ValueError:
        # Malformed IPv6 literal ("http://[::1/v1") raises in urlparse
        # itself; that used to escape as a 500 (sweep 2026-12-30 13:54).
        raise ValidationError("Base URL must be an http(s) URL with a host") from None
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        raise ValidationError("Base URL must be an http(s) URL with a host")
    # Percent-encoded host (%31%32%37.0.0.1 = 127.0.0.1): the MCP /
    # outbound check rejects '%', but this hand-rolled copy did not,
    # so a non-admin could store an encoded-loopback provider on
    # create and PATCH while plain loopback was refused (real-use
    # sweep 2026-12-31 05:54 backend). Real hostnames never contain
    # '%'; IPv6 zone ids (%25eth0) are local-only anyway.
    if "%" in parsed.hostname:
        raise ValidationError("Base URL host must not be percent-encoded")
    if invalid_bracketed_host(parsed):
        # Future IP literal (https://[v7.a]/v1): stored as a public
        # host, unconnectable, probe 503 (sweep 2026-12-31 06:54).
        raise ValidationError("Base URL must be an http(s) URL with a host")
    if parsed.username or parsed.password:
        raise ValidationError("Base URL must not contain embedded credentials")
    if parsed.query or parsed.fragment:
        raise ValidationError("Base URL must not contain a query string or fragment")
    # urlparse only range-checks the port when .port is accessed, so
    # :0 / :99999 used to be stored and only fail later at probe time
    # with a confusing connection error (sweep 2026-12-29 12:54).
    try:
        port = parsed.port
    except ValueError:
        raise ValidationError("Base URL port must be between 1 and 65535") from None
    if port is not None and not 1 <= port <= 65535:
        raise ValidationError("Base URL port must be between 1 and 65535")
    host = parsed.hostname.lower().rstrip(".")
    # Local names (localhost, *.localhost, *.local, *.internal) and
    # literal IPs in any resolver-accepted form (2130706433,
    # 0x7f000001, 0177.0.0.1, 127.1 all mean 127.0.0.1) count as
    # private targets. Shared with netenv so the classification
    # cannot drift (sub.localhost slipped through the copy here,
    # cycle hunt 2026-12-30 23:54).
    if is_local_host(host):
        if not getattr(user, "is_admin", False):
            raise ValidationError("Local/private provider URLs require the instance admin")
    elif parsed.scheme != "https":
        raise ValidationError("Public provider URLs must use https")
    return url.strip()


async def validate_provider_url_resolved(url: str, user: User) -> str:
    """validate_provider_url + DNS check for non-admins.

    A public hostname that resolves to loopback/LAN (e.g.
    127.0.0.1.nip.io) passed the literal checks, so a non-admin
    could point a provider at a local service and the server would
    send it the stored API key on probe/task calls. MCP URLs
    already get this resolved-host check; providers now match.
    The instance admin keeps local targets (Ollama etc.).
    """
    cleaned = validate_provider_url(url, user)
    if not getattr(user, "is_admin", False):
        from app.netenv import resolved_host_is_nonpublic

        if await resolved_host_is_nonpublic(cleaned):
            raise ValidationError(
                "Local/private provider URLs require the instance admin"
            )
    return cleaned

def _has_usable_secret(secret_ref: str | None) -> bool:
    """True only when the secret is actually in the local store.

    secret_ref survives export/import (it is a DB column) while the
    secret itself is never exported, so ref-presence alone reported
    has_secret=true on a fresh device where no key exists yet.
    """
    return bool(secret_ref) and retrieve_secret(secret_ref) is not None


@router.post("", response_model=ProviderPublic, status_code=status.HTTP_201_CREATED)
async def create_provider(
    provider_in: ProviderCreate,
    user: User = Depends(get_current_user),
):
    """Create a provider. Owner-managed only."""
    provider_in.base_url = await validate_provider_url_resolved(provider_in.base_url, user)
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
async def list_providers(
    company_id: str | None = None,
    user: User = Depends(get_current_user),
):
    """List the user's providers, or those usable in one company.

    Employee save only accepts a provider owned by the company
    owner. Scoping by company therefore returns the company
    owner's providers (never secrets) to an admin+ of that
    company, instead of the caller's own providers, which the
    employee form offered and then rejected with 403 when the
    company belonged to someone else.
    """
    async with db.async_session_factory() as session:
        from sqlalchemy import select

        owner_user_id = user.id
        if company_id:
            from app.collab.permissions import require_company_role
            from app.models.company import Company
            from app.models.membership import CompanyRole

            await require_company_role(session, company_id, user, CompanyRole.ADMIN)
            company = await session.get(Company, company_id)
            if not company:
                raise NotFoundError("Company not found")
            owner_user_id = company.owner_user_id

        stmt = select(ProviderConnection).where(
            ProviderConnection.owner_user_id == owner_user_id
        )
        result = await session.execute(stmt)
        providers = result.scalars().all()

    for p in providers:
        p.has_secret = _has_usable_secret(p.secret_ref)
    return [ProviderPublic.model_validate(p) for p in providers]


@router.get("/{provider_id}", response_model=ProviderPublic)
async def get_provider(provider_id: str, user: User = Depends(get_current_user)):
    """Get a provider by ID. Owner can access; admin+ in provider's company can also access."""
    provider = await get_provider_in_accessible_companies(provider_id, user)
    if not provider:
        raise NotFoundError("Provider not found")

    provider.has_secret = _has_usable_secret(provider.secret_ref)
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
            await validate_provider_url_resolved(provider_in.base_url, user)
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
    provider.has_secret = _has_usable_secret(provider.secret_ref)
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
        result = await session.execute(stmt)
        if result.rowcount != 1:
            raise NotFoundError("Provider not found")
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

    # A provider owned by a non-admin must never resolve to a
    # local/private target at call time either (created before the
    # resolved-host check existed, or DNS changed since): probing
    # would send the owner's stored key to that local service.
    # Admin-owned local providers (Ollama) stay probeable.
    from app.auth import get_user_by_id
    from app.netenv import resolved_host_is_nonpublic

    owner = await get_user_by_id(provider.owner_user_id)
    if not (owner and getattr(owner, "is_admin", False)) and (
        await resolved_host_is_nonpublic(provider.base_url)
    ):
        raise ValidationError(
            "Local/private provider URLs require the instance admin"
        )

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

    async def _record_probe_result(ok: bool) -> None:
        # The probe is the only thing that learns whether the
        # endpoint actually works, but it never recorded it:
        # status stayed "untested" forever unless PATCHed by hand,
        # so "error" was a stale manual label (sweep 2026-12-31
        # 08:36 backend). Record active/error now; a manually
        # disabled/inactive provider stays off either way.
        async with db.async_session_factory() as session:
            row = await session.get(ProviderConnection, provider_id)
            if row and row.status not in ("inactive", "disabled"):
                row.status = "active" if ok else "error"
                await session.commit()

    try:
        models = await adapter.probe_models(secret_value)
        await _record_probe_result(True)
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
        await _record_probe_result(False)
        raise ProviderUnavailableError(f"Failed to probe provider: {e!s}") from e
