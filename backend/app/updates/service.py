"""Update check + backup/export/import for NEXUS AI.

Safety rules:
- Exported backups NEVER contain secrets (jwt.secret, secrets.json, keys).
- A local pre-update backup may include the encrypted secret store so a
  same-machine restore keeps provider keys; it stays on this device (0600)
  and is never offered as a download.
- Import validates the manifest, rejects zip-slip / symlinks / secret
  entries, checks SQLite integrity, snapshots current data first, then
  stages the restore to apply on next startup (before tables are used).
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
SECRET_NAMES = {"jwt.secret", "secrets.json", "secret.key", ".env"}
SECRET_SUFFIXES = (".key", ".pem")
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
    return p.name in SECRET_NAMES or p.suffix in SECRET_SUFFIXES


def _sqlite_snapshot(src: Path, dest: Path) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    s = sqlite3.connect(f"file:{src}?mode=ro", uri=True)
    d = sqlite3.connect(dest)
    try:
        s.backup(d)
    finally:
        d.close()
        s.close()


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
                if _is_secret(p) and not include_secrets:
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
                    and not _is_secret(p)
                    and p.resolve().is_relative_to(pr.resolve())
                ):
                    arc = Path("projects") / p.relative_to(pr)
                    target = stage / arc
                    target.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(p, target)
                    files.append(arc.as_posix())
        if include_secrets:
            sd = secret_dir()
            for name in ("secrets.json", "jwt.secret", "secret.key"):
                p = sd / name
                if p.exists() and f"data/{name}" not in files:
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
            "files": sorted(files),
        }
        (stage / "manifest.json").write_text(json.dumps(manifest, indent=2))
        tmp = dest.with_suffix(".tmp.zip")
        with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
            for p in sorted(stage.rglob("*")):
                if p.is_file():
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


def validate_backup(path: Path) -> dict:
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
        if (
            Path(name).name in SECRET_NAMES
            or Path(name).suffix in SECRET_SUFFIXES
            or name.startswith("secrets/")
        ):
            raise ValueError("Backup contains secret files; import refused")
        names.append(name)
    if "manifest.json" not in names:
        raise ValueError("Missing manifest.json — not a NEXUS backup")
    if z.getinfo("manifest.json").file_size > 1024 * 1024:
        raise ValueError("Backup manifest is too large")
    try:
        manifest = json.loads(z.read("manifest.json"))
    except Exception as e:
        raise ValueError("Unreadable manifest.json") from e
    if manifest.get("app") != "nexus-ai" or manifest.get("format") != 1:
        raise ValueError("Not a NEXUS AI backup (format 1)")
    if "database/nexus.db" in names:
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "nexus.db"
            # Stream: the entry may be up to MAX_UNCOMPRESSED, never
            # buffer it whole in memory.
            with z.open("database/nexus.db") as src, open(p, "wb") as dst:
                shutil.copyfileobj(src, dst, 1024 * 1024)
            con = sqlite3.connect(f"file:{p}?mode=ro", uri=True)
            try:
                ok = con.execute("PRAGMA integrity_check").fetchone()[0]
                tables = {r[0] for r in con.execute(
                    "SELECT name FROM sqlite_master WHERE type='table'")}
            finally:
                con.close()
            if ok != "ok" or "users" not in tables:
                raise ValueError("Backup database failed integrity check")
    return manifest


def stage_import(path: Path) -> dict:
    manifest = validate_backup(path)
    snapshot = local_backup(kind="pre-import")
    dd = data_dir()
    dd.mkdir(parents=True, exist_ok=True)
    pending = dd / PENDING_NAME
    shutil.copy2(path, pending)
    with contextlib.suppress(OSError):
        os.chmod(pending, 0o600)
    return {"manifest": manifest, "pre_import_backup": snapshot["path"],
            "restart_required": True}


def apply_pending_restore() -> bool:
    """Apply a staged restore at startup. Returns True if applied."""
    pending = data_dir() / PENDING_NAME
    if not pending.exists():
        return False
    try:
        validate_backup(pending)
    except ValueError:
        pending.rename(pending.with_suffix(".rejected.zip"))
        return False
    with tempfile.TemporaryDirectory() as td:
        with zipfile.ZipFile(pending) as z:
            z.extractall(td)  # validated above: no slip/symlink/secrets
        stage = Path(td)
        db = db_path()
        src_db = stage / "database" / "nexus.db"
        if db and src_db.exists():
            db.parent.mkdir(parents=True, exist_ok=True)
            for suffix in ("-wal", "-shm"):
                Path(str(db) + suffix).unlink(missing_ok=True)
            shutil.copy2(src_db, db)
        dd = data_dir()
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
    pending.unlink(missing_ok=True)
    return True
