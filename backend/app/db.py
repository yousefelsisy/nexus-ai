import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String, func
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.base import Base
from app.config import settings


def get_engine() -> AsyncEngine:
    # Pool: the SQLAlchemy default (5 + 10 overflow, 30s wait) was the
    # stuck-pages bug. Each page load opens several sessions, office /
    # sync SSE poll in the background, and every extra device adds
    # more; once 15 connections were checked out, requests queued for
    # up to 30s and pages showed data, then nothing. SQLite in WAL
    # mode handles many readers fine, so size for a household of
    # devices and fail fast (10s) instead of hanging.
    pool_kwargs = (
        {"pool_size": 20, "max_overflow": 20, "pool_timeout": 10, "pool_pre_ping": True}
        if "sqlite" in settings.DATABASE_URL and ":memory:" not in settings.DATABASE_URL
        else {}
    )
    eng = create_async_engine(
        settings.DATABASE_URL,
        echo=settings.DEBUG,
        connect_args={"check_same_thread": False} if "sqlite" in settings.DATABASE_URL else {},
        **pool_kwargs,
    )
    if "sqlite" in settings.DATABASE_URL:
        from sqlalchemy import event as _event

        @_event.listens_for(eng.sync_engine, "connect")
        def _sqlite_pragmas(dbapi_conn, _rec):
            cur = dbapi_conn.cursor()
            cur.execute("PRAGMA foreign_keys=ON")
            cur.execute("PRAGMA journal_mode=WAL")
            cur.execute("PRAGMA busy_timeout=5000")
            cur.execute("PRAGMA synchronous=NORMAL")
            cur.close()

    return eng


engine = get_engine()

async_session_factory = async_sessionmaker(
    bind=engine,
    class_=AsyncSession,
    autoflush=False,
    expire_on_commit=False,
)


async def get_db() -> AsyncSession:
    async with async_session_factory() as session:
        yield session


def sync_missing_columns(sync_conn) -> list:
    """Add model columns missing from existing tables (SQLite upgrade path).

    create_all() creates new tables but never adds columns to old ones, so an
    upgraded app on an old database 500s (e.g. employees.department_id).
    This runs at startup in dev and in the packaged desktop sidecar alike.
    Returns list of "table.column" added.
    """
    from sqlalchemy import inspect, text

    added = []
    insp = inspect(sync_conn)
    existing_tables = set(insp.get_table_names())
    # tables.values(), not sorted_tables: FK cycles in the schema
    # (task<->approval) make sorted_tables warn; column sync does
    # not care about table order.
    for table in Base.metadata.tables.values():
        if table.name not in existing_tables:
            continue
        existing_cols = {c["name"] for c in insp.get_columns(table.name)}
        for col in table.columns:
            if col.name in existing_cols:
                continue
            col_type = col.type.compile(dialect=sync_conn.dialect)
            ddl = f'ALTER TABLE "{table.name}" ADD COLUMN "{col.name}" {col_type}'
            default = col.default.arg if col.default is not None else None
            if isinstance(default, bool):
                ddl += f" DEFAULT {1 if default else 0}"
            elif isinstance(default, (int, float)):
                ddl += f" DEFAULT {default}"
            elif isinstance(default, str):
                ddl += " DEFAULT '" + default.replace("'", "''") + "'"
            sync_conn.execute(text(ddl))
            added.append(f"{table.name}.{col.name}")
    return added


def sync_tool_grant_unique_index(sync_conn) -> bool:
    """Add the tool-grant unique index to pre-existing databases.

    create_all() only builds it for fresh databases. On an old one,
    concurrent duplicate grant creates could insert twin rows, after
    which every later create/execute for that employee+tool 500'd.
    Returns False (leaving the table as-is; check_grant tolerates
    duplicates) when existing duplicate rows block the index.
    """
    from sqlalchemy import text

    try:
        sync_conn.execute(
            text(
                "CREATE UNIQUE INDEX IF NOT EXISTS "
                "uq_tool_grants_employee_tool_company "
                "ON tool_grants (employee_id, tool_name, company_id)"
            )
        )
    except Exception:
        return False
    return True


def sync_skill_unique_index(sync_conn) -> bool:
    """Add the skill (company_id, name) unique index to old databases.

    Same story as tool grants: concurrent duplicate skill creates
    could insert twin rows (7 of 8 racers won in the 2026-12-31
    mega sweep), after which scalar_one_or_none lookups 500'd.
    Returns False when existing duplicates block the index; the
    create paths then tolerate duplicates instead of crashing.
    Builtin skills have company_id NULL, which SQLite treats as
    distinct, so they never collide with company skills.
    """
    from sqlalchemy import text

    try:
        sync_conn.execute(
            text(
                "CREATE UNIQUE INDEX IF NOT EXISTS "
                "uq_skills_company_name "
                "ON skills (company_id, name)"
            )
        )
    except Exception:
        return False
    return True


class User(Base):
    __tablename__ = "users"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    email: Mapped[str] = mapped_column(String(255), unique=True, nullable=False, index=True)
    hashed_password: Mapped[str] = mapped_column(String(255), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    is_admin: Mapped[bool] = mapped_column(Boolean, default=False)
    # Per-account Getting Started state (app/account_state.py).
    # NULL status = account predates this feature (or was restored
    # from an old backup): treated as already onboarded, never
    # re-shown the wizard. Registration explicitly stamps
    # "pending" + a path: "returning_choice" only for the very
    # first account on the install (it may be a reinstall/restore),
    # "new" for every later account (guided setup, no restore
    # branch). Old databases gain the columns via
    # sync_missing_columns at startup (and alembic 20261227_0017);
    # existing rows stay NULL, which is exactly the legacy signal.
    onboarding_status: Mapped[str | None] = mapped_column(String(20), nullable=True)
    onboarding_path: Mapped[str | None] = mapped_column(String(20), nullable=True)
    onboarding_step: Mapped[int | None] = mapped_column(Integer, nullable=True)
    onboarding_used_before: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    onboarding_completed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), onupdate=func.now())


class RefreshToken(Base):
    __tablename__ = "refresh_tokens"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id"), nullable=False, index=True)
    token_hash: Mapped[str] = mapped_column(String(255), nullable=False, unique=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    is_revoked: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    # Device-session metadata (LAN devices list). Nullable: rows created
    # before these columns existed simply have no metadata. Old
    # databases gain the columns via sync_missing_columns at startup
    # (and alembic 20261226_0012).
    ip_address: Mapped[str | None] = mapped_column(String(64), nullable=True)
    user_agent: Mapped[str | None] = mapped_column(String(512), nullable=True)
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    # Set only by an explicit disconnect (or token-theft mass revoke),
    # never by refresh rotation: get_current_user rejects access tokens
    # whose sid row carries this stamp, so disconnect is immediate.
    disconnected_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    # "Remember me" choice made at login/register: True = long refresh
    # session, False = short session-only login. Nullable with no
    # default so pre-existing rows stay NULL (= legacy long session);
    # rotation preserves the choice, so a short session can never be
    # extended into a long one by refreshing. Old databases gain the
    # column via sync_missing_columns (and alembic 20261226_0013).
    remember_me: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    # Optional label an app client sends at login/register/pairing
    # (e.g. the phone's name). Shown in the devices list instead of
    # OS/browser. Display only, never trusted for authorization.
    # Old databases gain it via sync_missing_columns at startup.
    device_name: Mapped[str | None] = mapped_column(String(80), nullable=True)
    # Session family: rotation mints a new row id (new sid), so the
    # rows of one login session share this id (= the first row's id;
    # NULL on legacy/first rows means "own id"). Logout presenting a
    # rotated-out refresh token must still kill the whole session,
    # successor included (mega sweep 2026-12-31, backend cycle D).
    # Old databases gain the column via sync_missing_columns.
    family_id: Mapped[str | None] = mapped_column(String(36), nullable=True, index=True)

    user = relationship("User", backref="refresh_tokens")


# Import other models to register them with Base for migrations
from app.features7.models import Meeting, Notification, PushSubscription, Simulation, VisualMemory, WorkSchedule
from app.models.approval_request import ApprovalRequest, ApprovalStatus, ApprovalType
from app.models.company import Company, CompanyStatus
from app.models.employee import Employee, EmployeeStatus
from app.models.mcp_server import McpServer
from app.models.membership import CompanyInvite, CompanyMembership, CompanyRole, MembershipEvent
from app.models.memory import Memory, MemoryScope, MemorySource
from app.models.office_layout import OfficeLayout
from app.models.project import Project, ProjectStatus
from app.models.provider_connection import ProviderConnection, ProviderConnectionStatus
from app.models.sync_tombstone import SyncTombstone
from app.models.task import Task, TaskStatus
from app.models.tool_execution import ToolExecution
from app.models.tool_grant import ToolGrant

__all__ = [
    "ApprovalRequest",
    "ApprovalStatus",
    "ApprovalType",
    "Base",
    "Company",
    "CompanyInvite",
    "CompanyMembership",
    "CompanyRole",
    "CompanyStatus",
    "Employee",
    "EmployeeStatus",
    "McpServer",
    "Meeting",
    "MembershipEvent",
    "Memory",
    "MemoryScope",
    "MemorySource",
    "Notification",
    "OfficeLayout",
    "Project",
    "ProjectStatus",
    "ProviderConnection",
    "ProviderConnectionStatus",
    "PushSubscription",
    "RefreshToken",
    "Simulation",
    "SyncTombstone",
    "Task",
    "TaskStatus",
    "ToolExecution",
    "ToolGrant",
    "User",
    "VisualMemory",
    "WorkSchedule",
    "async_session_factory",
    "engine",
    "get_db",
]
