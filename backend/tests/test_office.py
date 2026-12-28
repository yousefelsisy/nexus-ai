"""Tests for Office API (Phase 5)."""

import asyncio
import json
import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.models.employee import Employee, EmployeeStatus
from app.models.task import Task, TaskStatus
from app.models.company import Company
from app.models.provider_connection import ProviderConnection
from app import db
from app.office.layout import get_default_starter_layout, validate_layout_json


class TestOfficeLayout:
    """Tests for office layout management."""

    def _setup_user_and_company(self, client):
        """Helper to create user, login, and create company."""
        import time
        email = f"user_{time.time()}@example.com"
        client.post("/auth/register", json={"email": email, "password": "password123"})
        login = client.post("/auth/login", data={"username": email, "password": "password123"})
        token = login.json()["access_token"]

        company_resp = client.post(
            "/companies", json={"name": f"Company {email}"}, headers={"Authorization": f"Bearer {token}"}
        )
        company_id = company_resp.json()["id"]

        return token, company_id

    def _setup_provider(self, client, token):
        """Helper to create a provider connection."""
        provider_resp = client.post(
            "/providers",
            json={"name": "Test Provider", "base_url": "https://provider.example.com/v1"},
            headers={"Authorization": f"Bearer {token}"},
        )
        return provider_resp.json()["id"]

    def _setup_employee(self, client, token, company_id, provider_id):
        """Helper to create an employee."""
        emp_resp = client.post(
            f"/employees?company_id={company_id}",
            json={"name": "Test Employee", "role": "Assistant", "provider_connection_id": provider_id, "provider_model_id": "gpt-4"},
            headers={"Authorization": f"Bearer {token}"},
        )
        return emp_resp.json()["id"]

    def test_get_office_layout_auto_creates_starter(self, client):
        """Test that GET /office/{company_id} auto-creates starter layout if none exists."""
        token, company_id = self._setup_user_and_company(client)

        resp = client.get(f"/office/{company_id}", headers={"Authorization": f"Bearer {token}"})
        assert resp.status_code == 200
        data = resp.json()
        assert data["company_id"] == company_id
        assert data["version"] == 1
        assert data["schema_version"] == 3
        layout = json.loads(data["layout"])
        assert layout["schema_version"] == 3
        assert len(layout["rooms"]) == 1
        assert len(layout["desks"]) == 7
        assert layout["zones"] == []  # clean office: no built-in decor/zones
        assert layout["decor"] == []
        assert layout["office_size"] == {"width": 32, "depth": 20}

    def test_put_layout_save_persist_version_increment(self, client):
        """Test PUT /office/{company_id} saves layout, persists, and increments version."""
        token, company_id = self._setup_user_and_company(client)

        # Get initial layout
        get_resp = client.get(f"/office/{company_id}", headers={"Authorization": f"Bearer {token}"})
        initial_version = get_resp.json()["version"]
        initial_layout = get_resp.json()["layout"]

        # Modify layout (add a room)
        layout_data = json.loads(initial_layout)
        layout_data["rooms"].append({
            "id": "room_new",
            "name": "New Room",
            "x": 10,
            "y": 10,
            "w": 10,
            "h": 10,
            "color": "#ff0000"
        })
        new_layout_json = json.dumps(layout_data)

        # Update with correct version
        put_resp = client.put(
            f"/office/{company_id}",
            json={"layout": new_layout_json, "version": initial_version},
            headers={"Authorization": f"Bearer {token}"},
        )
        assert put_resp.status_code == 200
        data = put_resp.json()
        assert data["version"] == initial_version + 1
        assert data["schema_version"] == 3

        # Verify persisted
        get_resp2 = client.get(f"/office/{company_id}", headers={"Authorization": f"Bearer {token}"})
        assert get_resp2.json()["version"] == initial_version + 1
        layout2 = json.loads(get_resp2.json()["layout"])
        assert len(layout2["rooms"]) == 2

    def test_put_layout_stale_version_returns_409(self, client):
        """Test PUT with stale version returns 409 Conflict."""
        token, company_id = self._setup_user_and_company(client)

        # Get initial layout
        get_resp = client.get(f"/office/{company_id}", headers={"Authorization": f"Bearer {token}"})
        initial_version = get_resp.json()["version"]
        initial_layout = get_resp.json()["layout"]

        # Modify layout
        layout_data = json.loads(initial_layout)
        layout_data["rooms"].append({
            "id": "room_new",
            "name": "New Room",
            "x": 10,
            "y": 10,
            "w": 10,
            "h": 10,
        })
        new_layout_json = json.dumps(layout_data)

        # First update succeeds
        put_resp1 = client.put(
            f"/office/{company_id}",
            json={"layout": new_layout_json, "version": initial_version},
            headers={"Authorization": f"Bearer {token}"},
        )
        assert put_resp1.status_code == 200

        # Second update with stale version fails
        put_resp2 = client.put(
            f"/office/{company_id}",
            json={"layout": new_layout_json, "version": initial_version},
            headers={"Authorization": f"Bearer {token}"},
        )
        assert put_resp2.status_code == 409
        assert "version conflict" in put_resp2.json()["error"]["message"].lower()

    def test_put_invalid_layout_duplicate_desk_ids_returns_422(self, client):
        """Test PUT with duplicate desk IDs returns 422."""
        token, company_id = self._setup_user_and_company(client)

        get_resp = client.get(f"/office/{company_id}", headers={"Authorization": f"Bearer {token}"})
        version = get_resp.json()["version"]
        layout_data = json.loads(get_resp.json()["layout"])

        # Add duplicate desk ID
        layout_data["desks"].append({
            "id": "desk_1",  # Duplicate!
            "label": "Duplicate Desk",
            "x": 5,
            "y": 5,
            "w": 4,
            "h": 3,
        })
        new_layout_json = json.dumps(layout_data)

        put_resp = client.put(
            f"/office/{company_id}",
            json={"layout": new_layout_json, "version": version},
            headers={"Authorization": f"Bearer {token}"},
        )
        assert put_resp.status_code == 422
        assert "duplicate" in put_resp.json()["error"]["message"].lower()

    def test_put_invalid_layout_negative_coords_returns_422(self, client):
        """Test PUT with negative coordinates returns 422."""
        token, company_id = self._setup_user_and_company(client)

        get_resp = client.get(f"/office/{company_id}", headers={"Authorization": f"Bearer {token}"})
        version = get_resp.json()["version"]
        layout_data = json.loads(get_resp.json()["layout"])

        # Add room with negative x
        layout_data["rooms"].append({
            "id": "room_bad",
            "name": "Bad Room",
            "x": -5,  # Negative!
            "y": 0,
            "w": 10,
            "h": 10,
        })
        new_layout_json = json.dumps(layout_data)

        put_resp = client.put(
            f"/office/{company_id}",
            json={"layout": new_layout_json, "version": version},
            headers={"Authorization": f"Bearer {token}"},
        )
        assert put_resp.status_code == 422
        assert "must be >=" in put_resp.json()["error"]["message"].lower() or "negative" in put_resp.json()["error"]["message"].lower()

    def test_put_invalid_layout_employee_from_other_company_returns_422(self, client):
        """Test PUT assigning employee from different company returns 422."""
        # Create user 1 with company A
        token1, company_a_id = self._setup_user_and_company(client)
        provider_a = self._setup_provider(client, token1)
        emp_a_id = self._setup_employee(client, token1, company_a_id, provider_a)

        # Create user 2 with company B
        token2, company_b_id = self._setup_user_and_company(client)
        provider_b = self._setup_provider(client, token2)
        emp_b_id = self._setup_employee(client, token2, company_b_id, provider_b)

        # User 1 tries to assign User 2's employee
        get_resp = client.get(f"/office/{company_a_id}", headers={"Authorization": f"Bearer {token1}"})
        version = get_resp.json()["version"]
        layout_data = json.loads(get_resp.json()["layout"])

        layout_data["desks"][0]["employee_id"] = emp_b_id  # Employee from other company!
        new_layout_json = json.dumps(layout_data)

        put_resp = client.put(
            f"/office/{company_a_id}",
            json={"layout": new_layout_json, "version": version},
            headers={"Authorization": f"Bearer {token1}"},
        )
        assert put_resp.status_code == 422
        assert "not found in company" in put_resp.json()["error"]["message"].lower()

    def test_put_invalid_layout_employee_on_two_desks_returns_422(self, client):
        """Test PUT with employee assigned to multiple desks returns 422."""
        token, company_id = self._setup_user_and_company(client)
        provider_id = self._setup_provider(client, token)
        emp_id = self._setup_employee(client, token, company_id, provider_id)

        get_resp = client.get(f"/office/{company_id}", headers={"Authorization": f"Bearer {token}"})
        version = get_resp.json()["version"]
        layout_data = json.loads(get_resp.json()["layout"])

        # Assign same employee to two desks
        layout_data["desks"][0]["employee_id"] = emp_id
        layout_data["desks"][1]["employee_id"] = emp_id
        new_layout_json = json.dumps(layout_data)

        put_resp = client.put(
            f"/office/{company_id}",
            json={"layout": new_layout_json, "version": version},
            headers={"Authorization": f"Bearer {token}"},
        )
        assert put_resp.status_code == 422
        assert "multiple desks" in put_resp.json()["error"]["message"].lower()


class TestOfficeAssign:
    """Tests for employee desk assignment."""

    def _setup_user_and_company(self, client):
        import time
        email = f"user_{time.time()}@example.com"
        client.post("/auth/register", json={"email": email, "password": "password123"})
        login = client.post("/auth/login", data={"username": email, "password": "password123"})
        token = login.json()["access_token"]
        company_resp = client.post("/companies", json={"name": f"Company {email}"}, headers={"Authorization": f"Bearer {token}"})
        company_id = company_resp.json()["id"]
        return token, company_id

    def _setup_provider(self, client, token):
        provider_resp = client.post("/providers", json={"name": "Test Provider", "base_url": "https://provider.example.com/v1"}, headers={"Authorization": f"Bearer {token}"})
        return provider_resp.json()["id"]

    def _setup_employee(self, client, token, company_id, provider_id):
        emp_resp = client.post(
            f"/employees?company_id={company_id}",
            json={"name": "Test Employee", "role": "Assistant", "provider_connection_id": provider_id, "provider_model_id": "gpt-4"},
            headers={"Authorization": f"Bearer {token}"},
        )
        return emp_resp.json()["id"]

    def test_assign_employee_to_desk(self, client):
        """Test assigning employee to desk."""
        token, company_id = self._setup_user_and_company(client)
        provider_id = self._setup_provider(client, token)
        emp_id = self._setup_employee(client, token, company_id, provider_id)

        get_resp = client.get(f"/office/{company_id}", headers={"Authorization": f"Bearer {token}"})
        desk_id = json.loads(get_resp.json()["layout"])["desks"][0]["id"]

        assign_resp = client.post(
            f"/office/{company_id}/assign",
            json={"employee_id": emp_id, "desk_id": desk_id},
            headers={"Authorization": f"Bearer {token}"},
        )
        assert assign_resp.status_code == 200
        assert assign_resp.json()["success"] is True
        assert assign_resp.json()["desk_id"] == desk_id

        # Verify in layout
        get_resp2 = client.get(f"/office/{company_id}", headers={"Authorization": f"Bearer {token}"})
        layout = json.loads(get_resp2.json()["layout"])
        assert layout["desks"][0]["employee_id"] == emp_id

    def test_unassign_employee_from_desk(self, client):
        """Test unassigning employee from desk."""
        token, company_id = self._setup_user_and_company(client)
        provider_id = self._setup_provider(client, token)
        emp_id = self._setup_employee(client, token, company_id, provider_id)

        get_resp = client.get(f"/office/{company_id}", headers={"Authorization": f"Bearer {token}"})
        desk_id = json.loads(get_resp.json()["layout"])["desks"][0]["id"]

        # First assign
        client.post(
            f"/office/{company_id}/assign",
            json={"employee_id": emp_id, "desk_id": desk_id},
            headers={"Authorization": f"Bearer {token}"},
        )

        # Then unassign (desk_id = null)
        unassign_resp = client.post(
            f"/office/{company_id}/assign",
            json={"employee_id": emp_id, "desk_id": None},
            headers={"Authorization": f"Bearer {token}"},
        )
        assert unassign_resp.status_code == 200
        assert unassign_resp.json()["success"] is True

        # Verify unassigned
        get_resp2 = client.get(f"/office/{company_id}", headers={"Authorization": f"Bearer {token}"})
        layout = json.loads(get_resp2.json()["layout"])
        assert layout["desks"][0]["employee_id"] is None

    def test_assign_updates_unassigned_list(self, client):
        """Test that assign/unassign updates unassigned employees list."""
        token, company_id = self._setup_user_and_company(client)
        provider_id = self._setup_provider(client, token)
        emp_id = self._setup_employee(client, token, company_id, provider_id)

        get_resp = client.get(f"/office/{company_id}", headers={"Authorization": f"Bearer {token}"})
        desk_id = json.loads(get_resp.json()["layout"])["desks"][0]["id"]

        # Round-5 defect 1: with-presence auto-seats unassigned employees
        # at free desks, so the employee is placed, not unassigned.
        with_pres = client.get(f"/office/{company_id}/with-presence", headers={"Authorization": f"Bearer {token}"})
        unassigned_before = [e["employee_id"] for e in with_pres.json()["unassigned_employees"]]
        assert emp_id not in unassigned_before
        placed_before = [e["employee_id"] for e in with_pres.json()["employees_placement"]]
        assert emp_id in placed_before

        # Assign
        client.post(
            f"/office/{company_id}/assign",
            json={"employee_id": emp_id, "desk_id": desk_id},
            headers={"Authorization": f"Bearer {token}"},
        )

        # Check unassigned list after
        with_pres2 = client.get(f"/office/{company_id}/with-presence", headers={"Authorization": f"Bearer {token}"})
        unassigned_after = [e["employee_id"] for e in with_pres2.json()["unassigned_employees"]]
        assert emp_id not in unassigned_after

        # Check employees_placement
        placed_ids = [e["employee_id"] for e in with_pres2.json()["employees_placement"]]
        assert emp_id in placed_ids


class TestOfficePresence:
    """Tests for office presence derivation from tasks."""

    def _setup_user_and_company(self, client):
        import time
        email = f"user_{time.time()}@example.com"
        client.post("/auth/register", json={"email": email, "password": "password123"})
        login = client.post("/auth/login", data={"username": email, "password": "password123"})
        token = login.json()["access_token"]
        company_resp = client.post("/companies", json={"name": f"Company {email}"}, headers={"Authorization": f"Bearer {token}"})
        company_id = company_resp.json()["id"]
        return token, company_id

    def _setup_provider(self, client, token):
        provider_resp = client.post("/providers", json={"name": "Test Provider", "base_url": "https://provider.example.com/v1"}, headers={"Authorization": f"Bearer {token}"})
        return provider_resp.json()["id"]

    def _setup_employee(self, client, token, company_id, provider_id, name="Test Employee", role="Assistant"):
        emp_resp = client.post(
            f"/employees?company_id={company_id}",
            json={"name": name, "role": role, "provider_connection_id": provider_id, "provider_model_id": "gpt-4"},
            headers={"Authorization": f"Bearer {token}"},
        )
        return emp_resp.json()["id"]

    def _create_task(self, client, token, company_id, employee_id, status=TaskStatus.DRAFT.value, title="Test Task"):
        """Create a task directly in DB for testing presence."""
        import uuid
        from datetime import datetime, timezone

        async def _do_create():
            async with db.async_session_factory() as session:
                task = Task(
                    id=str(uuid.uuid4()),
                    company_id=company_id,
                    employee_id=employee_id,
                    title=title,
                    prompt="Test prompt",
                    status=status,
                )
                session.add(task)
                await session.flush()
                if status == "waiting_for_approval":
                    from app.models.approval_request import ApprovalRequest
                    session.add(ApprovalRequest(company_id=company_id, task_id=task.id,
                                                approval_type="manual", status="pending"))
                await session.commit()
                return task.id

        import asyncio
        return asyncio.run(_do_create())

    def test_presence_running_task_shows_working(self, client):
        """Test employee with running task shows 'working' status."""
        token, company_id = self._setup_user_and_company(client)
        provider_id = self._setup_provider(client, token)
        emp_id = self._setup_employee(client, token, company_id, provider_id)

        # Create running task
        self._create_task(client, token, company_id, emp_id, status=TaskStatus.RUNNING.value, title="Running Task")

        resp = client.get(f"/office/{company_id}/presence", headers={"Authorization": f"Bearer {token}"})
        assert resp.status_code == 200
        data = resp.json()
        emp_presence = next(e for e in data["employees"] if e["employee_id"] == emp_id)
        assert emp_presence["status"] == "working"
        assert emp_presence["current_task"] is not None
        assert emp_presence["current_task"]["status"] == "running"

    def test_presence_waiting_for_approval_shows_waiting_approval(self, client):
        """Test employee with waiting_for_approval task shows 'waiting_approval' status."""
        token, company_id = self._setup_user_and_company(client)
        provider_id = self._setup_provider(client, token)
        emp_id = self._setup_employee(client, token, company_id, provider_id)

        self._create_task(client, token, company_id, emp_id, status=TaskStatus.WAITING_FOR_APPROVAL.value, title="Approval Task")

        resp = client.get(f"/office/{company_id}/presence", headers={"Authorization": f"Bearer {token}"})
        data = resp.json()
        emp_presence = next(e for e in data["employees"] if e["employee_id"] == emp_id)
        assert emp_presence["status"] == "waiting_approval"
        assert emp_presence["current_task"] is not None
        # Strip and dashboard read this same summary count.
        assert data["summary"]["pending_approvals"] == 1
        assert data["summary"]["waiting_approval_employees"] == 1

    def test_presence_waiting_for_input_shows_waiting_input(self, client):
        """Test employee with waiting_for_input task shows 'waiting_input' status."""
        token, company_id = self._setup_user_and_company(client)
        provider_id = self._setup_provider(client, token)
        emp_id = self._setup_employee(client, token, company_id, provider_id)

        self._create_task(client, token, company_id, emp_id, status=TaskStatus.WAITING_FOR_INPUT.value, title="Input Task")

        resp = client.get(f"/office/{company_id}/presence", headers={"Authorization": f"Bearer {token}"})
        data = resp.json()
        emp_presence = next(e for e in data["employees"] if e["employee_id"] == emp_id)
        assert emp_presence["status"] == "waiting_input"

    def test_presence_blocked_task_shows_blocked(self, client):
        """Test employee with blocked task shows 'blocked' status."""
        token, company_id = self._setup_user_and_company(client)
        provider_id = self._setup_provider(client, token)
        emp_id = self._setup_employee(client, token, company_id, provider_id)

        self._create_task(client, token, company_id, emp_id, status=TaskStatus.BLOCKED.value, title="Blocked Task")

        resp = client.get(f"/office/{company_id}/presence", headers={"Authorization": f"Bearer {token}"})
        data = resp.json()
        emp_presence = next(e for e in data["employees"] if e["employee_id"] == emp_id)
        assert emp_presence["status"] == "blocked"

    def test_presence_no_active_task_shows_idle(self, client):
        """Test employee with no active task shows 'idle' status."""
        token, company_id = self._setup_user_and_company(client)
        provider_id = self._setup_provider(client, token)
        emp_id = self._setup_employee(client, token, company_id, provider_id)

        # Create only completed task (not active)
        self._create_task(client, token, company_id, emp_id, status=TaskStatus.COMPLETED.value, title="Done Task")

        resp = client.get(f"/office/{company_id}/presence", headers={"Authorization": f"Bearer {token}"})
        data = resp.json()
        emp_presence = next(e for e in data["employees"] if e["employee_id"] == emp_id)
        assert emp_presence["status"] == "idle"
        assert emp_presence["current_task"] is None

    def test_presence_archived_employee_shows_idle(self, client):
        """Test archived employee shows 'idle' regardless of task."""
        token, company_id = self._setup_user_and_company(client)
        provider_id = self._setup_provider(client, token)
        emp_id = self._setup_employee(client, token, company_id, provider_id)

        # Archive employee directly in DB
        import asyncio
        async def archive():
            async with db.async_session_factory() as session:
                from sqlalchemy import select
                stmt = select(Employee).where(Employee.id == emp_id)
                emp = (await session.execute(stmt)).scalar_one()
                emp.status = EmployeeStatus.ARCHIVED.value
                await session.commit()
        asyncio.run(archive())

        # Create running task
        self._create_task(client, token, company_id, emp_id, status=TaskStatus.RUNNING.value, title="Running Task")

        resp = client.get(f"/office/{company_id}/presence", headers={"Authorization": f"Bearer {token}"})
        data = resp.json()
        emp_presence = next(e for e in data["employees"] if e["employee_id"] == emp_id)
        assert emp_presence["status"] == "idle"


class TestOfficeCrossUserIsolation:
    """Tests for cross-user/company isolation."""

    def _setup_user_and_company(self, client):
        import time
        email = f"user_{time.time()}@example.com"
        client.post("/auth/register", json={"email": email, "password": "password123"})
        login = client.post("/auth/login", data={"username": email, "password": "password123"})
        token = login.json()["access_token"]
        company_resp = client.post("/companies", json={"name": f"Company {email}"}, headers={"Authorization": f"Bearer {token}"})
        company_id = company_resp.json()["id"]
        return token, company_id

    def _setup_provider(self, client, token):
        provider_resp = client.post("/providers", json={"name": "Test Provider", "base_url": "https://provider.example.com/v1"}, headers={"Authorization": f"Bearer {token}"})
        return provider_resp.json()["id"]

    def _setup_employee(self, client, token, company_id, provider_id):
        emp_resp = client.post(
            f"/employees?company_id={company_id}",
            json={"name": "Test Employee", "role": "Assistant", "provider_connection_id": provider_id, "provider_model_id": "gpt-4"},
            headers={"Authorization": f"Bearer {token}"},
        )
        return emp_resp.json()["id"]

    def test_cross_user_company_returns_404(self, client):
        """Ordinary user A cannot access user B's company office.

        A throwaway first account takes the instance (global) admin
        role, which by design has full access to every company.
        """
        client.post("/auth/register", json={"email": "instance-admin-office@example.com", "password": "password123"})
        token_a, company_a_id = self._setup_user_and_company(client)
        token_b, company_b_id = self._setup_user_and_company(client)

        # User A tries to access User B's company
        resp = client.get(f"/office/{company_b_id}", headers={"Authorization": f"Bearer {token_a}"})
        assert resp.status_code == 404

        # User A tries to access User B's company with presence
        resp = client.get(f"/office/{company_b_id}/with-presence", headers={"Authorization": f"Bearer {token_a}"})
        assert resp.status_code == 404

        # User A tries to access User B's company presence
        resp = client.get(f"/office/{company_b_id}/presence", headers={"Authorization": f"Bearer {token_a}"})
        assert resp.status_code == 404

    def test_cross_user_assign_returns_404(self, client):
        """Test that user A cannot assign in user B's company."""
        token_a, company_a_id = self._setup_user_and_company(client)
        provider_a = self._setup_provider(client, token_a)
        emp_a_id = self._setup_employee(client, token_a, company_a_id, provider_a)

        token_b, company_b_id = self._setup_user_and_company(client)

        # User A tries to assign in User B's company
        resp = client.post(
            f"/office/{company_b_id}/assign",
            json={"employee_id": emp_a_id, "desk_id": "desk_1"},
            headers={"Authorization": f"Bearer {token_a}"},
        )
        assert resp.status_code == 404


class TestOfficeSSE:
    """Tests for SSE events endpoint."""

    def _setup_user_and_company(self, client):
        import time
        email = f"user_{time.time()}@example.com"
        client.post("/auth/register", json={"email": email, "password": "password123"})
        login = client.post("/auth/login", data={"username": email, "password": "password123"})
        token = login.json()["access_token"]
        company_resp = client.post("/companies", json={"name": f"Company {email}"}, headers={"Authorization": f"Bearer {token}"})
        company_id = company_resp.json()["id"]
        return token, company_id

    def _setup_provider(self, client, token):
        provider_resp = client.post("/providers", json={"name": "Test Provider", "base_url": "https://provider.example.com/v1"}, headers={"Authorization": f"Bearer {token}"})
        return provider_resp.json()["id"]

    def _setup_employee(self, client, token, company_id, provider_id):
        emp_resp = client.post(
            f"/employees?company_id={company_id}",
            json={"name": "Test Employee", "role": "Assistant", "provider_connection_id": provider_id, "provider_model_id": "gpt-4"},
            headers={"Authorization": f"Bearer {token}"},
        )
        return emp_resp.json()["id"]

    def _create_task(self, client, token, company_id, employee_id, status=TaskStatus.RUNNING.value, title="Test Task"):
        import uuid
        async def _do_create():
            async with db.async_session_factory() as session:
                task = Task(
                    id=str(uuid.uuid4()),
                    company_id=company_id,
                    employee_id=employee_id,
                    title=title,
                    prompt="Test prompt",
                    status=status,
                )
                session.add(task)
                await session.flush()
                if status == "waiting_for_approval":
                    from app.models.approval_request import ApprovalRequest
                    session.add(ApprovalRequest(company_id=company_id, task_id=task.id,
                                                approval_type="manual", status="pending"))
                await session.commit()
                return task.id
        import asyncio
        return asyncio.run(_do_create())

    def test_sse_first_event_contains_presence_snapshot(self, client):
        """SSE generator first chunk is presence_snapshot (direct call;
        httpx ASGITransport buffers streaming responses, so no HTTP read)."""
        token, company_id = self._setup_user_and_company(client)
        provider_id = self._setup_provider(client, token)
        emp_id = self._setup_employee(client, token, company_id, provider_id)
        self._create_task(client, token, company_id, emp_id, status=TaskStatus.RUNNING.value)

        from sqlalchemy import select
        from app.db import User
        from app.office.router import office_events

        class FakeRequest:
            async def is_disconnected(self):
                return False

        async def _first_chunk():
            async with db.async_session_factory() as session:
                user = (await session.execute(select(User))).scalars().first()
            response = await office_events(company_id, FakeRequest(), user=user)
            assert response.media_type == "text/event-stream"
            async for chunk in response.body_iterator:
                text = chunk.decode() if isinstance(chunk, bytes) else chunk
                for line in text.splitlines():
                    if line.startswith("data: "):
                        return json.loads(line[6:])
            return None

        first_event = asyncio.run(asyncio.wait_for(_first_chunk(), timeout=10))
        assert first_event is not None
        assert first_event["type"] == "presence_snapshot"
        assert first_event["data"]["company_id"] == company_id
        employees = first_event["data"]["employees"]
        assert len(employees) >= 1
        assert employees[0]["employee_id"] == emp_id
        assert employees[0]["status"] == "working"
        assert "version" in first_event["data"]
        assert "layout" in first_event["data"]


def test_auto_assign_seats_unassigned_employees():
    """Round-5 defect 1: starter desks must not stay empty/unassigned."""
    from app.office.layout import (
        validate_layout_json,
        get_default_starter_layout,
        auto_assign_unassigned_employees,
    )

    layout = validate_layout_json(get_default_starter_layout())
    assert all(d.employee_id is None for d in layout.desks)
    changed = auto_assign_unassigned_employees(layout, ["emp1", "emp2", "emp3"])
    assert changed is True
    seated = [d.employee_id for d in layout.desks if d.employee_id]
    assert seated == ["emp1", "emp2", "emp3"]
    # Idempotent: already-seated employees are not moved/duplicated.
    assert auto_assign_unassigned_employees(layout, ["emp1", "emp2"]) is False
    assert [d.employee_id for d in layout.desks if d.employee_id] == seated


def test_sync_missing_columns_upgrades_old_db(tmp_path):
    """Old DB (pre-department_id) must gain missing columns at startup."""
    import sqlite3
    from sqlalchemy import create_engine
    from app.db import sync_missing_columns
    import app.main  # noqa: F401  registers all models

    db_file = tmp_path / "old.db"
    conn = sqlite3.connect(db_file)
    conn.execute(
        "CREATE TABLE employees (id VARCHAR(36) PRIMARY KEY, company_id VARCHAR(36), "
        "owner_user_id VARCHAR(36), name VARCHAR(255), role VARCHAR(255))"
    )
    conn.commit(); conn.close()
    eng = create_engine(f"sqlite:///{db_file}")
    with eng.begin() as c:
        added = sync_missing_columns(c)
    assert "employees.department_id" in added
    with eng.begin() as c:
        assert sync_missing_columns(c) == []


def test_layout_theme_walls_doors_roundtrip_and_starter_clean_spacious():
    import json
    from app.office.layout import get_default_starter_layout, validate_layout_json

    layout = validate_layout_json(get_default_starter_layout())
    assert layout.schema_version == 3
    assert all(d.w == 3 and d.h == 2 for d in layout.desks)  # small desks
    # Clean + spacious: no decor, zones, walls or doors by default, and
    # desks are well separated (never stuck together).
    assert layout.decor == [] and layout.zones == []
    assert layout.walls == [] and layout.doors == []
    assert (layout.office_size.width, layout.office_size.depth) == (32, 20)
    for a in layout.desks:
        for b in layout.desks:
            if a.id >= b.id:
                continue
            gap_x = max(b.x - (a.x + a.w), a.x - (b.x + b.w))
            gap_y = max(b.y - (a.y + a.h), a.y - (b.y + b.h))
            assert gap_x >= 3 or gap_y >= 3, f"desks {a.id}/{b.id} too close"
    assert layout.theme.floor_color.startswith("#")
    data = json.loads(get_default_starter_layout())
    data["theme"]["floor_color"] = "#123456"
    data["detected_rooms"] = [{"id": "r1", "name": "هندسة", "x": 15, "y": 1, "w": 6, "h": 12}]
    again = validate_layout_json(json.dumps(data))
    assert again.theme.floor_color == "#123456"
    assert again.detected_rooms[0].name == "هندسة"
    # Old v1 layouts without the new fields still validate with defaults.
    old = validate_layout_json('{"schema_version":1,"rooms":[],"desks":[],"zones":[]}')
    assert old.walls == [] and old.theme.desk_color
    assert old.decor == [] and old.office_size.width == 32


def test_layout_decor_and_office_size_validation():
    import json

    import pytest
    from pydantic import ValidationError

    from app.office.layout import validate_layout_json

    # User-placed decor + custom office size round-trip.
    layout = validate_layout_json(json.dumps({
        "schema_version": 3,
        "office_size": {"width": 44, "depth": 28},
        "rooms": [{"id": "room_main", "name": "المكتب", "x": 0, "y": 0, "w": 44, "h": 28}],
        "desks": [], "zones": [],
        "decor": [
            {"id": "d1", "kind": "sofa", "x": 2, "y": 2, "w": 5, "h": 2, "color": "#64748b"},
            {"id": "d2", "kind": "plant", "x": 40, "y": 24, "w": 2, "h": 2},
        ],
    }))
    assert [d.kind for d in layout.decor] == ["sofa", "plant"]
    assert layout.office_size.width == 44

    # Unknown decor kind and duplicate ids are rejected. Editing is
    # unrestricted: out-of-office items, tiny/huge offices (up to the
    # 512 safety cap) are accepted; only beyond-cap sizes are rejected.
    with pytest.raises(ValidationError):
        validate_layout_json('{"decor":[{"id":"d1","kind":"rocket","x":0,"y":0,"w":1,"h":1}]}')
    with pytest.raises(ValidationError):
        validate_layout_json(json.dumps({"decor": [
            {"id": "d1", "kind": "rug", "x": 0, "y": 0, "w": 2, "h": 2},
            {"id": "d1", "kind": "lamp", "x": 3, "y": 0, "w": 2, "h": 2},
        ]}))
    # Item beyond the current floor: accepted (floor grows in the UI,
    # shrinking never deletes content).
    outside = validate_layout_json(json.dumps({
        "office_size": {"width": 16, "depth": 12},
        "decor": [{"id": "d1", "kind": "sofa", "x": 14, "y": 0, "w": 5, "h": 2}],
    }))
    assert outside.decor[0].x == 14
    # Far beyond the old 80x60 cap: accepted.
    huge = validate_layout_json('{"office_size":{"width":500,"depth":400}}')
    assert (huge.office_size.width, huge.office_size.depth) == (500, 400)
    # Tiny office: accepted.
    tiny = validate_layout_json('{"office_size":{"width":1,"depth":1}}')
    assert tiny.office_size.width == 1
    # Beyond the sane safety cap: rejected.
    with pytest.raises(ValidationError):
        validate_layout_json('{"office_size":{"width":5000,"depth":20}}')
    with pytest.raises(ValidationError):
        validate_layout_json(json.dumps({
            "walls": [{"id": "w1", "x": 5000, "y": 0, "w": 1, "h": 6}],
        }))
