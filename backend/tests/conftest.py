"""Test configuration for Nexus AI backend tests."""

import asyncio
import os
import tempfile
from typing import AsyncGenerator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.db import Base
from app.main import app


@pytest.fixture
def test_db_path():
    """Create a fresh test database file for each test."""
    fd, db_path = tempfile.mkstemp(suffix=".db")
    os.close(fd)
    yield db_path
    if os.path.exists(db_path):
        os.unlink(db_path)


@pytest.fixture
def test_engine(test_db_path):
    """Create test engine for the test module."""
    engine = create_async_engine(
        f"sqlite+aiosqlite:///{test_db_path}",
        connect_args={"check_same_thread": False},
    )
    # Match production (app/db.py): foreign_keys=ON. Without this, tests
    # passed deletes that 500 in the real app on FK constraint failure.
    from sqlalchemy import event as _event

    @_event.listens_for(engine.sync_engine, "connect")
    def _fk_on(dbapi_conn, _rec):
        cur = dbapi_conn.cursor()
        cur.execute("PRAGMA foreign_keys=ON")
        # Match production (app/db.py) busy_timeout too: concurrent
        # writers must wait for the write lock, not fail instantly
        # with "database is locked".
        cur.execute("PRAGMA busy_timeout=5000")
        cur.close()

    async def init_db():
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    # Create a new event loop for this fixture
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    try:
        loop.run_until_complete(init_db())
    finally:
        loop.close()

    return engine


@pytest.fixture
def test_session_factory(test_engine):
    """Create a session factory bound to the test engine."""
    return async_sessionmaker(
        bind=test_engine,
        class_=AsyncSession,
        autoflush=False,
        expire_on_commit=False,
    )


# This fixture depends on test_engine and test_session_factory to ensure tables are created first
@pytest.fixture
def client(test_session_factory, test_engine):
    """Create test client with patched session factory and engine."""
    from app import db as app_db

    # Store original values
    original_async_session_factory_db = app_db.async_session_factory
    original_engine_db = app_db.engine

    # Apply patches (these affect the module's global variables)
    app_db.async_session_factory = test_session_factory
    app_db.engine = test_engine

    # Registration is always open; the legacy flag is set anyway so
    # tests that flip it cannot leak state into each other.
    from app.config import settings as _settings

    _orig_open_reg = _settings.OPEN_REGISTRATION
    _settings.OPEN_REGISTRATION = True
    # Create the test client
    try:
        test_client = TestClient(app, raise_server_exceptions=False, base_url="http://127.0.0.1")
        yield test_client
    finally:
        # Restore original values
        app_db.async_session_factory = original_async_session_factory_db
        app_db.engine = original_engine_db
        _settings.OPEN_REGISTRATION = _orig_open_reg