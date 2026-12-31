"""Update check (GitHub releases), backup, export and import endpoints.

All endpoints require the instance admin: backups contain the whole
database. The update check itself is read-only and silent on failure —
the UI only shows a notification when a newer release exists.
"""
import os
import tempfile
import time
from pathlib import Path

import httpx
from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from fastapi.responses import FileResponse
from starlette.background import BackgroundTask

from app.archived_guard import ARCHIVED_FROZEN_MESSAGE, any_archived_company
from app.auth import get_current_user
from app.db import User
from app.netenv import proxy_kwargs
from app.updates import service
from app.version import APP_VERSION

router = APIRouter(prefix="/updates", tags=["updates"])
_cache: dict = {"at": 0.0, "data": None}
CACHE_SECONDS = 6 * 3600


def _admin(user: User = Depends(get_current_user)) -> User:
    if not getattr(user, "is_admin", False):
        raise HTTPException(403, "Instance admin only")
    return user


async def _refuse_if_archived() -> None:
    """Whole-instance import/restore would rewrite a frozen company,
    so a valid backup is refused while any company is archived.
    Called only AFTER backup validation, so a corrupt file reports
    its own error instead of a misleading archive message."""
    if await any_archived_company():
        raise HTTPException(409, ARCHIVED_FROZEN_MESSAGE)


def _asset(assets, *suffixes):
    for a in assets:
        if a.get("name", "").lower().endswith(suffixes):
            return {"name": a["name"], "url": a.get("browser_download_url"),
                    "size_bytes": a.get("size")}
    return None


@router.get("/check")
async def check_update(user: User = Depends(_admin)):
    base = {"current_version": APP_VERSION, "update_available": False,
            "latest_version": None, "release_url": None, "notes": None,
            "windows": None, "linux_deb": None, "linux_appimage": None,
            "checked": False}
    if os.environ.get("NEXUS_DISABLE_UPDATE_CHECK") == "1":
        return base
    now = time.time()
    if _cache["data"] and now - _cache["at"] < CACHE_SECONDS:
        return _cache["data"]
    repo = os.environ.get("NEXUS_UPDATE_REPO", "yousefelsisy/nexus-ai")
    if repo.count("/") != 1:
        return base
    try:
        async with httpx.AsyncClient(timeout=8, follow_redirects=True, **proxy_kwargs("https://api.github.com")) as c:
            r = await c.get(f"https://api.github.com/repos/{repo}/releases/latest",
                            headers={"Accept": "application/vnd.github+json",
                                     "User-Agent": f"nexus-ai/{APP_VERSION}"})
            r.raise_for_status()
            rel = r.json()
    except Exception:
        return base  # offline / rate-limited: stay silent
    if not isinstance(rel, dict):
        return base
    tag = rel.get("tag_name") if isinstance(rel.get("tag_name"), str) else ""
    assets = rel.get("assets") if isinstance(rel.get("assets"), list) else []
    assets = [a for a in assets if isinstance(a, dict) and isinstance(a.get("name"), str)]
    data = {**base, "checked": True,
            "latest_version": tag.lstrip("vV") or None,
            "update_available": bool(tag) and service.is_newer(tag),
            "release_url": rel.get("html_url") if isinstance(rel.get("html_url"), str) else None,
            "notes": (rel.get("body")[:4000] if isinstance(rel.get("body"), str) else None) or None,
            "windows": _asset(assets, ".exe"),
            "linux_deb": _asset(assets, ".deb"),
            "linux_appimage": _asset(assets, ".appimage")}
    _cache.update(at=now, data=data)
    return data


@router.post("/backup")
async def make_backup(user: User = Depends(_admin)):
    """Automatic local backup before downloading/installing an update."""
    info = service.local_backup(kind="pre-update")
    return {"ok": True, "path": info["path"], "size_bytes": info["size_bytes"],
            "created_at": info["created_at"], "files": len(info["files"])}


@router.get("/backups")
async def list_backups(user: User = Depends(_admin)):
    """Local backups on this device (they may contain the encrypted
    secret store, so they are listed by name only, never downloaded)."""
    return {"backups": service.list_local_backups()}


@router.post("/restore-local")
async def restore_local(body: dict, user: User = Depends(_admin)):
    """Restore a local backup by name. Unlike upload import, this may
    restore the encrypted secret store, because the file already sits
    in this device's backups directory."""
    try:
        path, manifest = service.validate_local_restore(
            str(body.get("name") or "")
        )
    except ValueError as e:
        raise HTTPException(422, str(e)) from e
    await _refuse_if_archived()
    result = service.stage_validated_backup(path, manifest)
    return {"ok": True, "restart_required": True,
            "version": result["manifest"].get("version"),
            "created_at": result["manifest"].get("created_at"),
            "pre_import_backup": result["pre_import_backup"]}


@router.get("/export")
async def export_backup(user: User = Depends(_admin)):
    fd, name = tempfile.mkstemp(suffix=".zip", prefix="nexus-export-")
    os.close(fd)
    dest = Path(name)
    try:
        service.create_backup(dest, include_secrets=False, kind="export")
    except Exception:
        dest.unlink(missing_ok=True)
        raise
    return FileResponse(dest, media_type="application/zip",
                        filename="nexus-ai-backup.zip",
                        background=BackgroundTask(lambda: dest.unlink(missing_ok=True)))


@router.post("/import")
async def import_backup(file: UploadFile = File(...), user: User = Depends(_admin)):
    fd, name = tempfile.mkstemp(suffix=".zip", prefix="nexus-import-")
    path = Path(name)
    try:
        total = 0
        with os.fdopen(fd, "wb") as out:
            while chunk := await file.read(1024 * 1024):
                total += len(chunk)
                if total > service.MAX_IMPORT_BYTES:
                    raise HTTPException(413, "Backup file is too large")
                out.write(chunk)
        try:
            manifest = service.validate_backup(path, allow_secrets=False)
        except ValueError as e:
            raise HTTPException(422, str(e)) from e
        await _refuse_if_archived()
        result = service.stage_validated_backup(path, manifest)
        return {"ok": True, "restart_required": True,
                "version": result["manifest"].get("version"),
                "created_at": result["manifest"].get("created_at"),
                "pre_import_backup": result["pre_import_backup"]}
    finally:
        path.unlink(missing_ok=True)
