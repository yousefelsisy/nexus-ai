"""Projects: user-owned workspaces, optionally linked to a company.

Permissions (consistent with companies/collab):
- Read (GET one/list): project owner, instance admin, or any member
  (viewer+) of the linked company.
- Create: any authenticated user; linking a company requires member+
  in that company (viewer cannot).
- Update (PATCH): project owner, instance admin, or admin+ of the
  linked company. (Re)linking to a company requires member+ there.
- Delete: project owner, instance admin, or admin+ (owner/admin)
  of the linked company — full permissions over own project
  resources. Deletes the row only; the folder on disk is never
  removed.
- Non-members / unrelated users get 404 (IDOR-safe, as in collab);
  members with an insufficient role get 403.

folder_path: a validated absolute path string. A user-supplied path is
stored only (not created, moved, or required to exist; if it exists it
must be a directory). Blank/omitted on create (or blank/null on update)
creates a managed folder under ~/.nexus-ai/projects/<slug>
(NEXUS_PROJECTS_DIR overrides the root, mainly for tests).
"""

import os
import re
import unicodedata
from datetime import datetime
from pathlib import Path, PureWindowsPath
from typing import Literal

import structlog
from fastapi import APIRouter, Depends, Query, status
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import delete as sql_delete
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app import db
from app.auth import get_current_user
from app.collab.permissions import (
    RoleRank,
    accessible_company_ids,
    get_user_role_in_company,
    require_company_role,
)
from app.db import User
from app.errors import InternalError, NotFoundError, PermissionDeniedError, ValidationError
from app.models.membership import CompanyRole
from app.models.project import Project, ProjectStatus
from app.text_validation import OptionalMultilineText

logger = structlog.get_logger()

router = APIRouter(prefix="/projects", tags=["projects"])

ProjectStatusLiteral = Literal["active", "unfinished", "completed", "archived"]

# --- folder_path validation -------------------------------------------------

_MAX_FOLDER_PATH = 1024
# Path components that must never be a project workspace (secrets / creds).
_SECRET_COMPONENTS = {".ssh", ".aws", ".gnupg", ".kube", ".docker"}
_SECRET_COMPONENT_RE = re.compile(
    r"^(\.env(\..*)?|credentials.*|.*secret.*|.*\.pem|.*\.key|id_rsa.*|id_ed25519.*|"
    r".*\.keystore|.*\.pfx|.*\.p12)$",
    re.IGNORECASE,
)
# System locations that must never be a project workspace (POSIX).
_FORBIDDEN_POSIX_ROOTS = ("/etc", "/root", "/proc", "/sys", "/dev", "/boot", "/usr", "/bin", "/sbin")


def default_projects_root() -> Path:
    override = os.environ.get("NEXUS_PROJECTS_DIR")
    if override:
        return Path(override).expanduser()
    return Path.home() / ".nexus-ai" / "projects"


def slugify(name: str) -> str:
    ascii_name = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    slug = re.sub(r"[^a-z0-9]+", "-", ascii_name.lower()).strip("-")[:60].strip("-")
    return slug or "project"


def _check_components(parts: tuple[str, ...]) -> None:
    for part in parts:
        low = part.lower()
        if low in _SECRET_COMPONENTS or _SECRET_COMPONENT_RE.match(part):
            raise ValidationError("folder_path points at a secrets/credentials location")


def validate_folder_path(raw: str) -> str:
    """Validate a user-supplied folder_path; return the normalized absolute string.

    Rejects relative paths and any '..' traversal component, UNC paths,
    NUL/control characters, system roots, the home directory itself,
    ~/.nexus-ai itself (holds jwt.secret; only ~/.nexus-ai/projects/*
    is allowed there), and secrets/credentials locations. If the path
    exists it must be a directory, and the symlink-resolved target is
    re-checked against the same rules.
    """
    value = raw.strip()
    if not value:
        raise ValidationError("folder_path cannot be empty")
    if len(value) > _MAX_FOLDER_PATH:
        raise ValidationError("folder_path is too long")
    if any(ord(ch) < 32 or ord(ch) == 127 for ch in value):
        raise ValidationError("folder_path contains control characters")
    if value.startswith("\\\\"):
        raise ValidationError("folder_path must not be a UNC/network path")

    # Windows drive paths (C:\... / C:/...) when running on POSIX: validate
    # components syntactically and store as given (normalized separators).
    win = PureWindowsPath(value)
    if win.drive and not win.root:
        # "C:foo" is drive-relative (depends on the process CWD on
        # that drive), not an absolute path.
        raise ValidationError("folder_path must be an absolute path")
    if win.drive and os.name != "nt":
        if ".." in win.parts:
            raise ValidationError("folder_path must not contain '..'")
        if len(win.parts) <= 1:
            raise ValidationError("folder_path must not be a drive root")
        _check_components(win.parts[1:])
        return str(win)

    expanded = Path(value).expanduser()
    if not expanded.is_absolute():
        raise ValidationError("folder_path must be an absolute path")
    if ".." in expanded.parts:
        raise ValidationError("folder_path must not contain '..'")

    # Resolve symlinks for the existing prefix (strict=False keeps a
    # not-yet-existing tail) so a symlink cannot smuggle in a forbidden
    # target; the stored string is this normalized absolute path.
    resolved = expanded.resolve(strict=False)
    _check_components(resolved.parts)

    home = Path.home().resolve(strict=False)
    nexus_dir = (home / ".nexus-ai").resolve(strict=False)
    projects_root = default_projects_root().resolve(strict=False)
    if resolved == Path(resolved.anchor) or resolved == home:
        raise ValidationError("folder_path must not be a root or home directory")
    for root in _FORBIDDEN_POSIX_ROOTS:
        if resolved == Path(root) or Path(root) in resolved.parents:
            raise ValidationError("folder_path points at a system location")
    if (resolved == nexus_dir or nexus_dir in resolved.parents) and not (
        resolved == projects_root or projects_root in resolved.parents
    ):
        raise ValidationError("folder_path must not point inside ~/.nexus-ai (except ~/.nexus-ai/projects)")

    if resolved.exists() and not resolved.is_dir():
        raise ValidationError("folder_path exists and is not a directory")
    return str(resolved)


def create_managed_folder(name: str) -> str:
    """Create ~/.nexus-ai/projects/<slug> (deduped) and return its path."""
    root = default_projects_root()
    slug = slugify(name)
    try:
        root.mkdir(parents=True, exist_ok=True)
        for attempt in range(1, 1000):
            candidate = root / (slug if attempt == 1 else f"{slug}-{attempt}")
            try:
                candidate.mkdir(parents=False, exist_ok=False)
                return str(candidate.resolve(strict=False))
            except FileExistsError:
                if candidate.is_dir():
                    continue
                raise
    except OSError as exc:
        raise InternalError("Could not create project folder") from exc
    raise InternalError("Could not create project folder")


def _resolve_folder_path(raw: str | None, name: str) -> str:
    if raw is None or not raw.strip():
        return create_managed_folder(name)
    return validate_folder_path(raw)


# --- Pydantic models --------------------------------------------------------


def _clean_name(v: str) -> str:
    from app.text_validation import clean_display_name

    return clean_display_name(v, "Name")


def _clean_optional_id(v: str | None) -> str | None:
    if v is None:
        return None
    v = v.strip()
    return v or None


class ProjectCreate(BaseModel):
    # extra="forbid": a mistyped field name must 422, not be
    # silently ignored while a default takes its place
    # (cycle hunt 2026-12-30 23:33, backend).
    model_config = ConfigDict(protected_namespaces=(), extra="forbid")

    name: str = Field(min_length=1, max_length=255)
    description: OptionalMultilineText = Field(default=None, max_length=10000)
    status: ProjectStatusLiteral = ProjectStatus.ACTIVE.value
    company_id: str | None = None
    folder_path: str | None = Field(default=None, max_length=_MAX_FOLDER_PATH)

    _name = field_validator("name")(_clean_name)
    _company = field_validator("company_id")(_clean_optional_id)


class ProjectUpdate(BaseModel):
    """All fields optional; only sent fields change. Explicit nulls:
    description/company_id clear the value; folder_path null/blank
    creates a fresh managed folder (old folder is left on disk)."""

    # extra="forbid": a mistyped field name must 422, not be
    # silently ignored while a default takes its place
    # (cycle hunt 2026-12-30 23:33, backend).
    model_config = ConfigDict(protected_namespaces=(), extra="forbid")

    name: str | None = Field(default=None, min_length=1, max_length=255)
    description: OptionalMultilineText = Field(default=None, max_length=10000)
    status: ProjectStatusLiteral | None = None
    company_id: str | None = None
    folder_path: str | None = Field(default=None, max_length=_MAX_FOLDER_PATH)

    @field_validator("name")
    @classmethod
    def _name(cls, v: str | None) -> str | None:
        return _clean_name(v) if v is not None else None

    _company = field_validator("company_id")(_clean_optional_id)


class ProjectPublic(BaseModel):
    model_config = ConfigDict(protected_namespaces=(), from_attributes=True)

    id: str
    owner_user_id: str
    company_id: str | None = None
    name: str
    description: str | None = None
    status: str
    folder_path: str
    created_at: datetime
    updated_at: datetime
    # Caller's effective role: owner (project owner) | admin (instance
    # admin or company admin/owner) | member | viewer (company roles).
    my_role: str


# --- Permission helpers -----------------------------------------------------


async def _effective_role(session: AsyncSession, project: Project, user: User) -> str | None:
    if project.owner_user_id == user.id:
        return CompanyRole.OWNER.value
    if getattr(user, "is_admin", False):
        return CompanyRole.ADMIN.value
    if project.company_id:
        role = await get_user_role_in_company(session, project.company_id, user.id)
        return role.value if role else None
    return None


def _public(project: Project, my_role: str) -> ProjectPublic:
    return ProjectPublic(
        id=project.id,
        owner_user_id=project.owner_user_id,
        company_id=project.company_id,
        name=project.name,
        description=project.description,
        status=project.status,
        folder_path=project.folder_path,
        created_at=project.created_at,
        updated_at=project.updated_at,
        my_role=my_role,
    )


async def _get_project_for(
    session: AsyncSession, project_id: str, user: User, min_role: CompanyRole
) -> tuple[Project, str]:
    """Fetch a project enforcing min_role; 404 if no access at all."""
    project = await session.get(Project, project_id)
    if not project:
        raise NotFoundError("Project not found")
    role = await _effective_role(session, project, user)
    if role is None:
        raise NotFoundError("Project not found")
    # Instance admin bypasses the rank check (incl. owner-only delete)
    # while still reporting my_role="admin".
    if getattr(user, "is_admin", False):
        return project, role
    if RoleRank.from_role(role) < RoleRank.from_role(min_role.value):
        raise PermissionDeniedError(f"Requires {min_role.value} role or higher")
    return project, role


# --- Endpoints --------------------------------------------------------------


@router.post("", response_model=ProjectPublic, status_code=status.HTTP_201_CREATED)
async def create_project(project_in: ProjectCreate, user: User = Depends(get_current_user)):
    """Create a project owned by the caller. Linking a company needs member+ there."""
    async with db.async_session_factory() as session:
        if project_in.company_id:
            await require_company_role(session, project_in.company_id, user, CompanyRole.MEMBER)
        folder_path = _resolve_folder_path(project_in.folder_path, project_in.name)
        project = Project(
            owner_user_id=user.id,
            company_id=project_in.company_id,
            name=project_in.name,
            description=project_in.description,
            status=project_in.status,
            folder_path=folder_path,
        )
        session.add(project)
        await session.commit()
        await session.refresh(project)
    logger.info("project_created", project_id=project.id, user_id=user.id)
    from app.project_data import refresh_all_data_files

    await refresh_all_data_files(project, bool(getattr(user, "is_admin", False)))
    return _public(project, CompanyRole.OWNER.value)


@router.get("", response_model=list[ProjectPublic])
async def list_projects(
    status_filter: ProjectStatusLiteral | None = Query(default=None, alias="status"),
    company_id: str | None = Query(default=None),
    user: User = Depends(get_current_user),
):
    """List projects the caller can read, newest-updated first.

    Filters: ?status=active|unfinished|completed|archived and
    ?company_id=<id> (404 if the caller is not a member of that company).
    """
    async with db.async_session_factory() as session:
        stmt = select(Project)
        if getattr(user, "is_admin", False):
            pass  # instance admin sees all
        else:
            company_ids = await accessible_company_ids(session, user.id)
            visible = [Project.owner_user_id == user.id]
            if company_ids:
                visible.append(Project.company_id.in_(company_ids))
            stmt = stmt.where(or_(*visible))
        if company_id:
            if not getattr(user, "is_admin", False):
                await require_company_role(session, company_id, user, CompanyRole.VIEWER)
            stmt = stmt.where(Project.company_id == company_id)
        if status_filter:
            stmt = stmt.where(Project.status == status_filter)
        stmt = stmt.order_by(Project.updated_at.desc(), Project.created_at.desc())
        projects = (await session.execute(stmt)).scalars().all()
        result = [_public(p, await _effective_role(session, p, user) or CompanyRole.VIEWER.value) for p in projects]
    return result


@router.get("/{project_id}", response_model=ProjectPublic)
async def get_project(project_id: str, user: User = Depends(get_current_user)):
    async with db.async_session_factory() as session:
        project, role = await _get_project_for(session, project_id, user, CompanyRole.VIEWER)
        return _public(project, role)


@router.patch("/{project_id}", response_model=ProjectPublic)
async def update_project(project_id: str, project_in: ProjectUpdate, user: User = Depends(get_current_user)):
    """Update a project. Requires project owner / instance admin / company admin+."""
    sent = project_in.model_fields_set
    async with db.async_session_factory() as session:
        project, role = await _get_project_for(session, project_id, user, CompanyRole.ADMIN)
        if "company_id" in sent and project_in.company_id != project.company_id:
            if project_in.company_id:
                await require_company_role(session, project_in.company_id, user, CompanyRole.MEMBER)
            project.company_id = project_in.company_id
        if "name" in sent and project_in.name is not None:
            project.name = project_in.name
        if "description" in sent:
            project.description = project_in.description
        if "status" in sent and project_in.status is not None:
            project.status = project_in.status
        if "folder_path" in sent:
            project.folder_path = _resolve_folder_path(project_in.folder_path, project.name)
        session.add(project)
        await session.commit()
        await session.refresh(project)
        # Role may have changed with a relink/unlink; recompute for response.
        role = await _effective_role(session, project, user) or role
    logger.info("project_updated", project_id=project.id, user_id=user.id)
    from app.project_data import refresh_all_data_files

    await refresh_all_data_files(project, bool(getattr(user, "is_admin", False)))
    return _public(project, role)


@router.post("/{project_id}/data-file")
async def refresh_project_data(project_id: str, user: User = Depends(get_current_user)):
    """Regenerate data/nexus-data.json for this project now.

    Returns the host path written, or written=false when the folder
    is a user-supplied path owned by a non-admin (snapshot writes
    stay inside managed folders for non-admins). No secrets are in
    the file; see docs/PROJECT_DATA_FILE.md.
    """
    async with db.async_session_factory() as session:
        # This writes files to disk (and refreshes every project's
        # data file); a company viewer is read-only and must not
        # trigger it (mega sweep 2026-12-31, cycle F).
        project, _role = await _get_project_for(session, project_id, user, CompanyRole.MEMBER)
    from app.project_data import refresh_all_data_files, refresh_project_data_file

    path = await refresh_project_data_file(
        project, bool(getattr(user, "is_admin", False))
    )
    await refresh_all_data_files()
    return {
        "written": path is not None,
        "path": str(path) if path else None,
        "relative_path": "data/nexus-data.json",
    }


@router.delete("/{project_id}", response_model=ProjectPublic)
async def delete_project(project_id: str, user: User = Depends(get_current_user)):
    """Delete the project row (folder on disk is kept).

    Requires project owner, instance admin, or admin+ of the
    linked company. Returns the deleted project.
    """
    async with db.async_session_factory() as session:
        project, role = await _get_project_for(session, project_id, user, CompanyRole.ADMIN)
        snapshot = _public(project, role)
        result = await session.execute(sql_delete(Project).where(Project.id == project.id))
        if result.rowcount != 1:
            raise NotFoundError("Project not found")
        await session.commit()
    logger.info("project_deleted", project_id=project_id, user_id=user.id)
    return snapshot
