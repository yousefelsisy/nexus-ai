"""Encrypted secret store for provider credentials.

Secrets are stored encrypted in a local file using Fernet.
The DB only stores a reference (secret_ref) to the secret.
"""

import os
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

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
    with open(key_file, "wb") as f:
        f.write(key)
    os.chmod(key_file, 0o600)
    return key


_key_cache: Optional[bytes] = None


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


def store_secret(secret_ref: str, secret_value: str) -> None:
    """Store a secret encrypted, keyed by secret_ref."""
    fernet = get_fernet()

    if _get_secret_store_path().exists():
        with open(_get_secret_store_path(), "r") as f:
            try:
                data = json.load(f)
            except json.JSONDecodeError:
                data = {}
    else:
        data = {}

    data[secret_ref] = {
        "encrypted_value": fernet.encrypt(secret_value.encode()).decode(),
        "updated_at": datetime.now(timezone.utc).isoformat(),
    }

    _get_secret_store_path().parent.mkdir(parents=True, exist_ok=True)
    with open(_get_secret_store_path(), "w") as f:
        json.dump(data, f, indent=2)
    os.chmod(_get_secret_store_path(), 0o600)


def retrieve_secret(secret_ref: str) -> Optional[str]:
    """Retrieve a secret by reference."""
    if not _get_secret_store_path().exists():
        return None

    fernet = get_fernet()

    with open(_get_secret_store_path(), "r") as f:
        try:
            data = json.load(f)
        except json.JSONDecodeError:
            return None

    entry = data.get(secret_ref)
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
    if not _get_secret_store_path().exists():
        return False

    with open(_get_secret_store_path(), "r") as f:
        try:
            data = json.load(f)
        except json.JSONDecodeError:
            return False

    if secret_ref not in data:
        return False

    del data[secret_ref]

    with open(_get_secret_store_path(), "w") as f:
        json.dump(data, f, indent=2)

    return True


def secret_exists(secret_ref: str) -> bool:
    """Check if a secret reference exists."""
    if not _get_secret_store_path().exists():
        return False

    with open(_get_secret_store_path(), "r") as f:
        try:
            data = json.load(f)
        except json.JSONDecodeError:
            return False

    return secret_ref in data