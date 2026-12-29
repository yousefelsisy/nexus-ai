#!/usr/bin/env python3
"""
NEXUS AI Backend Sidecar Entrypoint

This module serves as the entrypoint for the desktop-packaged backend.
It configures the environment, sets up the database and secrets, and starts uvicorn.
"""

import argparse
import os
import secrets
import socket
import sys
import uvicorn
from pathlib import Path


def find_free_port(host: str = "127.0.0.1") -> int:
    """Find a free port on the interface uvicorn will bind."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind((host, 0))
        return s.getsockname()[1]


def preferred_port() -> int:
    """NEXUS_PORT when valid, else the stable default 8000."""
    try:
        port = int(os.environ.get("NEXUS_PORT") or 8000)
    except ValueError:
        return 8000
    return port if 1 <= port <= 65535 else 8000


def generate_secret_key() -> str:
    """Generate a secure secret key for JWT."""
    return secrets.token_urlsafe(32)


def main(argv=None):
    parser = argparse.ArgumentParser(description="NEXUS AI Backend Sidecar")
    parser.add_argument(
        "--check",
        action="store_true",
        help="Print version and exit",
    )
    args = parser.parse_args(argv)

    if args.check:
        # Import here to avoid loading uvicorn/fastapi just for version check
        from app.main import app
        print(f"NEXUS AI Backend {app.version}")
        return 0

    host, port, data_dir = prepare_env()
    print(f"NEXUS_BACKEND_READY host={host} port={port}", flush=True)
    uvicorn.run("app.main:app", host=host, port=port, log_level="info", access_log=False, proxy_headers=False)
    return 0


def prepare_env():
    """Configure env (data dir, DB, secrets, port). Returns (host, port, data_dir)."""
    data_dir_env = os.environ.get("NEXUS_DATA_DIR")
    if data_dir_env:
        data_dir = Path(data_dir_env).expanduser().resolve()
    else:
        data_dir = Path.home() / ".nexus-ai" / "data"

    port = preferred_port()
    host = "0.0.0.0" if os.environ.get("NEXUS_LAN") == "1" else os.environ.get("NEXUS_HOST", "127.0.0.1")

    # Create data directory
    data_dir.mkdir(parents=True, exist_ok=True)

    # Set DATABASE_URL (quote: a '?'/'#' in the data path must not be
    # parsed as URL query/fragment by SQLAlchemy)
    from urllib.parse import quote as _quote

    db_path = data_dir / "nexus.db"
    os.environ["DATABASE_URL"] = f"sqlite+aiosqlite:///{_quote(str(db_path))}"

    # Set NEXUS_SECRET_DIR
    os.environ["NEXUS_SECRET_DIR"] = str(data_dir)

    # Generate and persist SECRET_KEY if not set
    jwt_secret_file = data_dir / "jwt.secret"
    if "SECRET_KEY" not in os.environ:
        if jwt_secret_file.exists():
            with open(jwt_secret_file, "r") as f:
                secret_key = f.read().strip()
        else:
            secret_key = generate_secret_key()
            fd = os.open(jwt_secret_file, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(fd, "w") as f:
                f.write(secret_key)
        os.environ["SECRET_KEY"] = secret_key

    # Stable port for phone pairing; fall back only if taken.
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.bind((host, port))
    except OSError:
        port = find_free_port(host)
    os.environ["NEXUS_PORT"] = str(port)
    print(f"NEXUS backend listening on {host}:{port}", flush=True)

    return host, port, data_dir


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))