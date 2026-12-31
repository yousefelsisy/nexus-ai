"""Update check + backup/export/import for NEXUS AI.

What a backup contains: a consistent SQLite snapshot (users, companies,
employees, projects, tasks, provider connections, office layout and
every other DB-backed setting), the data-dir files (visual memories,
uploads) and the managed project folders. User-supplied project folders
outside the managed root are NOT copied; they are listed in the
manifest as ``external_project_folders`` so the gap is visible, and
browser-local UI preferences (theme/language/sidebar) stay on the
device by design.

Safety rules:
- Exported backups NEVER contain secrets (jwt.secret, secrets.json,
  secret.key, .env). Provider keys live only in the encrypted secret
  store (Fernet; secrets.json + secret.key), so after importing an
  export on a new device the owner re-enters provider keys and logs in
  again with their existing password (password hashes are in the DB;
  refresh tokens are cleared on restore so sessions never carry over).
- A local backup (pre-update / pre-import, under <data>/backups, 0600,
  never offered as a download) also includes the encrypted secret
  store and jwt.secret under ``secrets/`` so a same-machine restore
  keeps provider keys. Because it contains secrets it is refused by
  the upload Import endpoint; it is restored through the admin-only
  local-restore endpoint, which only reads files already in the
  backups directory.
- Import/restore validates the manifest, rejects zip-slip / symlinks
  (and secret entries for uploads), requires the database entry,
  checks SQLite integrity, snapshots current data first, then stages
  the restore to apply on next startup (before tables are used).
  Applying replaces the data/projects trees (stale files from the
  previous install do not survive), preserving the backups directory
  and, when the backup carries no secrets, the existing secret store.
"""
import contextlib
import hashlib
import json
import os
import re
import shutil
import sqlite3
import tempfile
import zipfile
from datetime import UTC, datetime
from pathlib import Path

from app.config import settings
from app.version import APP_VERSION

MAX_IMPORT_BYTES = 500 * 1024 * 1024
MAX_ENTRIES = 20000
MAX_UNCOMPRESSED = 2 * 1024 * 1024 * 1024
SECRET_NAMES = {"jwt.secret", "secrets.json", "secret.key", ".env", ".npmrc"}
SECRET_SUFFIXES = (".key", ".pem")
SECRET_NAME_PATTERNS = (
    re.compile(r"^\.env(\..+)?$"),
    re.compile(r"^id_(rsa|ed25519|ecdsa|dsa)(\..*)?$"),
    re.compile(r"^credentials.*\.json$"),
)
PENDING_NAME = "pending-restore.zip"


def parse_version(v: str) -> tuple[int, ...]:
    parts = re.findall(r"\d+", (v or "").lstrip("vV").split("-")[0])
    return tuple(int(p) for p in parts[:4]) or (0,)


def is_newer(latest: str, current: str = APP_VERSION) -> bool:
    a, b = parse_version(latest), parse_version(current)
    n = max(len(a), len(b))
    return a + (0,) * (n - len(a)) > b + (0,) * (n - len(b))


def data_dir() -> Path:
    env = os.environ.get("NEXUS_DATA_DIR")
    return Path(env).expanduser() if env else Path.home() / ".nexus-ai" / "data"


def secret_dir() -> Path:
    env = os.environ.get("NEXUS_SECRET_DIR")
    return Path(env).expanduser() if env else Path.home() / ".nexus-ai"


def projects_root() -> Path:
    env = os.environ.get("NEXUS_PROJECTS_DIR")
    return Path(env).expanduser() if env else Path.home() / ".nexus-ai" / "projects"


def db_path() -> Path | None:
    url = settings.DATABASE_URL or ""
    m = re.match(r"sqlite(?:\+aiosqlite)?:///(.+)", url)
    if not m or m.group(1) == ":memory:":
        return None
    # The desktop sidecar percent-quotes the path (spaces in
    # "...\NEXUS AI\data" etc.); unquote or the DB silently vanishes
    # from backups on exactly those installs.
    from urllib.parse import unquote

    return Path(unquote(m.group(1))).expanduser()


def _is_secret(p: Path) -> bool:
    name = p.name.lower()
    return (
        name in SECRET_NAMES
        or p.suffix.lower() in SECRET_SUFFIXES
        or any(pat.match(name) for pat in SECRET_NAME_PATTERNS)
    )


def _ro_uri(path: Path) -> str:
    from urllib.parse import quote

    return f"file:{quote(str(path))}?mode=ro"


def _sqlite_snapshot(src: Path, dest: Path) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    s = sqlite3.connect(_ro_uri(src), uri=True)
    d = sqlite3.connect(dest)
    try:
        s.backup(d)
    finally:
        d.close()
        s.close()


def _external_project_folders(snapshot_db: Path) -> list[str]:
    """folder_path values in the snapshot DB outside the managed root."""
    if not snapshot_db.exists():
        return []
    root = projects_root().resolve(strict=False)
    try:
        con = sqlite3.connect(_ro_uri(snapshot_db), uri=True)
        try:
            rows = con.execute("SELECT folder_path FROM projects").fetchall()
        finally:
            con.close()
    except sqlite3.Error:
        return []  # no projects table (very old DB): nothing to list
    external = []
    for (folder,) in rows:
        if not folder:
            continue
        try:
            if Path(folder).expanduser().resolve(strict=False).is_relative_to(root):
                continue
        except (OSError, RuntimeError):
            pass
        external.append(folder)
    return sorted(external)


def create_backup(dest: Path, *, include_secrets: bool, kind: str) -> dict:
    dest.parent.mkdir(parents=True, exist_ok=True)
    files: list[str] = []
    with tempfile.TemporaryDirectory() as td:
        stage = Path(td)
        db = db_path()
        if db and db.exists():
            _sqlite_snapshot(db, stage / "database" / "nexus.db")
            files.append("database/nexus.db")
        dd = data_dir()
        if dd.exists():
            for p in sorted(dd.rglob("*")):
                if not p.is_file() or p.is_symlink():
                    continue
                # A symlinked directory inside the data dir must not
                # pull outside files (e.g. ~/.ssh) into an export.
                if not p.resolve().is_relative_to(dd.resolve()):
                    continue
                rel = p.relative_to(dd)
                if rel.parts[0] in ("backups",) or rel.name in (PENDING_NAME,) or rel.suffix in ("-wal", "-shm"):
                    continue
                if db and p.resolve() == db.resolve():
                    continue
                if p.name.endswith(("-wal", "-shm")):
                    continue
                # Secrets are never copied as data/ entries (the restore
                # path skips secret-named data files); a local backup
                # adds them canonically under secrets/ below, even when
                # the secret dir IS the data dir (desktop layout).
                if _is_secret(p):
                    continue
                arc = Path("data") / rel
                target = stage / arc
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(p, target)
                files.append(arc.as_posix())
        pr = projects_root()
        if pr.exists() and not (dd.exists() and pr.resolve().is_relative_to(dd.resolve())):
            for p in sorted(pr.rglob("*")):
                if (
                    p.is_file()
                    and not p.is_symlink()
                    and not p.name.endswith(("-wal", "-shm"))
                    and not _is_secret(p)
                    and p.resolve().is_relative_to(pr.resolve())
                ):
                    arc = Path("projects") / p.relative_to(pr)
                    target = stage / arc
                    target.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(p, target)
                    files.append(arc.as_posix())
        # Legacy dev layout: visual memories used to live directly
        # under ~/.nexus-ai/visual_memory, outside the data dir, so
        # backups silently missed them. Capture them as
        # data/visual_memory when they are not already covered.
        if not os.environ.get("NEXUS_DATA_DIR"):
            legacy_vm = Path.home() / ".nexus-ai" / "visual_memory"
            if legacy_vm.is_dir() and not (
                dd.exists() and legacy_vm.resolve().is_relative_to(dd.resolve())
            ):
                for p in sorted(legacy_vm.rglob("*")):
                    if (
                        p.is_file()
                        and not p.is_symlink()
                        and not p.name.endswith(("-wal", "-shm"))
                        and not _is_secret(p)
                        and p.resolve().is_relative_to(legacy_vm.resolve())
                    ):
                        arc = Path("data") / "visual_memory" / p.relative_to(legacy_vm)
                        if arc.as_posix() in files:
                            continue
                        target = stage / arc
                        target.parent.mkdir(parents=True, exist_ok=True)
                        shutil.copy2(p, target)
                        files.append(arc.as_posix())
        if include_secrets:
            sd = secret_dir()
            for name in ("secrets.json", "jwt.secret", "secret.key"):
                p = sd / name
                if p.exists():
                    arc = Path("secrets") / name
                    target = stage / arc
                    target.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(p, target)
                    files.append(arc.as_posix())
        manifest = {
            "app": "nexus-ai", "format": 1, "kind": kind,
            "version": APP_VERSION,
            "created_at": datetime.now(UTC).isoformat(),
            "includes_secrets": include_secrets,
            # Project folders the user pointed at outside the managed
            # root are referenced by the DB but not copied into the
            # backup; listing them keeps that gap explicit instead of
            # silently losing track of them on a new device.
            "external_project_folders": _external_project_folders(
                stage / "database" / "nexus.db"
            ),
            # Managed project rows store absolute folder_path values;
            # recording the root lets a restore on another device (or
            # another data dir) rewrite them to the new root.
            "projects_root": str(projects_root()),
            "files": sorted(files),
        }
        (stage / "manifest.json").write_text(json.dumps(manifest, indent=2))
        tmp = dest.with_suffix(".tmp.zip")
        with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
            for p in sorted(stage.rglob("*")):
                if p.is_file() and not p.name.endswith(("-wal", "-shm")):
                    z.write(p, p.relative_to(stage).as_posix())
        os.replace(tmp, dest)
    with contextlib.suppress(OSError):
        os.chmod(dest, 0o600)
    _h = hashlib.sha256()
    with open(dest, "rb") as _f:
        for _chunk in iter(lambda: _f.read(1024 * 1024), b""):
            _h.update(_chunk)
    return {**manifest, "path": str(dest), "size_bytes": dest.stat().st_size,
            "sha256": _h.hexdigest()}


def local_backup(kind: str = "pre-update") -> dict:
    ts = datetime.now(UTC).strftime("%Y%m%d-%H%M%S-%f")
    dest = data_dir() / "backups" / f"nexus-backup-{kind}-{ts}.zip"
    return create_backup(dest, include_secrets=True, kind=kind)


def validate_backup(path: Path, *, allow_secrets: bool = False) -> dict:
    """Validate a backup zip. Uploads (allow_secrets=False) must not
    carry secret entries; only a local backup already sitting in the
    backups directory may be validated with allow_secrets=True."""
    if path.stat().st_size > MAX_IMPORT_BYTES:
        raise ValueError("Backup file is too large")
    try:
        z = zipfile.ZipFile(path)
    except zipfile.BadZipFile as e:
        raise ValueError("Not a valid zip backup") from e
    infos = z.infolist()
    if len(infos) > MAX_ENTRIES or sum(i.file_size for i in infos) > MAX_UNCOMPRESSED:
        raise ValueError("Backup is too large")
    names = []
    if len({i.filename for i in infos}) != len(infos):
        raise ValueError("Backup contains duplicate entries")
    for i in infos:
        name = i.filename
        # Backslashes are separators on Windows: a name like
        # data\..\..\evil must not slip past the POSIX ".." check.
        if name.startswith(("/", "\\")) or "\\" in name or ".." in Path(name).parts:
            raise ValueError(f"Unsafe path in backup: {name}")
        if (i.external_attr >> 16) & 0o170000 == 0o120000:
            raise ValueError("Symlinks are not allowed in backups")
        is_secret_entry = _is_secret(Path(name)) or name.startswith("secrets/")
        if is_secret_entry and not allow_secrets:
            raise ValueError(
                "This backup contains secret files (it is a local backup). "
                "Upload import refuses secrets; restore it from the local "
                "backups list on the device where it was created, or use "
                "Export for a file you can import anywhere."
            )
        if is_secret_entry and not (
            Path(name).name in SECRET_NAMES
            and (name.startswith("secrets/") or Path(name).parent.as_posix() == "data")
        ):
            # Even a local backup may only carry the known secret
            # files, in the canonical secrets/ location (or the legacy
            # data/ root location older desktop backups used).
            raise ValueError(f"Unexpected secret entry in backup: {name}")
        names.append(name)
    if "manifest.json" not in names:
        raise ValueError("Missing manifest.json — not a NEXUS backup")
    if z.getinfo("manifest.json").file_size > 1024 * 1024:
        raise ValueError("Backup manifest is too large")
    try:
        manifest = json.loads(z.read("manifest.json"))
    except Exception as e:
        raise ValueError("Unreadable manifest.json") from e
    if not isinstance(manifest, dict):
        raise ValueError("Unreadable manifest.json")
    if manifest.get("app") != "nexus-ai" or manifest.get("format") != 1:
        raise ValueError("Not a NEXUS AI backup (format 1)")
    if manifest.get("includes_secrets") and not allow_secrets:
        raise ValueError(
            "This backup contains secret files (it is a local backup). "
            "Upload import refuses secrets; restore it from the local "
            "backups list on the device where it was created, or use "
            "Export for a file you can import anywhere."
        )
    listed = manifest.get("files")
    if listed is not None and (
        not isinstance(listed, list)
        or not all(isinstance(item, str) for item in listed)
        or not set(listed).issubset(set(names))
    ):
        raise ValueError("Backup is incomplete: manifest lists missing files")
    if "database/nexus.db" not in names:
        # Without the database a restore would replace files while
        # keeping the old accounts/companies: refuse partial backups.
        raise ValueError("Backup has no database — not a complete NEXUS backup")
    if "database/nexus.db" in names:
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "nexus.db"
            # Stream: the entry may be up to MAX_UNCOMPRESSED, never
            # buffer it whole in memory.
            try:
                with z.open("database/nexus.db") as src, open(p, "wb") as dst:
                    shutil.copyfileobj(src, dst, 1024 * 1024)
            except Exception as e:
                raise ValueError("Backup database entry is unreadable") from e
            try:
                con = sqlite3.connect(_ro_uri(p), uri=True)
                try:
                    row = con.execute("PRAGMA integrity_check").fetchone()
                    ok = row[0] if row else None
                    tables = {r[0] for r in con.execute(
                        "SELECT name FROM sqlite_master WHERE type='table'")}
                finally:
                    con.close()
            except sqlite3.Error as e:
                raise ValueError("Backup database failed integrity check") from e
            if ok != "ok" or "users" not in tables:
                raise ValueError("Backup database failed integrity check")
    return manifest


def _stage(path: Path, manifest: dict) -> dict:
    snapshot = local_backup(kind="pre-import")
    dd = data_dir()
    dd.mkdir(parents=True, exist_ok=True)
    pending = dd / PENDING_NAME
    shutil.copy2(path, pending)
    with contextlib.suppress(OSError):
        os.chmod(pending, 0o600)
    return {"manifest": manifest, "pre_import_backup": snapshot["path"],
            "restart_required": True}


def stage_validated_backup(path: Path, manifest: dict) -> dict:
    """Stage a backup that validate_backup already accepted. Split
    from validation so the router can refuse a valid backup for
    other reasons (archived-company freeze) before anything is
    staged, while a corrupt file reports its own error first."""
    return _stage(path, manifest)


def stage_import(path: Path) -> dict:
    """Stage an UPLOADED backup. Secret entries are refused: an
    uploaded file must never plant a jwt.secret / secret store."""
    return _stage(path, validate_backup(path, allow_secrets=False))


def list_local_backups() -> list[dict]:
    backups = data_dir() / "backups"
    if not backups.is_dir():
        return []
    out = []
    candidates = [p for p in backups.glob("nexus-backup-*.zip") if p.is_file() and not p.is_symlink()]
    # Newest first by mtime: sorting by name groups by backup kind
    # (pre-import vs pre-update) before the timestamp.
    for p in sorted(candidates, key=lambda q: q.stat().st_mtime, reverse=True):
        out.append({"name": p.name, "size_bytes": p.stat().st_size,
                    "created_at": datetime.fromtimestamp(
                        p.stat().st_mtime, UTC).isoformat()})
    return out


def validate_local_restore(name: str) -> tuple[Path, dict]:
    """Resolve + validate a local backup without staging it. Only a
    plain file name inside the backups directory is accepted."""
    if not name or Path(name).name != name or not name.endswith(".zip"):
        raise ValueError("Invalid local backup name")
    path = data_dir() / "backups" / name
    if path.is_symlink() or not path.is_file():
        raise ValueError("Local backup not found")
    return path, validate_backup(path, allow_secrets=True)


def stage_local_restore(name: str) -> dict:
    """Stage a local backup (which may contain the encrypted secret
    store) for restore. This is the same-machine counterpart of
    stage_import, not a way to upload secrets."""
    path, manifest = validate_local_restore(name)
    return _stage(path, manifest)


def _clear_tree(root: Path, keep: set[str]) -> None:
    """Remove everything under root except top-level names in keep.
    Symlinks are unlinked, never followed."""
    if not root.is_dir() or root.is_symlink():
        return
    for child in root.iterdir():
        if child.name in keep:
            continue
        if child.is_dir() and not child.is_symlink():
            shutil.rmtree(child, ignore_errors=True)
        else:
            child.unlink(missing_ok=True)


def apply_pending_restore() -> bool:
    """Apply a staged restore at startup. Returns True if applied.

    The pending file was validated when staged (uploads without
    secrets; local backups with). Re-validating here with
    allow_secrets=True only trusts a file already inside the data
    dir, which an attacker would need local write access to plant.
    """
    pending = data_dir() / PENDING_NAME
    if not pending.exists():
        return False
    try:
        manifest = validate_backup(pending, allow_secrets=True)
    except ValueError:
        pending.rename(pending.with_suffix(".rejected.zip"))
        return False
    with tempfile.TemporaryDirectory() as td:
        with zipfile.ZipFile(pending) as z:
            z.extractall(td)  # validated above: no slip/symlink entries
        stage = Path(td)
        db = db_path()
        src_db = stage / "database" / "nexus.db"
        # Sessions never carry over a restore: refresh tokens from the
        # backed-up install are cleared so everyone logs in again with
        # their password (and, for an export on a new device, the old
        # jwt.secret would not verify them anyway).
        with contextlib.suppress(sqlite3.Error):
            con = sqlite3.connect(src_db)
            try:
                con.execute("DELETE FROM refresh_tokens")
                # Rewrite managed project folder_path values from the
                # backup's projects root to this install's root, so
                # restored projects point at the restored folders.
                old_root = str(manifest.get("projects_root") or "").rstrip("/\\")
                new_root = str(projects_root())
                if old_root and old_root != new_root.rstrip("/\\"):
                    rows = con.execute(
                        "SELECT id, folder_path FROM projects"
                    ).fetchall()
                    for pid, folder in rows:
                        for sep in ("/", "\\"):
                            prefix = old_root + sep
                            if folder == old_root or folder.startswith(prefix):
                                rel = folder[len(old_root):].lstrip("/\\")
                                con.execute(
                                    "UPDATE projects SET folder_path = ? WHERE id = ?",
                                    (str(Path(new_root) / rel) if rel else new_root, pid),
                                )
                                break
                con.commit()
            finally:
                con.close()
        dd = data_dir()
        has_secrets = bool(manifest.get("includes_secrets")) or (
            stage / "secrets"
        ).is_dir()
        # Replace, don't merge: files from the previous install that
        # the restored DB does not reference must not survive. Keep
        # the backups directory (it holds the pre-import snapshot),
        # the pending file itself, the DB when it lives in the data
        # dir (replaced below), and — when this backup carries no
        # secrets — the existing secret store, so importing an export
        # on the same machine keeps provider keys.
        keep = {"backups", PENDING_NAME}
        if db and db.parent.resolve(strict=False) == dd.resolve(strict=False):
            keep.add(db.name)
            keep.add(db.name + "-wal")
            keep.add(db.name + "-shm")
        if not has_secrets:
            keep |= SECRET_NAMES
        dd.mkdir(parents=True, exist_ok=True)
        _clear_tree(dd, keep)
        pr = projects_root()
        # Never clear a projects root that contains the data dir
        # (pathological env layout): the copy below still restores
        # managed project files, stale ones are the lesser evil.
        if not dd.resolve(strict=False).is_relative_to(pr.resolve(strict=False)):
            _clear_tree(pr, set())
        if db and src_db.exists():
            db.parent.mkdir(parents=True, exist_ok=True)
            for suffix in ("-wal", "-shm"):
                Path(str(db) + suffix).unlink(missing_ok=True)
            shutil.copy2(src_db, db)
        for sub, target_root in (("data", dd), ("projects", projects_root())):
            src = stage / sub
            if src.exists():
                for p in src.rglob("*"):
                    if p.is_file() and not _is_secret(p):
                        target = target_root / p.relative_to(src)
                        target.parent.mkdir(parents=True, exist_ok=True)
                        # A pre-existing symlinked dir/file at the
                        # target must not redirect the restore outside
                        # the data/projects root.
                        if target.is_symlink() or not target.resolve().is_relative_to(
                            target_root.resolve()
                        ):
                            continue
                        shutil.copy2(p, target)
        # Secrets from a local backup (canonical secrets/, or the
        # legacy data/ root) go back to the secret dir, 0600.
        sd = secret_dir()
        secret_sources = []
        if (stage / "secrets").is_dir():
            secret_sources += sorted((stage / "secrets").iterdir())
        if (stage / "data").is_dir():
            secret_sources += [
                p for p in sorted((stage / "data").iterdir())
                if p.is_file() and p.name in SECRET_NAMES
            ]
        for p in secret_sources:
            if p.is_file() and p.name in SECRET_NAMES:
                sd.mkdir(parents=True, exist_ok=True)
                target = sd / p.name
                if target.is_symlink():
                    target.unlink()
                shutil.copy2(p, target)
                with contextlib.suppress(OSError):
                    os.chmod(target, 0o600)
    pending.unlink(missing_ok=True)
    return True
