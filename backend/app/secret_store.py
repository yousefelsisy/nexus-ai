"""Encrypted secret store for provider credentials.

Secrets are stored encrypted in a local file using Fernet.
The DB only stores a reference (secret_ref) to the secret.
"""

import contextlib
import json
import os
import threading
from datetime import UTC, datetime
from pathlib import Path

from cryptography.fernet import Fernet


def _get_secret_dir() -> Path:
    """Get the secret directory from env or default to ~/.nexus-ai"""
    env_dir = os.environ.get("NEXUS_SECRET_DIR")
    if env_dir:
        return Path(env_dir).expanduser().resolve()
    return Path.home() / ".nexus-ai"


def _get_secret_store_path() -> Path:
    """Get the secrets.json path."""
    return _get_secret_dir() / "secrets.json"


def _get_secret_key_file() -> Path:
    """Get the secret.key path."""
    return _get_secret_dir() / "secret.key"


def _get_or_create_key() -> bytes:
    """Get or create the encryption key."""
    key_file = _get_secret_key_file()
    if key_file.exists():
        with open(key_file, "rb") as f:
            return f.read()

    key = Fernet.generate_key()
    key_file.parent.mkdir(parents=True, exist_ok=True)
    with contextlib.suppress(OSError):
        os.chmod(key_file.parent, 0o700)
    try:
        fd = os.open(key_file, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        with open(key_file, "rb") as f:
            return f.read()
    with os.fdopen(fd, "wb") as f:
        f.write(key)
    return key


_key_cache: bytes | None = None


def _get_encryption_key() -> bytes:
    global _key_cache
    if _key_cache is None:
        _key_cache = _get_or_create_key()
    return _key_cache


def reset_key_cache() -> None:
    """Reset the key cache for testing purposes."""
    global _key_cache
    _key_cache = None


def get_fernet() -> Fernet:
    return Fernet(_get_encryption_key())


_lock = threading.Lock()


def _write_store(data: dict) -> None:
    path = _get_secret_store_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    with contextlib.suppress(OSError):
        os.chmod(path.parent, 0o700)
    tmp = path.with_suffix(".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        json.dump(data, f, indent=2)
    os.replace(tmp, path)


def store_secret(secret_ref: str, secret_value: str) -> None:
    """Store a secret encrypted, keyed by secret_ref."""
    with _lock:
        _store_secret_locked(secret_ref, secret_value)


def _store_secret_locked(secret_ref: str, secret_value: str) -> None:
    fernet = get_fernet()

    if _get_secret_store_path().exists():
        with open(_get_secret_store_path()) as f:
            try:
                data = json.load(f)
            except json.JSONDecodeError as exc:
                # Never silently wipe every other stored secret by
                # treating a corrupt store as empty.
                raise ValueError("Secret store is corrupt; refusing to overwrite it") from exc
        if not isinstance(data, dict):
            raise ValueError("Secret store is corrupt; refusing to overwrite it")
    else:
        data = {}

    data[secret_ref] = {
        "encrypted_value": fernet.encrypt(secret_value.encode()).decode(),
        "updated_at": datetime.now(UTC).isoformat(),
    }

    _write_store(data)


def retrieve_secret(secret_ref: str) -> str | None:
    """Retrieve a secret by reference."""
    if not _get_secret_store_path().exists():
        return None

    fernet = get_fernet()

    with open(_get_secret_store_path()) as f:
        try:
            data = json.load(f)
        except json.JSONDecodeError:
            return None

    if not isinstance(data, dict):
        return None
    entry = data.get(secret_ref)
    if not isinstance(entry, dict):
        return None
    if not entry:
        return None

    encrypted_value = entry.get("encrypted_value")
    if not encrypted_value:
        return None

    try:
        decrypted = fernet.decrypt(encrypted_value.encode())
        return decrypted.decode()
    except Exception:
        return None


def delete_secret(secret_ref: str) -> bool:
    """Delete a secret by reference."""
    with _lock:
        return _delete_secret_locked(secret_ref)


def _delete_secret_locked(secret_ref: str) -> bool:
    if not _get_secret_store_path().exists():
        return False

    with open(_get_secret_store_path()) as f:
        try:
            data = json.load(f)
        except json.JSONDecodeError:
            return False

    if not isinstance(data, dict) or secret_ref not in data:
        return False

    del data[secret_ref]

    _write_store(data)
    return True


def secret_exists(secret_ref: str) -> bool:
    """Check if a secret reference exists."""
    if not _get_secret_store_path().exists():
        return False

    with open(_get_secret_store_path()) as f:
        try:
            data = json.load(f)
        except json.JSONDecodeError:
            return False

    return isinstance(data, dict) and secret_ref in data
