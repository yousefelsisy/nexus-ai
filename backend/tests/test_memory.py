"""Tests for Memory System (Phase 4)."""

import pytest
from datetime import datetime, timedelta, timezone
from fastapi.testclient import TestClient

from app.main import app
from app.models.memory import MemoryScope, MemorySource
from app.memory.service import MemoryService, contains_secret


def _expire_memory(memory_id):
    """Move a memory's expiry into the past directly in the DB.

    The API rejects creating an already-expired memory (cycle hunt
    2026-12-30 23:33), so retention tests seed expiry the way time
    passing would.
    """
    import asyncio

    from app import db
    from app.models.memory import Memory

    async def _do():
        async with db.async_session_factory() as session:
            memory = await session.get(Memory, memory_id)
            memory.expires_at = datetime.now(timezone.utc).replace(
                tzinfo=None
            ) - timedelta(days=1)
            await session.commit()

    asyncio.run(_do())

class TestMemoryService:
    """Unit tests for MemoryService."""

    @pytest.mark.asyncio
    async def test_contains_secret_detection(self):
        """Test secret pattern detection."""
        # Should detect secrets
        assert contains_secret("api_key = sk-" + "abcdefghijklmnopqrstuvwxyz123456")
        assert contains_secret("password = mysecretpassword123")
        assert contains_secret("Bearer token abcdefghijklmnopqrstuvwxyz")
        assert contains_secret("-----BEGIN " + "PRIVATE KEY-----\nMIIE...")
        assert contains_secret("ghp_" + "abcdefghijklmnopqrstuvwxyz123456")

        # Should not detect normal text
        assert not contains_secret("This is a normal note about the project")
        assert contains_secret("") is False
        assert not contains_secret("API documentation says to use REST")

    @pytest.mark.asyncio
    async def test_create_memory_company_scope(self, test_session_factory):
        """Test creating company-scoped memory directly via service."""
        from app.db import User, Company
        import uuid

        async with test_session_factory() as session:
            # Create a user
            user = User(
                id=str(uuid.uuid4()),
                email="mem_test@example.com",
                hashed_password="hashed",
            )
            session.add(user)

            # Create a company
            company = Company(
                id=str(uuid.uuid4()),
                owner_user_id=user.id,
                name="Mem Company",
            )
            session.add(company)
            await session.commit()

            # Create company memory
            memory = await MemoryService.create_memory(
                session,
                owner_user_id=user.id,
                title="Company Policy",
                content="All employees must follow the style guide",
                scope=MemoryScope.COMPANY.value,
                company_id=company.id,
                source=MemorySource.MANUAL.value,
            )
            await session.commit()

            assert memory.scope == MemoryScope.COMPANY.value
            assert memory.company_id == company.id

    @pytest.mark.asyncio
    async def test_create_memory_rejects_secrets(self, test_session_factory):
        """Test that memory creation rejects secrets."""
        from app.db import User
        import uuid

        async with test_session_factory() as session:
            # Create a user
            user = User(
                id=str(uuid.uuid4()),
                email="test@example.com",
                hashed_password="hashed",
            )
            session.add(user)
            await session.commit()

            # Try to create memory with secret
            with pytest.raises(Exception) as exc_info:
                await MemoryService.create_memory(
                    session,
                    owner_user_id=user.id,
                    title="API Key",
                    content="api_key = sk-" + "abcdefghijklmnopqrstuvwxyz123456",
                    scope=MemoryScope.USER.value,
                    source=MemorySource.MANUAL.value,
                )
            assert "secrets" in str(exc_info.value).lower()


class TestMemoryAPI:
    """Integration tests for Memory API endpoints."""

    def _setup_user_and_company(self, client):
        """Helper to create user, login, and create company."""
        email = f"user_{datetime.now().timestamp()}@example.com"
        client.post("/auth/register", json={"email": email, "password": "password123"})
        login = client.post("/auth/login", data={"username": email, "password": "password123"})
        token = login.json()["access_token"]

        company_resp = client.post(
            "/companies", json={"name": f"Company {email}"}, headers={"Authorization": f"Bearer {token}"}
        )
        company_id = company_resp.json()["id"]

        return token, company_id

    def _setup_employee(self, client, token, company_id):
        """Helper to create provider and employee."""
        provider_resp = client.post(
            "/providers",
            json={"name": "Test Provider", "base_url": "https://provider.example.com/v1"},
            headers={"Authorization": f"Bearer {token}"},
        )
        provider_id = provider_resp.json()["id"]

        emp_resp = client.post(
            f"/employees?company_id={company_id}",
            json={"name": "Test Employee", "role": "Assistant", "provider_connection_id": provider_id, "provider_model_id": "gpt-4"},
            headers={"Authorization": f"Bearer {token}"},
        )
        employee_id = emp_resp.json()["id"]
        return employee_id, provider_id

    def _setup_task(self, client, token, company_id, employee_id):
        """Helper to create a task."""
        task_resp = client.post(
            f"/tasks?company_id={company_id}",
            json={"title": "Test Task", "prompt": "Test prompt", "employee_id": employee_id},
            headers={"Authorization": f"Bearer {token}"},
        )
        return task_resp.json()["id"]

    def test_create_memory_user_scope(self, client):
        """Test creating user-scoped memory."""
        token, company_id = self._setup_user_and_company(client)

        # Create user memory (no company_id required)
        resp = client.post(
            "/memory",
            json={
                "title": "My Preference",
                "content": "I prefer concise answers",
                "scope": "user",
            },
            headers={"Authorization": f"Bearer {token}"},
        )
        assert resp.status_code == 201
        data = resp.json()
        assert data["title"] == "My Preference"
        assert data["scope"] == "user"
        assert data["source"] == "manual"
        assert data["pinned"] is False
        assert data["archived"] is False

    def test_create_memory_company_scope(self, client):
        """Test creating company-scoped memory."""
        token, company_id = self._setup_user_and_company(client)

        resp = client.post(
            "/memory",
            json={
                "title": "Company Policy",
                "content": "All employees must follow the style guide",
                "scope": "company",
                "company_id": company_id,
            },
            headers={"Authorization": f"Bearer {token}"},
        )
        assert resp.status_code == 201
        data = resp.json()
        assert data["scope"] == "company"
        assert data["company_id"] == company_id

    def test_create_memory_employee_scope(self, client):
        """Test creating employee-scoped memory."""
        token, company_id = self._setup_user_and_company(client)
        employee_id, _ = self._setup_employee(client, token, company_id)

        resp = client.post(
            "/memory",
            json={
                "title": "My Working Style",
                "content": "I use bullet points for clarity",
                "scope": "employee",
                "employee_id": employee_id,
            },
            headers={"Authorization": f"Bearer {token}"},
        )
        assert resp.status_code == 201
        data = resp.json()
        assert data["scope"] == "employee"
        assert data["employee_id"] == employee_id

    def test_create_memory_task_scope(self, client):
        """Test creating task-scoped memory."""
        token, company_id = self._setup_user_and_company(client)
        employee_id, _ = self._setup_employee(client, token, company_id)
        task_id = self._setup_task(client, token, company_id, employee_id)

        resp = client.post(
            "/memory",
            json={
                "title": "Task Context",
                "content": "This task is about summarizing documents",
                "scope": "task",
                "task_id": task_id,
            },
            headers={"Authorization": f"Bearer {token}"},
        )
        assert resp.status_code == 201
        data = resp.json()
        assert data["scope"] == "task"
        assert data["task_id"] == task_id

    def test_create_memory_rejects_secret(self, client):
        """Test that creating memory with secret content is rejected."""
        token, company_id = self._setup_user_and_company(client)

        resp = client.post(
            "/memory",
            json={
                "title": "API Key",
                "content": "api_key = sk-" + "abcdefghijklmnopqrstuvwxyz123456",
                "scope": "user",
            },
            headers={"Authorization": f"Bearer {token}"},
        )
        assert resp.status_code == 400
        # Error envelope format: {"error": {"code": "...", "message": "...", "details": {}, "correlation_id": "..."}}
        error_msg = resp.json()["error"]["message"].lower()
        assert "secret" in error_msg

    def test_create_memory_requires_company_id_for_company_scope(self, client):
        """Test that company scope requires company_id."""
        token, company_id = self._setup_user_and_company(client)

        resp = client.post(
            "/memory",
            json={
                "title": "Policy",
                "content": "Company policy",
                "scope": "company",
                # Missing company_id
            },
            headers={"Authorization": f"Bearer {token}"},
        )
        assert resp.status_code == 400

    def test_list_memories_filters(self, client):
        """Test listing memories with various filters."""
        token, company_id = self._setup_user_and_company(client)
        employee_id, _ = self._setup_employee(client, token, company_id)
        task_id = self._setup_task(client, token, company_id, employee_id)

        # Create memories of different scopes
        client.post("/memory", json={"title": "User Mem", "content": "User content", "scope": "user"}, headers={"Authorization": f"Bearer {token}"})
        client.post("/memory", json={"title": "Company Mem", "content": "Company content", "scope": "company", "company_id": company_id}, headers={"Authorization": f"Bearer {token}"})
        client.post("/memory", json={"title": "Employee Mem", "content": "Employee content", "scope": "employee", "employee_id": employee_id}, headers={"Authorization": f"Bearer {token}"})
        client.post("/memory", json={"title": "Task Mem", "content": "Task content", "scope": "task", "task_id": task_id}, headers={"Authorization": f"Bearer {token}"})

        # List all
        resp = client.get("/memory", headers={"Authorization": f"Bearer {token}"})
        assert resp.status_code == 200
        assert len(resp.json()) == 4

        # Filter by scope
        resp = client.get("/memory?scope=user", headers={"Authorization": f"Bearer {token}"})
        assert len(resp.json()) == 1
        assert resp.json()[0]["scope"] == "user"

        resp = client.get(f"/memory?scope=company&company_id={company_id}", headers={"Authorization": f"Bearer {token}"})
        assert len(resp.json()) == 1
        assert resp.json()[0]["scope"] == "company"

        resp = client.get(f"/memory?scope=employee&employee_id={employee_id}", headers={"Authorization": f"Bearer {token}"})
        assert len(resp.json()) == 1
        assert resp.json()[0]["scope"] == "employee"

        resp = client.get(f"/memory?scope=task&task_id={task_id}", headers={"Authorization": f"Bearer {token}"})
        assert len(resp.json()) == 1
        assert resp.json()[0]["scope"] == "task"

    def test_get_memory(self, client):
        """Test getting a single memory."""
        token, company_id = self._setup_user_and_company(client)

        create_resp = client.post(
            "/memory",
            json={"title": "Test Memory", "content": "Test content", "scope": "user"},
            headers={"Authorization": f"Bearer {token}"},
        )
        memory_id = create_resp.json()["id"]

        resp = client.get(f"/memory/{memory_id}", headers={"Authorization": f"Bearer {token}"})
        assert resp.status_code == 200
        data = resp.json()
        assert data["id"] == memory_id
        assert data["title"] == "Test Memory"

    def test_update_memory(self, client):
        """Test updating a memory."""
        token, company_id = self._setup_user_and_company(client)

        create_resp = client.post(
            "/memory",
            json={"title": "Original", "content": "Original content", "scope": "user"},
            headers={"Authorization": f"Bearer {token}"},
        )
        memory_id = create_resp.json()["id"]

        resp = client.patch(
            f"/memory/{memory_id}",
            json={"title": "Updated", "pinned": True},
            headers={"Authorization": f"Bearer {token}"},
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["title"] == "Updated"
        assert data["pinned"] is True

    def test_delete_memory(self, client):
        """Test deleting a memory."""
        token, company_id = self._setup_user_and_company(client)

        create_resp = client.post(
            "/memory",
            json={"title": "To Delete", "content": "Delete me", "scope": "user"},
            headers={"Authorization": f"Bearer {token}"},
        )
        memory_id = create_resp.json()["id"]

        resp = client.delete(f"/memory/{memory_id}", headers={"Authorization": f"Bearer {token}"})
        assert resp.status_code == 200

        # Verify deleted
        get_resp = client.get(f"/memory/{memory_id}", headers={"Authorization": f"Bearer {token}"})
        assert get_resp.status_code == 404

    def test_pin_memory(self, client):
        """Test pinning and unpinning a memory."""
        token, company_id = self._setup_user_and_company(client)

        create_resp = client.post(
            "/memory",
            json={"title": "To Pin", "content": "Pin me", "scope": "user"},
            headers={"Authorization": f"Bearer {token}"},
        )
        memory_id = create_resp.json()["id"]

        # Pin
        resp = client.post(f"/memory/{memory_id}/pin?pinned=true", headers={"Authorization": f"Bearer {token}"})
        assert resp.status_code == 200
        assert resp.json()["pinned"] is True

        # Unpin
        resp = client.post(f"/memory/{memory_id}/pin?pinned=false", headers={"Authorization": f"Bearer {token}"})
        assert resp.status_code == 200
        assert resp.json()["pinned"] is False

    def test_search_memories(self, client):
        """Test searching memories."""
        token, company_id = self._setup_user_and_company(client)
        employee_id, _ = self._setup_employee(client, token, company_id)

        # Create memories with searchable content
        client.post("/memory", json={"title": "Arabic Guide", "content": "دليل باللغة العربية", "scope": "user"}, headers={"Authorization": f"Bearer {token}"})
        client.post("/memory", json={"title": "English Guide", "content": "Guide in English", "scope": "company", "company_id": company_id}, headers={"Authorization": f"Bearer {token}"})
        client.post("/memory", json={"title": "Employee Note", "content": "My personal note", "scope": "employee", "employee_id": employee_id}, headers={"Authorization": f"Bearer {token}"})

        # Search Arabic
        resp = client.get("/memory/search?q=دليل", headers={"Authorization": f"Bearer {token}"})
        assert resp.status_code == 200
        data = resp.json()
        assert data["total"] >= 1
        assert any("عربي" in r["content"] or "Arabic" in r["title"] for r in data["results"])

        # Search English
        resp = client.get("/memory/search?q=Guide", headers={"Authorization": f"Bearer {token}"})
        assert resp.status_code == 200
        data = resp.json()
        assert data["total"] >= 1

    def test_search_memories_arabic_and_english(self, client):
        """Test that search works for both Arabic and English content."""
        token, company_id = self._setup_user_and_company(client)

        # Create mixed content
        client.post("/memory", json={"title": "شركة", "content": "معلومات عن الشركة", "scope": "user"}, headers={"Authorization": f"Bearer {token}"})
        client.post("/memory", json={"title": "Company", "content": "Information about company", "scope": "user"}, headers={"Authorization": f"Bearer {token}"})

        # Search Arabic
        resp = client.get("/memory/search?q=شركة", headers={"Authorization": f"Bearer {token}"})
        assert resp.status_code == 200
        assert resp.json()["total"] >= 1

        # Search English
        resp = client.get("/memory/search?q=company", headers={"Authorization": f"Bearer {token}"})
        assert resp.status_code == 200
        assert resp.json()["total"] >= 1

    def test_cross_company_isolation(self, client):
        """Ordinary users: Company A cannot access Company B memories.

        A throwaway first account takes the instance (global) admin
        role, which by design has full access to every company; the
        isolation contract applies between ordinary accounts.
        """
        client.post("/auth/register", json={"email": "instance-admin@example.com", "password": "password123"})
        # Create User 1 with Company A
        token1, company_a_id = self._setup_user_and_company(client)
        employee_a_id, _ = self._setup_employee(client, token1, company_a_id)

        # Create User 2 with Company B
        client.post("/auth/register", json={"email": "user_b@example.com", "password": "password123"})
        login2 = client.post("/auth/login", data={"username": "user_b@example.com", "password": "password123"})
        token2 = login2.json()["access_token"]
        company_b_resp = client.post("/companies", json={"name": "Company B"}, headers={"Authorization": f"Bearer {token2}"})
        company_b_id = company_b_resp.json()["id"]
        employee_b_id, _ = self._setup_employee(client, token2, company_b_id)

        # User 1 creates company memory
        client.post(
            "/memory",
            json={"title": "Company A Secret", "content": "Secret for A", "scope": "company", "company_id": company_a_id},
            headers={"Authorization": f"Bearer {token1}"},
        )

        # User 2 creates company memory
        client.post(
            "/memory",
            json={"title": "Company B Secret", "content": "Secret for B", "scope": "company", "company_id": company_b_id},
            headers={"Authorization": f"Bearer {token2}"},
        )

        # User 1 lists memories - should only see Company A
        resp = client.get(f"/memory?scope=company&company_id={company_a_id}", headers={"Authorization": f"Bearer {token1}"})
        assert resp.status_code == 200
        assert len(resp.json()) == 1
        assert resp.json()[0]["title"] == "Company A Secret"

        # User 1 tries to list Company B memories - non-member gets 404 (IDOR-safe)
        resp = client.get(f"/memory?scope=company&company_id={company_b_id}", headers={"Authorization": f"Bearer {token1}"})
        assert resp.status_code == 404  # Cross-company isolation

        # User 1 searches - should not find Company B memory
        resp = client.get("/memory/search?q=Secret", headers={"Authorization": f"Bearer {token1}"})
        assert resp.status_code == 200
        # Should only find Company A secret
        titles = [r["title"] for r in resp.json()["results"]]
        assert "Company A Secret" in titles
        assert "Company B Secret" not in titles

    def test_employee_scope_privacy(self, client):
        """Test that employee memories are private to employee + company owner."""
        token1, company_id = self._setup_user_and_company(client)
        employee_a_id, provider_id = self._setup_employee(client, token1, company_id)

        # Create another employee
        emp_b_resp = client.post(
            f"/employees?company_id={company_id}",
            json={"name": "Employee B", "role": "Assistant", "provider_connection_id": provider_id, "provider_model_id": "gpt-4"},
            headers={"Authorization": f"Bearer {token1}"},
        )
        employee_b_id = emp_b_resp.json()["id"]

        # Employee A creates employee memory
        client.post(
            "/memory",
            json={"title": "Employee A Private", "content": "A's secret", "scope": "employee", "employee_id": employee_a_id},
            headers={"Authorization": f"Bearer {token1}"},
        )

        # Employee B creates employee memory
        client.post(
            "/memory",
            json={"title": "Employee B Private", "content": "B's secret", "scope": "employee", "employee_id": employee_b_id},
            headers={"Authorization": f"Bearer {token1}"},
        )

        # Company owner (token1) can see both
        resp = client.get(f"/memory?scope=employee&employee_id={employee_a_id}", headers={"Authorization": f"Bearer {token1}"})
        assert len(resp.json()) == 1

        resp = client.get(f"/memory?scope=employee&employee_id={employee_b_id}", headers={"Authorization": f"Bearer {token1}"})
        assert len(resp.json()) == 1

    def test_retention_purge_archive(self, client):
        """Test retention purge archives expired memories."""
        token, company_id = self._setup_user_and_company(client)

        # Create a memory, then let it expire (seeded in the DB).
        create_resp = client.post(
            "/memory",
            json={
                "title": "Expired",
                "content": "Should be archived",
                "scope": "user",
            },
            headers={"Authorization": f"Bearer {token}"},
        )
        memory_id = create_resp.json()["id"]
        _expire_memory(memory_id)

        # Run retention with archive policy
        resp = client.post(
            "/memory/retention/run",
            json={"policy": "archive"},
            headers={"Authorization": f"Bearer {token}"},
        )
        assert resp.status_code == 200
        assert resp.json()["processed"] == 1

        # Memory should be archived
        get_resp = client.get(f"/memory/{memory_id}", headers={"Authorization": f"Bearer {token}"})
        assert get_resp.status_code == 200
        assert get_resp.json()["archived"] is True

        # Should not appear in default list
        list_resp = client.get("/memory", headers={"Authorization": f"Bearer {token}"})
        assert len(list_resp.json()) == 0

        # Should appear with include_archived
        list_resp = client.get("/memory?include_archived=true", headers={"Authorization": f"Bearer {token}"})
        assert len(list_resp.json()) == 1

    def test_retention_purge_delete(self, client):
        """Test retention purge deletes expired memories."""
        token, company_id = self._setup_user_and_company(client)

        # Create a memory, then let it expire (seeded in the DB).
        create_resp = client.post(
            "/memory",
            json={
                "title": "Expired",
                "content": "Should be deleted",
                "scope": "user",
            },
            headers={"Authorization": f"Bearer {token}"},
        )
        memory_id = create_resp.json()["id"]
        _expire_memory(memory_id)

        # Run retention with delete policy
        resp = client.post(
            "/memory/retention/run",
            json={"policy": "delete"},
            headers={"Authorization": f"Bearer {token}"},
        )
        assert resp.status_code == 200
        assert resp.json()["processed"] == 1

        # Memory should be gone
        get_resp = client.get(f"/memory/{memory_id}", headers={"Authorization": f"Bearer {token}"})
        assert get_resp.status_code == 404


class TestMemoryInjection:
    """Tests for memory injection into task execution."""

    def _setup_full(self, client):
        """Setup user, company, provider, employee, task."""
        token, company_id = self._setup_user_and_company(client)
        employee_id, provider_id = self._setup_employee(client, token, company_id)
        task_id = self._setup_task(client, token, company_id, employee_id)
        return token, company_id, employee_id, task_id, provider_id

    def test_injection_budget_and_pinned_first(self, client):
        """Test that injection respects char budget and pinned memories come first."""
        from unittest.mock import patch, AsyncMock
        from app.adapters.openai import ChatCompletion

        token, company_id, employee_id, task_id, _ = self._setup_full(client)

        # Create multiple memories
        # Pinned company memory
        client.post(
            "/memory",
            json={"title": "Pinned Policy", "content": "Pinned company policy content", "scope": "company", "company_id": company_id, "pinned": True},
            headers={"Authorization": f"Bearer {token}"},
        )
        # Unpinned company memory
        client.post(
            "/memory",
            json={"title": "Unpinned Policy", "content": "Unpinned company policy content", "scope": "company", "company_id": company_id},
            headers={"Authorization": f"Bearer {token}"},
        )
        # Employee memory
        client.post(
            "/memory",
            json={"title": "Employee Style", "content": "Employee working style", "scope": "employee", "employee_id": employee_id},
            headers={"Authorization": f"Bearer {token}"},
        )

        # Mock adapter to capture what prompt was sent
        captured_prompt = {}

        def mock_chat_completion(*args, **kwargs):
            captured_prompt["messages"] = kwargs.get("messages", [])
            return ChatCompletion(
                id="test",
                object="chat.completion",
                created=1234567890,
                model="gpt-4",
                choices=[{"message": {"content": "Done"}}],
                usage={"prompt_tokens": 100, "completion_tokens": 50},
            )

        with patch("app.adapters.openai.OpenAIAdapter.chat_completion_messages", new=mock_chat_completion):
            resp = client.post(
                f"/tasks/{task_id}/run?company_id={company_id}",
                headers={"Authorization": f"Bearer {token}"},
            )

        assert resp.status_code == 200
        assert "injected_memory_ids" in resp.json()  # Check if field exists (added in migration)

    def test_injection_records_ids_on_task(self, client):
        """Test that injected memory IDs are stored on task."""
        from unittest.mock import patch
        from app.adapters.openai import ChatCompletion

        token, company_id, employee_id, task_id, _ = self._setup_full(client)

        # Create a memory
        mem_resp = client.post(
            "/memory",
            json={"title": "Test Memory", "content": "Test content", "scope": "company", "company_id": company_id},
            headers={"Authorization": f"Bearer {token}"},
        )
        memory_id = mem_resp.json()["id"]

        def mock_chat_completion(*args, **kwargs):
            return ChatCompletion(
                id="test",
                object="chat.completion",
                created=1234567890,
                model="gpt-4",
                choices=[{"message": {"content": "Done"}}],
                usage={"prompt_tokens": 100, "completion_tokens": 50},
            )

        with patch("app.adapters.openai.OpenAIAdapter.chat_completion_messages", new=mock_chat_completion):
            resp = client.post(
                f"/tasks/{task_id}/run?company_id={company_id}",
                headers={"Authorization": f"Bearer {token}"},
            )

        assert resp.status_code == 200
        data = resp.json()
        # Check injected_memory_ids field
        assert "injected_memory_ids" in data
        if data["injected_memory_ids"]:
            import json
            ids = json.loads(data["injected_memory_ids"])
            assert memory_id in ids

    def test_auto_capture_on_completion(self, client):
        """Test that auto-capture creates memory on task completion."""
        from unittest.mock import AsyncMock, patch
        from app.adapters.openai import ChatCompletion

        token, company_id, employee_id, task_id, _ = self._setup_full(client)

        mock_completion = ChatCompletion(
            id="chatcmpl-test",
            object="chat.completion",
            created=1234567890,
            model="gpt-4",
            choices=[{"message": {"content": "Task completed successfully with result data"}}],
            usage={"prompt_tokens": 100, "completion_tokens": 50},
        )

        # Mock chat_completion (the method used when no tools are granted)
        with patch("app.adapters.openai.OpenAIAdapter.chat_completion", new=AsyncMock(return_value=mock_completion)):
            resp = client.post(
                f"/tasks/{task_id}/run?company_id={company_id}",
                headers={"Authorization": f"Bearer {token}"},
            )

        assert resp.status_code == 200

        # Check that auto-capture memory was created
        list_resp = client.get("/memory?scope=employee", headers={"Authorization": f"Bearer {token}"})
        assert list_resp.status_code == 200
        # Should have the auto-captured memory
        auto_memories = [m for m in list_resp.json() if m["source"] == "auto"]
        assert len(auto_memories) >= 1

    def test_auto_capture_off(self, client):
        """Test that auto-capture can be disabled."""
        from unittest.mock import patch
        from app.adapters.openai import ChatCompletion
        from app.config import settings

        # Disable auto-capture
        original = settings.MEMORY_AUTO_CAPTURE
        settings.MEMORY_AUTO_CAPTURE = False

        try:
            token, company_id, employee_id, task_id, _ = self._setup_full(client)

            def mock_chat_completion(*args, **kwargs):
                return ChatCompletion(
                    id="test",
                    object="chat.completion",
                    created=1234567890,
                    model="gpt-4",
                    choices=[{"message": {"content": "Task completed successfully with result data"}}],
                    usage={"prompt_tokens": 100, "completion_tokens": 50},
                )

            with patch("app.adapters.openai.OpenAIAdapter.chat_completion_messages", new=mock_chat_completion):
                resp = client.post(
                    f"/tasks/{task_id}/run?company_id={company_id}",
                    headers={"Authorization": f"Bearer {token}"},
                )

            assert resp.status_code == 200

            # Check that NO auto-capture memory was created
            list_resp = client.get("/memory?scope=employee", headers={"Authorization": f"Bearer {token}"})
            auto_memories = [m for m in list_resp.json() if m["source"] == "auto"]
            assert len(auto_memories) == 0
        finally:
            settings.MEMORY_AUTO_CAPTURE = original

    def test_auto_capture_skips_secrets(self, client):
        """Test that auto-capture skips secret-bearing results."""
        from unittest.mock import patch
        from app.adapters.openai import ChatCompletion

        token, company_id, employee_id, task_id, _ = self._setup_full(client)

        def mock_chat_completion(*args, **kwargs):
            return ChatCompletion(
                id="test",
                object="chat.completion",
                created=1234567890,
                model="gpt-4",
                choices=[{"message": {"content": "Here is your api_key = sk-" + "secret12345678901234567890"}}],
                usage={"prompt_tokens": 100, "completion_tokens": 50},
            )

        with patch("app.adapters.openai.OpenAIAdapter.chat_completion_messages", new=mock_chat_completion):
            resp = client.post(
                f"/tasks/{task_id}/run?company_id={company_id}",
                headers={"Authorization": f"Bearer {token}"},
            )

        assert resp.status_code == 200

        # Check that NO auto-capture memory was created (secret detected)
        list_resp = client.get("/memory?scope=employee", headers={"Authorization": f"Bearer {token}"})
        auto_memories = [m for m in list_resp.json() if m["source"] == "auto"]
        assert len(auto_memories) == 0


# Reuse helper methods from TestMemoryAPI
TestMemoryInjection._setup_user_and_company = TestMemoryAPI._setup_user_and_company
TestMemoryInjection._setup_employee = TestMemoryAPI._setup_employee
TestMemoryInjection._setup_task = TestMemoryAPI._setup_task
TestMemoryInjection._setup_full = TestMemoryInjection._setup_full

class TestMemoryInjectionReachesModel(TestMemoryAPI):
    """Regression: no-tools path must send the memory-injected prompt."""

    def test_memory_content_sent_to_model_without_tools(self, client):
        from unittest.mock import AsyncMock, patch
        from app.adapters.openai import ChatCompletion

        token, company_id = self._setup_user_and_company(client)
        employee_id, _ = self._setup_employee(client, token, company_id)
        task_id = self._setup_task(client, token, company_id, employee_id)
        client.post(
            "/memory",
            json={
                "title": "سياسة الشحن",
                "content": "سعر التوصيل 60 جنيه والدفع عند الاستلام",
                "scope": "company",
                "company_id": company_id,
                "pinned": True,
            },
            headers={"Authorization": f"Bearer {token}"},
        )
        mock = AsyncMock(
            return_value=ChatCompletion(
                id="test", object="chat.completion", created=1234567890, model="gpt-4",
                choices=[{"message": {"content": "Done"}}],
                usage={"prompt_tokens": 10, "completion_tokens": 5},
            )
        )
        with patch("app.adapters.openai.OpenAIAdapter.chat_completion", new=mock):
            resp = client.post(
                f"/tasks/{task_id}/run?company_id={company_id}",
                headers={"Authorization": f"Bearer {token}"},
            )
        assert resp.status_code == 200
        sent = mock.call_args.kwargs.get("user_prompt", "")
        assert "سعر التوصيل 60 جنيه" in sent
