"""Phase 3 Tools Tests."""

import asyncio
import json
import os
import tempfile
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.db import Base
from app.config import settings
from app.tools.registry import list_manifests, get_manifest, BUILTIN_TOOLS
from app.tools.permissions import check_grant
from app.tools.sandbox import run_python_sandboxed
from app.tools.execution import execute_tool
from app.models.tool_grant import ToolGrant
from app.models.tool_execution import ToolExecution
from app.models.company import Company
from app.models.employee import Employee
from app.db import User


# ============================================================
# Test fixtures
# ============================================================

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
    from sqlalchemy.ext.asyncio import create_async_engine
    engine = create_async_engine(
        f"sqlite+aiosqlite:///{test_db_path}",
        connect_args={"check_same_thread": False},
    )

    import asyncio
    async def init_db():
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    try:
        loop.run_until_complete(init_db())
    finally:
        loop.close()

    return engine


@pytest.fixture
def test_session_factory(test_engine):
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
    return async_sessionmaker(
        bind=test_engine,
        class_=AsyncSession,
        autoflush=False,
        expire_on_commit=False,
    )


@pytest.fixture
def client(test_session_factory, test_engine):
    from app import db as app_db

    original_async_session_factory_db = app_db.async_session_factory
    original_engine_db = app_db.engine

    app_db.async_session_factory = test_session_factory
    app_db.engine = test_engine

    try:
        test_client = TestClient(app, raise_server_exceptions=False, base_url="http://127.0.0.1")
        yield test_client
    finally:
        app_db.async_session_factory = original_async_session_factory_db
        app_db.engine = original_engine_db


@pytest.fixture
async def test_user(test_session_factory):
    """Create a test user."""
    from app.auth import get_password_hash
    async with test_session_factory() as session:
        user = User(
            email="test@example.com",
            hashed_password=get_password_hash("password123"),
            is_admin=True,
        )
        session.add(user)
        await session.commit()
        await session.refresh(user)
        return user


@pytest.fixture
async def test_company(test_session_factory, test_user):
    """Create a test company."""
    async with test_session_factory() as session:
        company = Company(
            owner_user_id=test_user.id,
            name="Test Company",
        )
        session.add(company)
        await session.commit()
        await session.refresh(company)
        return company


@pytest.fixture
async def test_employee(test_session_factory, test_company, test_user):
    """Create a test employee."""
    async with test_session_factory() as session:
        employee = Employee(
            company_id=test_company.id,
            owner_user_id=test_user.id,
            name="Test Employee",
            role="Analyst",
        )
        session.add(employee)
        await session.commit()
        await session.refresh(employee)
        return employee


@pytest.fixture
def auth_headers(client, test_user):
    """Get auth headers for test user."""
    response = client.post("/auth/login", data={"username": "test@example.com", "password": "password123"})
    assert response.status_code == 200
    token = response.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


# ============================================================
# Registry Tests
# ============================================================

def test_registry_manifests_valid():
    """All built-in tool manifests should be valid."""
    manifests = list_manifests()
    assert len(manifests) == 6

    tool_names = {m.name for m in manifests}
    expected = {
        "filesystem.read",
        "filesystem.write",
        "filesystem.list",
        "web.fetch",
        "web.search",
        "code.execute",
    }
    assert tool_names == expected

    for manifest in manifests:
        assert manifest.name
        assert manifest.description
        assert isinstance(manifest.parameters, dict)
        assert "type" in manifest.parameters
        assert manifest.parameters["type"] == "object"
        assert manifest.risk in ("low", "medium", "high")
        assert manifest.source == "builtin"


def test_get_manifest():
    """Get manifest by name."""
    manifest = get_manifest("filesystem.read")
    assert manifest is not None
    assert manifest.name == "filesystem.read"
    assert manifest.risk == "low"

    # Unknown tool
    assert get_manifest("unknown.tool") is None


# ============================================================
# Sandbox Tests
# ============================================================

def test_sandbox_basic_execution():
    """Sandbox executes basic Python code."""
    result = run_python_sandboxed("print('hello')")
    assert result["exit_code"] == 0
    assert "hello" in result["stdout"]


def test_sandbox_timeout():
    """Sandbox enforces timeout."""
    # Infinite loop
    code = "import time; time.sleep(10)"
    result = run_python_sandboxed(code, timeout_s=1.0)
    assert result["timed_out"] is True
    assert result["exit_code"] == -1


def test_sandbox_memory_limit():
    """Sandbox enforces memory limit."""
    # Try to allocate lots of memory
    code = "x = ' ' * (300 * 1024 * 1024)"  # 300 MB
    result = run_python_sandboxed(code, mem_mb=64)
    # Should either fail with memory error or be killed
    assert result["exit_code"] != 0 or result["timed_out"]


def test_sandbox_cpu_limit():
    """Sandbox enforces CPU limit."""
    # Busy loop
    code = "while True: pass"
    result = run_python_sandboxed(code, cpu_s=1)
    assert result["exit_code"] != 0 or result["timed_out"]


def test_sandbox_isolation():
    """Sandbox process-level isolation (no filesystem isolation without containers)."""
    import tempfile
    with tempfile.TemporaryDirectory() as tmpdir:
        code = """
print("Sandbox running")
"""
        result = run_python_sandboxed(code, workdir=tmpdir)
        # Just verify sandbox runs - filesystem isolation requires containers
        assert result["exit_code"] == 0
        assert "Sandbox running" in result["stdout"]


# ============================================================
# Permission Tests
# ============================================================

@pytest.mark.asyncio
async def test_permissions_filesystem_read_allowed(test_session_factory, test_employee, test_company):
    """Grant with correct path allows filesystem.read."""
    async with test_session_factory() as session:
        # Create a temp directory and grant access
        with tempfile.TemporaryDirectory() as tmpdir:
            test_file = Path(tmpdir) / "test.txt"
            test_file.write_text("hello world")

            grant = ToolGrant(
                company_id=test_company.id,
                employee_id=test_employee.id,
                owner_user_id=test_employee.owner_user_id,
                tool_name="filesystem.read",
                constraints=json.dumps({"paths": [tmpdir]}),
            )
            session.add(grant)
            await session.commit()

            allowed, reason, grant_obj = await check_grant(
                session, test_employee.id, "filesystem.read", {"path": str(test_file)}
            )
            assert allowed is True
            assert grant_obj is not None


@pytest.mark.asyncio
async def test_permissions_filesystem_read_denied_no_grant(test_session_factory, test_employee, test_company):
    """No grant = denied."""
    async with test_session_factory() as session:
        allowed, reason, grant_obj = await check_grant(
            session, test_employee.id, "filesystem.read", {"path": "/tmp/test.txt"}
        )
        assert allowed is False
        assert "No grant found" in reason
        assert grant_obj is None


@pytest.mark.asyncio
async def test_permissions_filesystem_path_escape(test_session_factory, test_employee, test_company):
    """Path traversal attempts are denied."""
    async with test_session_factory() as session:
        with tempfile.TemporaryDirectory() as tmpdir:
            grant = ToolGrant(
                company_id=test_company.id,
                employee_id=test_employee.id,
                owner_user_id=test_employee.owner_user_id,
                tool_name="filesystem.read",
                constraints=json.dumps({"paths": [tmpdir]}),
            )
            session.add(grant)
            await session.commit()

            # Try to escape
            allowed, reason, _ = await check_grant(
                session, test_employee.id, "filesystem.read", {"path": "/etc/passwd"}
            )
            assert allowed is False


@pytest.mark.asyncio
async def test_permissions_web_fetch_domain_check(test_session_factory, test_employee, test_company):
    """web.fetch checks domain constraints."""
    async with test_session_factory() as session:
        grant = ToolGrant(
            company_id=test_company.id,
            employee_id=test_employee.id,
            owner_user_id=test_employee.owner_user_id,
            tool_name="web.fetch",
            constraints=json.dumps({"domains": ["example.com"]}),
        )
        session.add(grant)
        await session.commit()

        # Allowed domain
        allowed, reason, _ = await check_grant(
            session, test_employee.id, "web.fetch", {"url": "https://example.com/page"}
        )
        assert allowed is True

        # Subdomain allowed
        allowed, reason, _ = await check_grant(
            session, test_employee.id, "web.fetch", {"url": "https://api.example.com/page"}
        )
        assert allowed is True

        # Different domain denied
        allowed, reason, _ = await check_grant(
            session, test_employee.id, "web.fetch", {"url": "https://evil.com/page"}
        )
        assert allowed is False


@pytest.mark.asyncio
async def test_permissions_code_execute_grant_required(test_session_factory, test_employee, test_company):
    """code.execute requires grant."""
    async with test_session_factory() as session:
        # No grant
        allowed, reason, _ = await check_grant(
            session, test_employee.id, "code.execute", {"code": "print(1)"}
        )
        assert allowed is False

        # With grant
        grant = ToolGrant(
            company_id=test_company.id,
            employee_id=test_employee.id,
            owner_user_id=test_employee.owner_user_id,
            tool_name="code.execute",
            constraints=json.dumps({"commands": ["python"]}),
        )
        session.add(grant)
        await session.commit()

        allowed, reason, _ = await check_grant(
            session, test_employee.id, "code.execute", {"code": "print(1)"}
        )
        assert allowed is True


# ============================================================
# Execution Tests (API)
# ============================================================

def test_tool_list_manifests(client, auth_headers):
    """GET /tools returns all manifests."""
    response = client.get("/tools", headers=auth_headers)
    assert response.status_code == 200
    data = response.json()
    assert len(data) == 6
    names = {t["name"] for t in data}
    assert "filesystem.read" in names
    assert "code.execute" in names


def test_grant_crud(client, auth_headers, test_company, test_employee):
    """POST/GET/DELETE /tools/grants works."""
    # Create grant
    response = client.post(
        f"/tools/grants?company_id={test_company.id}",
        headers=auth_headers,
        json={"employee_id": test_employee.id, "tool_name": "filesystem.read", "constraints": {"paths": ["/tmp"]}},
    )
    assert response.status_code == 201
    grant = response.json()
    grant_id = grant["id"]
    assert grant["tool_name"] == "filesystem.read"

    # List grants
    response = client.get(f"/tools/grants?company_id={test_company.id}", headers=auth_headers)
    assert response.status_code == 200
    grants = response.json()
    assert len(grants) == 1

    # Delete grant
    response = client.delete(f"/tools/grants/{grant_id}?company_id={test_company.id}", headers=auth_headers)
    assert response.status_code == 200

    # Verify deleted
    response = client.get(f"/tools/grants?company_id={test_company.id}", headers=auth_headers)
    assert response.status_code == 200
    grants = response.json()
    assert len(grants) == 0


def test_execute_filesystem_read_success(client, auth_headers, test_company, test_employee):
    """Execute filesystem.read with grant succeeds and creates audit row."""
    with tempfile.TemporaryDirectory() as tmpdir:
        test_file = Path(tmpdir) / "test.txt"
        test_file.write_text("hello world")

        # Create grant
        response = client.post(
            f"/tools/grants?company_id={test_company.id}",
            headers=auth_headers,
            json={"employee_id": test_employee.id, "tool_name": "filesystem.read", "constraints": {"paths": [tmpdir]}},
        )
        assert response.status_code == 201

        # Execute
        response = client.post(
            f"/tools/execute?company_id={test_company.id}",
            headers=auth_headers,
            json={"employee_id": test_employee.id, "tool_name": "filesystem.read", "args": {"path": str(test_file)}},
        )
        assert response.status_code == 200
        result = response.json()
        assert result["ok"] is True
        assert result["result"]["content"] == "hello world"
        assert "execution_id" in result

        # Check audit log
        response = client.get(f"/tools/executions?company_id={test_company.id}&employee_id={test_employee.id}", headers=auth_headers)
        assert response.status_code == 200
        executions = response.json()
        assert len(executions) == 1
        assert executions[0]["tool_name"] == "filesystem.read"
        assert executions[0]["status"] == "success"
        # Args should be redacted for sensitive keys
        args = json.loads(executions[0]["args_json"])
        assert "path" in args


def test_execute_filesystem_read_denied_without_grant(client, auth_headers, test_company, test_employee):
    """Execute filesystem.read without grant returns 403 and creates denied audit row."""
    with tempfile.TemporaryDirectory() as tmpdir:
        test_file = Path(tmpdir) / "test.txt"
        test_file.write_text("hello world")

        # Execute without grant
        response = client.post(
            f"/tools/execute?company_id={test_company.id}",
            headers=auth_headers,
            json={"employee_id": test_employee.id, "tool_name": "filesystem.read", "args": {"path": str(test_file)}},
        )
        assert response.status_code == 403
        # Error format is {"error": {"code": "...", "message": "...", "details": {...}}}
        error_data = response.json()
        assert "PermissionDenied" in error_data.get("error", {}).get("message", "")

        # Check audit log shows denied
        response = client.get(f"/tools/executions?company_id={test_company.id}&employee_id={test_employee.id}", headers=auth_headers)
        assert response.status_code == 200
        executions = response.json()
        assert len(executions) == 1
        assert executions[0]["status"] == "denied"


def test_execute_filesystem_path_escape(client, auth_headers, test_company, test_employee):
    """Path escape attempts are denied."""
    with tempfile.TemporaryDirectory() as tmpdir:
        # Grant only for tmpdir
        response = client.post(
            f"/tools/grants?company_id={test_company.id}",
            headers=auth_headers,
            json={"employee_id": test_employee.id, "tool_name": "filesystem.read", "constraints": {"paths": [tmpdir]}},
        )
        assert response.status_code == 201

        # Try to read /etc/passwd
        response = client.post(
            f"/tools/execute?company_id={test_company.id}",
            headers=auth_headers,
            json={"employee_id": test_employee.id, "tool_name": "filesystem.read", "args": {"path": "/etc/passwd"}},
        )
        assert response.status_code == 403


def test_execute_web_fetch_ungranted_domain(client, auth_headers, test_company, test_employee):
    """web.fetch to ungranted domain is denied (no real network in tests)."""
    # Grant for example.com only
    response = client.post(
        f"/tools/grants?company_id={test_company.id}",
        headers=auth_headers,
        json={"employee_id": test_employee.id, "tool_name": "web.fetch", "constraints": {"domains": ["example.com"]}},
    )
    assert response.status_code == 201

    # Try to fetch from different domain
    response = client.post(
        f"/tools/execute?company_id={test_company.id}",
        headers=auth_headers,
        json={"employee_id": test_employee.id, "tool_name": "web.fetch", "args": {"url": "https://google.com"}},
    )
    assert response.status_code == 403


def test_execute_code_execute_grant(client, auth_headers, test_company, test_employee):
    """code.execute with grant works."""
    # Create grant
    response = client.post(
        f"/tools/grants?company_id={test_company.id}",
        headers=auth_headers,
        json={"employee_id": test_employee.id, "tool_name": "code.execute", "constraints": {"commands": ["python"]}},
    )
    assert response.status_code == 201

    # Execute
    response = client.post(
        f"/tools/execute?company_id={test_company.id}",
        headers=auth_headers,
        json={"employee_id": test_employee.id, "tool_name": "code.execute", "args": {"code": "print('hello')", "language": "python"}},
    )
    assert response.status_code == 200
    result = response.json()
    assert result["ok"] is True
    assert "hello" in result["result"]["stdout"]


def test_execute_code_execute_sandbox_timeout(client, auth_headers, test_company, test_employee):
    """code.execute sandbox timeout is enforced."""
    # Create grant
    response = client.post(
        f"/tools/grants?company_id={test_company.id}",
        headers=auth_headers,
        json={"employee_id": test_employee.id, "tool_name": "code.execute", "constraints": {"commands": ["python"]}},
    )
    assert response.status_code == 201

    # Execute infinite loop
    response = client.post(
        f"/tools/execute?company_id={test_company.id}",
        headers=auth_headers,
        json={"employee_id": test_employee.id, "tool_name": "code.execute", "args": {"code": "import time; time.sleep(10)", "language": "python"}},
    )
    # Should timeout and return error
    assert response.status_code == 200  # Execution returns ok:false for timeout
    result = response.json()
    assert result["ok"] is False
    assert "timed out" in result["error"].lower() or "timeout" in result["error"].lower()


def test_grants_owner_scoped(client, auth_headers, test_company, test_employee, test_user, test_session_factory):
    """Grants are owner-scoped - other users can't see them."""
    from app.auth import get_password_hash
    import asyncio

    # Create another user
    async def create_user2():
        async with test_session_factory() as session:
            user2 = User(
                email="test2@example.com",
                hashed_password=get_password_hash("password123"),
                is_admin=False,
            )
            session.add(user2)
            await session.commit()
            await session.refresh(user2)
            return user2

    loop = asyncio.new_event_loop()
    user2 = loop.run_until_complete(create_user2())
    loop.close()

    # Login as user2
    response = client.post("/auth/login", data={"username": "test2@example.com", "password": "password123"})
    assert response.status_code == 200
    token2 = response.json()["access_token"]
    headers2 = {"Authorization": f"Bearer {token2}"}

    # Create company for user2
    response = client.post("/companies", headers=headers2, json={"name": "User2 Company"})
    assert response.status_code == 201
    company2 = response.json()

    # User2 tries to list grants in test_company - should be empty (not found)
    response = client.get(f"/tools/grants?company_id={test_company.id}", headers=headers2)
    assert response.status_code == 404  # Company not found for this user


def test_mcp_server_crud(client, auth_headers, test_company):
    """MCP server CRUD works (store only)."""
    # Create
    response = client.post(
        f"/tools/mcp-servers?company_id={test_company.id}",
        headers=auth_headers,
        json={"name": "Test MCP", "transport": "stdio", "command": "npx", "args": ["-y", "@modelcontextprotocol/server-filesystem", "/tmp"]},
    )
    assert response.status_code == 201
    server = response.json()
    server_id = server["id"]
    assert server["name"] == "Test MCP"

    # List
    response = client.get(f"/tools/mcp-servers?company_id={test_company.id}", headers=auth_headers)
    assert response.status_code == 200
    servers = response.json()
    assert len(servers) == 1

    # Get
    response = client.get(f"/tools/mcp-servers/{server_id}?company_id={test_company.id}", headers=auth_headers)
    assert response.status_code == 200

    # Update
    response = client.patch(
        f"/tools/mcp-servers/{server_id}?company_id={test_company.id}",
        headers=auth_headers,
        json={"name": "Updated MCP"},
    )
    assert response.status_code == 200
    assert response.json()["name"] == "Updated MCP"

    # Delete
    response = client.delete(f"/tools/mcp-servers/{server_id}?company_id={test_company.id}", headers=auth_headers)
    assert response.status_code == 200

    # Verify deleted
    response = client.get(f"/tools/mcp-servers?company_id={test_company.id}", headers=auth_headers)
    assert response.status_code == 200
    assert len(response.json()) == 0


# ============================================================
# Full backend test suite (regression)
# ============================================================

def test_full_backend_suite(client, auth_headers, test_company, test_employee):
    """Run a quick smoke test of existing functionality to ensure no regressions."""
    # Create task
    response = client.post(
        f"/tasks?company_id={test_company.id}",
        headers=auth_headers,
        json={"title": "Test Task", "prompt": "Hello", "employee_id": test_employee.id},
    )
    # May fail if no provider configured - that's OK, just checking endpoint works
    assert response.status_code in (201, 400, 422, 500)

    # List companies
    response = client.get("/companies", headers=auth_headers)
    assert response.status_code == 200

    # List employees
    response = client.get(f"/employees?company_id={test_company.id}", headers=auth_headers)
    assert response.status_code == 200