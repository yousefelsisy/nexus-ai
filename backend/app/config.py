import os

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Server settings
    HOST: str = "127.0.0.1"
    # Phase 6 LAN hosting: opt-in only. Default localhost; set LAN_MODE=true
    # AND HOST=0.0.0.0 to serve the local network. Never port-forward to internet.
    LAN_MODE: bool = False
    PORT: int = Field(default=7333, ge=1, le=65535)
    DEBUG: bool = False

    # Database
    DATABASE_URL: str = "sqlite+aiosqlite:///./nexus.db"

    # JWT settings
    # If unset (or left as the old public placeholder), a random secret is
    # generated once and persisted 0600 under ~/.nexus-ai/jwt.secret, so a
    # published default can never be used to forge tokens.
    SECRET_KEY: str = ""
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = Field(default=30, ge=1, le=10080)
    # Refresh-session lifetime is chosen at login/register ("Remember
    # me"): checked keeps the device signed in for
    # REFRESH_TOKEN_EXPIRE_DAYS; unchecked is a short session-only
    # login that expires after SESSION_REFRESH_TOKEN_EXPIRE_HOURS
    # (and, in the web UI, when the browser session ends). Both are
    # absolute caps enforced server-side across refresh rotation.
    REFRESH_TOKEN_EXPIRE_DAYS: int = Field(default=30, ge=1, le=3650)
    SESSION_REFRESH_TOKEN_EXPIRE_HOURS: int = Field(default=12, ge=1, le=8760)

    # Security
    Bcrypt_ROUNDS: int = Field(default=12, ge=4, le=31)

    # Rate limiting: only FAILED attempts count, and a success clears
    # the counter. Login failures are credential guesses, so the cap
    # is tighter; register failures (closed registration / duplicate
    # email) are usually the owner re-submitting on a fresh install,
    # so that cap only bounds probing. Both are per source IP + email
    # over LOCKOUT_DURATION_MINUTES.
    MAX_LOGIN_ATTEMPTS: int = Field(default=10, ge=1, le=1000)
    MAX_REGISTER_ATTEMPTS: int = Field(default=20, ge=1, le=1000)
    LOCKOUT_DURATION_MINUTES: int = Field(default=15, ge=1, le=10080)

    # Registration: the FIRST account may always register (it becomes the
    # instance admin). After that registration is closed unless the owner
    # explicitly sets OPEN_REGISTRATION=true (e.g. temporarily, to let an
    # invited teammate create an account on LAN). Open registration on a
    # LAN-reachable port would let any device create an account, found its
    # own company and reach host-level tools (MCP stdio / code.execute).
    OPEN_REGISTRATION: bool = False

    # Task queue (Phase 2): low default for modest hardware
    TASK_CONCURRENCY: int = Field(default=2, ge=1, le=64)

    # Memory settings (Phase 4)
    MEMORY_INJECTION_ENABLED: bool = True
    MEMORY_INJECTION_CHAR_BUDGET: int = Field(default=4000, ge=0, le=1000000)
    MEMORY_AUTO_CAPTURE: bool = True
    MEMORY_AUTO_CAPTURE_SCOPE: str = "employee"  # "employee" | "task" | "company" | "user"

    @model_validator(mode="after")
    def _ensure_secret_key(self):
        if self.ALGORITHM != "HS256":
            self.ALGORITHM = "HS256"
        if self.SECRET_KEY and self.SECRET_KEY != "change-me-in-production":
            return self
        import secrets as _secrets
        from pathlib import Path

        base = Path(os.environ.get("NEXUS_SECRET_DIR", Path.home() / ".nexus-ai")).expanduser()
        key_file = base / "jwt.secret"
        try:
            if key_file.exists():
                value = key_file.read_text().strip()
                if value:
                    with __import__("contextlib").suppress(OSError):
                        os.chmod(key_file, 0o600)
                    self.SECRET_KEY = value
                    return self
            base.mkdir(parents=True, exist_ok=True)
            value = _secrets.token_urlsafe(48)
            key_file.write_text(value)
            os.chmod(key_file, 0o600)
            self.SECRET_KEY = value
        except OSError:
            # Read-only home etc.: ephemeral secret (tokens reset on restart)
            # is still safer than a known public default.
            self.SECRET_KEY = _secrets.token_urlsafe(48)
        return self

    @property
    def is_development(self) -> bool:
        return self.DEBUG


settings = Settings()
