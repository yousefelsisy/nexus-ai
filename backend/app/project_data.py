"""Project data file: a JSON snapshot the owner can return to.

Two files, same shape, no secrets:

1. Per project: ``<project folder>/data/nexus-data.json`` with the
   project, its linked company, employees, departments, tasks and
   memberships. Refreshed when the project is created, updated or
   read, and on demand via ``POST /projects/{id}/data-file``.
2. Whole instance: ``data/nexus-data.json`` in the project files
   (repo root in a source checkout; ``NEXUS_DATA_FILE`` overrides)
   with every project and company. Refreshed on startup and after
   project/company changes. The ``data/`` directory is gitignored,
   so user data never lands in the public repo.

Neither file contains password hashes, refresh tokens, API keys,
provider secret references or employee system prompts. Provider
connections appear as model names only. Writes are atomic (temp
file in the same directory, fsync, replace) with 0600 permissions,
and a failed snapshot never fails the request that triggered it.

Write guard: a non-admin user can store an arbitrary folder_path
string on a project. Writing snapshot files into arbitrary host
paths for them would be a host file-write primitive, so per-project
snapshots are written only into managed folders
(``~/.nexus-ai/projects/...``) or folders of admin-owned projects.
"""

import asyncio
import contextlib
import json
import os
from datetime import UTC, datetime
from pathlib import Path

import structlog
from sqlalchemy import select

from app import db
from app.models.company import Company
from app.models.department import Department
from app.models.employee import Employee
from app.models.membership import CompanyMembership
from app.models.project import Project
from app.models.task import Task

logger = structlog.get_logger()

SNAPSHOT_VERSION = 1
DATA_DIR_NAME = "data"
DATA_FILE_NAME = "nexus-data.json"
_MAX_TASKS = 1000


def _iso(value) -> str | None:
    return value.isoformat() if isinstance(value, datetime) else None


def _project_dict(project: Project) -> dict:
    return {
        "id": project.id,
        "owner_user_id": project.owner_user_id,
        "company_id": project.company_id,
        "name": project.name,
        "description": project.description,
        "status": project.status,
        "folder_path": project.folder_path,
        "created_at": _iso(project.created_at),
        "updated_at": _iso(project.updated_at),
    }


def _company_dict(company: Company) -> dict:
    return {
        "id": company.id,
        "owner_user_id": company.owner_user_id,
        "name": company.name,
        "description": company.description,
        "status": company.status,
        "monthly_budget_usd": company.monthly_budget_usd,
        "current_month_costs_usd": company.current_month_costs_usd,
        "total_costs_usd": company.total_costs_usd,
        "created_at": _iso(company.created_at),
        "updated_at": _iso(company.updated_at),
    }


def _employee_dict(employee: Employee) -> dict:
    # No system_prompt: owners paste keys into prompts, and this file
    # is meant to be safe to keep and share with support.
    return {
        "id": employee.id,
        "company_id": employee.company_id,
        "department_id": employee.department_id,
        "manager_id": employee.manager_id,
        "name": employee.name,
        "role": employee.role,
        "rank": employee.rank,
        "status": employee.status,
        "provider_model_id": employee.provider_model_id,
        "total_costs_usd": employee.total_costs_usd,
        "created_at": _iso(employee.created_at),
        "updated_at": _iso(employee.updated_at),
    }


def _task_dict(task: Task) -> dict:
    return {
        "id": task.id,
        "company_id": task.company_id,
        "employee_id": task.employee_id,
        "title": task.title,
        "prompt": task.prompt,
        "status": task.status,
        "priority": task.priority,
        "result_text": task.result_text,
        "error": task.error,
        "cost_usd": task.cost_usd,
        "created_at": _iso(task.created_at),
        "updated_at": _iso(task.updated_at),
        "finished_at": _iso(task.finished_at),
    }


async def _company_block(session, company: Company) -> dict:
    employees = (
        (await session.execute(select(Employee).where(Employee.company_id == company.id)
                              .order_by(Employee.created_at.asc(), Employee.id.asc())))
        .scalars().all()
    )
    departments = (
        (await session.execute(select(Department).where(Department.company_id == company.id)
                              .order_by(Department.created_at.asc(), Department.id.asc())))
        .scalars().all()
    )
    tasks = (
        (await session.execute(select(Task).where(Task.company_id == company.id)
                              .order_by(Task.created_at.asc(), Task.id.asc())
                              .limit(_MAX_TASKS + 1)))
        .scalars().all()
    )
    memberships = (
        (await session.execute(select(CompanyMembership)
                              .where(CompanyMembership.company_id == company.id)))
        .scalars().all()
    )
    return {
        **_company_dict(company),
        "employees": [_employee_dict(e) for e in employees],
        "departments": [
            {"id": d.id, "name": d.name, "description": getattr(d, "description", None)}
            for d in departments
        ],
        "tasks": [_task_dict(t) for t in tasks[:_MAX_TASKS]],
        "tasks_truncated": len(tasks) > _MAX_TASKS,
        "memberships": [
            {"user_id": m.user_id, "role": m.role} for m in memberships
        ],
    }


def _envelope(kind: str, payload: dict) -> dict:
    return {
        "nexus_data_version": SNAPSHOT_VERSION,
        "kind": kind,
        "generated_at": datetime.now(UTC).isoformat(),
        "contains_secrets": False,
        "note": (
            "Snapshot of NEXUS AI project data. No passwords, tokens or "
            "API keys. Regenerated automatically; edit the app, not "
            "this file. See docs/PROJECT_DATA_FILE.md."
        ),
        **payload,
    }


async def build_project_snapshot(project_id: str) -> dict | None:
    async with db.async_session_factory() as session:
        project = await session.get(Project, project_id)
        if project is None:
            return None
        company_block = None
        if project.company_id:
            company = await session.get(Company, project.company_id)
            if company is not None:
                company_block = await _company_block(session, company)
        return _envelope(
            "project",
            {"project": _project_dict(project), "company": company_block},
        )


async def build_instance_snapshot() -> dict:
    async with db.async_session_factory() as session:
        projects = (
            (await session.execute(select(Project).order_by(
                Project.created_at.asc(), Project.id.asc())))
            .scalars().all()
        )
        companies = (
            (await session.execute(select(Company).order_by(
                Company.created_at.asc(), Company.id.asc())))
            .scalars().all()
        )
        blocks = [await _company_block(session, c) for c in companies]
    return _envelope(
        "instance",
        {
            "projects": [_project_dict(p) for p in projects],
            "companies": blocks,
        },
    )


def write_snapshot_atomic(path: Path, snapshot: dict) -> Path:
    """Atomically write JSON with 0600 permissions."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    data = json.dumps(snapshot, ensure_ascii=False, indent=2) + "\n"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        fh.write(data)
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(tmp, path)
    with contextlib.suppress(OSError):
        os.chmod(path, 0o600)
    return path


def instance_data_path() -> Path | None:
    """data/nexus-data.json in the project files, when locatable.

    NEXUS_DATA_FILE wins. Otherwise a source checkout is recognised
    by a frontend/ + backend/ pair at the cwd or its parent (the
    documented run modes). In the packaged app neither matches and
    only per-project files are written, which is the safe default.
    """
    explicit = os.environ.get("NEXUS_DATA_FILE")
    if explicit:
        return Path(explicit).expanduser()
    if "pytest" in __import__("sys").modules:
        # Tests run from a source checkout with throwaway databases;
        # they must never overwrite the owner's real data file.
        return None
    cwd = Path.cwd()
    for root in (cwd, cwd.parent):
        if (root / "frontend").is_dir() and (root / "backend").is_dir():
            # A temp/test instance launched from the checkout with its
            # database elsewhere must not overwrite the owner's real
            # snapshot with throwaway data. The documented source run
            # keeps its DB inside the checkout (backend/nexus.db); a
            # DB outside it means this process is not that instance.
            # NEXUS_DATA_FILE (above) remains the explicit override.
            if not _database_inside(root):
                return None
            return root / DATA_DIR_NAME / DATA_FILE_NAME
    return None


def _database_inside(root: Path) -> bool:
    import re
    from urllib.parse import unquote

    from app.config import settings

    m = re.match(r"sqlite(?:\+aiosqlite)?:///(.+)", settings.DATABASE_URL or "")
    if not m or m.group(1) == ":memory:":
        return False
    db_file = Path(unquote(m.group(1))).expanduser()
    if not db_file.is_absolute():
        db_file = Path.cwd() / db_file
    try:
        return db_file.resolve(strict=False).is_relative_to(root.resolve(strict=False))
    except (OSError, RuntimeError):
        return False


def _is_managed_folder(folder_path: str) -> bool:
    from app.projects.router import default_projects_root

    try:
        folder = Path(folder_path).expanduser().resolve(strict=False)
        root = default_projects_root().resolve(strict=False)
        return folder == root or root in folder.parents
    except (OSError, RuntimeError):
        return False


async def refresh_project_data_file(project: Project, owner_is_admin: bool) -> Path | None:
    """Best-effort per-project snapshot. None when skipped/failed."""
    try:
        if not owner_is_admin and not _is_managed_folder(project.folder_path):
            return None
        # A user-supplied folder_path is stored only and may not exist
        # yet; never create it as a side effect of a snapshot.
        if not Path(project.folder_path).expanduser().is_dir():
            return None
        snapshot = await build_project_snapshot(project.id)
        if snapshot is None:
            return None
        path = Path(project.folder_path).expanduser() / DATA_DIR_NAME / DATA_FILE_NAME
        return await asyncio.to_thread(write_snapshot_atomic, path, snapshot)
    except Exception:
        logger.warning("project_data_snapshot_failed", project_id=project.id)
        return None


async def refresh_instance_data_file() -> Path | None:
    """Best-effort whole-instance snapshot. None when skipped/failed."""
    try:
        path = instance_data_path()
        if path is None:
            return None
        snapshot = await build_instance_snapshot()
        return await asyncio.to_thread(write_snapshot_atomic, path, snapshot)
    except Exception:
        logger.warning("instance_data_snapshot_failed")
        return None


async def refresh_all_data_files(project: Project | None = None,
                                 owner_is_admin: bool = False) -> None:
    if project is not None:
        await refresh_project_data_file(project, owner_is_admin)
    await refresh_instance_data_file()
