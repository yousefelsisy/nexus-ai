"""Phase 2 backend tests for lifecycle, approvals, costs, and budgets.

Tests:
- Invalid status transition -> 409 Conflict
- Approval pause/approve completes
- Reject cancels with reason
- Cost recorded + company/employee aggregation
- Company budget exceeded auto-gates to waiting_for_approval
- Employee per-task cap fails fast with BudgetExceeded
"""

import pytest
from unittest.mock import AsyncMock, patch
from fastapi.testclient import TestClient

from app.main import app
from app.adapters.openai import ChatCompletion


class TestPhase2Lifecycle:
    """Tests for Phase 2 lifecycle management - invalid transitions."""

    def test_invalid_status_transition_returns_409(self, client):
        """Test that invalid task status transitions return 409 Conflict."""
        # Register user
        client.post(
            "/auth/register",
            json={"email": "lifecycle_user@example.com", "password": "password123"},
        )
        login_response = client.post(
            "/auth/login",
            data={"username": "lifecycle_user@example.com", "password": "password123"},
        )
        token = login_response.json()["access_token"]

        # Create company, provider, employee
        company_response = client.post(
            "/companies",
            json={"name": "Lifecycle Company"},
            headers={"Authorization": f"Bearer {token}"},
        )
        company_id = company_response.json()["id"]

        provider_response = client.post(
            "/providers",
            json={"name": "Test Provider", "base_url": "http://localhost:8080"},
            headers={"Authorization": f"Bearer {token}"},
        )
        provider_id = provider_response.json()["id"]

        employee_response = client.post(
            f"/employees?company_id={company_id}",
            json={
                "name": "Test Employee",
                "role": "Assistant",
                "provider_connection_id": provider_id,
                "provider_model_id": "gpt-4",
            },
            headers={"Authorization": f"Bearer {token}"},
        )
        employee_id = employee_response.json()["id"]

        # Create task in queued status
        task_response = client.post(
            f"/tasks?company_id={company_id}",
            json={
                "title": "Test Task",
                "prompt": "Test prompt",
                "employee_id": employee_id,
            },
            headers={"Authorization": f"Bearer {token}"},
        )
        task_id = task_response.json()["id"]

        # Try to transition from completed to running (invalid)
        # First complete the task
        with patch('app.adapters.openai.OpenAIAdapter.chat_completion') as mock_chat:
            mock_chat.return_value = ChatCompletion(
                id="chatcmpl-test",
                object="chat.completion",
                created=1234567890,
                model="gpt-4",
                choices=[{"message": {"content": "Result"}}]
            )
            run_response = client.post(
                f"/tasks/{task_id}/run?company_id={company_id}",
                headers={"Authorization": f"Bearer {token}"},
            )
            assert run_response.status_code == 200
            assert run_response.json()["status"] == "completed"

        # Now try to update to running (invalid transition from completed)
        update_response = client.patch(
            f"/tasks/{task_id}?company_id={company_id}",
            json={"status": "running"},
            headers={"Authorization": f"Bearer {token}"},
        )

        assert update_response.status_code == 409
        error = update_response.json()["error"]
        assert error["code"] == "conflict"
        assert "Invalid transition" in error["message"]


class TestPhase2Costs:
    """Tests for Phase 2 cost tracking and aggregation."""

    def test_cost_recorded_on_task_completion(self, client):
        """Test that task costs are recorded when task completes."""
        # Register user
        client.post(
            "/auth/register",
            json={"email": "costs_user@example.com", "password": "password123"},
        )
        login_response = client.post(
            "/auth/login",
            data={"username": "costs_user@example.com", "password": "password123"},
        )
        token = login_response.json()["access_token"]

        # Create company
        company_response = client.post(
            "/companies",
            json={"name": "Costs Company"},
            headers={"Authorization": f"Bearer {token}"},
        )
        company_id = company_response.json()["id"]

        # Create provider
        provider_response = client.post(
            "/providers",
            json={"name": "Test Provider", "base_url": "http://localhost:8080", "secret": "test-api-key"},
            headers={"Authorization": f"Bearer {token}"},
        )
        provider_id = provider_response.json()["id"]

        # Create employee
        employee_response = client.post(
            f"/employees?company_id={company_id}",
            json={
                "name": "Test Employee",
                "role": "Assistant",
                "provider_connection_id": provider_id,
                "provider_model_id": "gpt-4",
            },
            headers={"Authorization": f"Bearer {token}"},
        )
        employee_id = employee_response.json()["id"]

        # Create task
        task_response = client.post(
            f"/tasks?company_id={company_id}",
            json={
                "title": "Cost Test Task",
                "prompt": "What is 2 + 2?",
                "employee_id": employee_id,
            },
            headers={"Authorization": f"Bearer {token}"},
        )
        task_id = task_response.json()["id"]

        # Run task with mocked provider
        with patch('app.adapters.openai.OpenAIAdapter.chat_completion') as mock_chat:
            mock_chat.return_value = ChatCompletion(
                id="chatcmpl-test",
                object="chat.completion",
                created=1234567890,
                model="gpt-4",
                choices=[{"message": {"content": "The answer is 4."}}],
                usage={"prompt_tokens": 10, "completion_tokens": 5}
            )

            run_response = client.post(
                f"/tasks/{task_id}/run?company_id={company_id}",
                headers={"Authorization": f"Bearer {token}"},
            )

        assert run_response.status_code == 200
        task_data = run_response.json()
        assert task_data["status"] == "completed"
        assert task_data["prompt_tokens"] == 10
        assert task_data["completion_tokens"] == 5
        assert task_data["cost_usd"] is not None

        # Verify costs are recorded in company totals
        budget_response = client.get(
            f"/budgets?company_id={company_id}",
            headers={"Authorization": f"Bearer {token}"},
        )
        budget_data = budget_response.json()
        # Since gpt-4 has pricing, costs should be > 0
        assert budget_data["current_month_costs_usd"] > 0
        assert budget_data["total_costs_usd"] > 0

    def test_company_budget_aggregation(self, client):
        """Test company-level budget aggregation from multiple tasks."""
        # Register user
        client.post(
            "/auth/register",
            json={"email": "company_budget_user2@example.com", "password": "password123"},
        )
        login_response = client.post(
            "/auth/login",
            data={"username": "company_budget_user2@example.com", "password": "password123"},
        )
        token = login_response.json()["access_token"]

        # Create company
        company_response = client.post(
            "/companies",
            json={"name": "Company Budget Company"},
            headers={"Authorization": f"Bearer {token}"},
        )
        company_id = company_response.json()["id"]

        # Set budget via budgets API
        client.patch(
            f"/budgets?company_id={company_id}",
            json={"monthly_budget_usd": 100.0},
            headers={"Authorization": f"Bearer {token}"},
        )

        # Create provider and employee
        provider_response = client.post(
            "/providers",
            json={"name": "Test Provider", "base_url": "http://localhost:8080", "secret": "test-api-key"},
            headers={"Authorization": f"Bearer {token}"},
        )
        provider_id = provider_response.json()["id"]

        employee_response = client.post(
            f"/employees?company_id={company_id}",
            json={
                "name": "Test Employee",
                "role": "Assistant",
                "provider_connection_id": provider_id,
                "provider_model_id": "gpt-4",
            },
            headers={"Authorization": f"Bearer {token}"},
        )
        employee_id = employee_response.json()["id"]

        # Create and complete multiple tasks
        for i in range(3):
            task_response = client.post(
                f"/tasks?company_id={company_id}",
                json={
                    "title": f"Task {i+1}",
                    "prompt": f"Task {i+1} prompt",
                    "employee_id": employee_id,
                },
                headers={"Authorization": f"Bearer {token}"},
            )
            task_id = task_response.json()["id"]

            with patch('app.adapters.openai.OpenAIAdapter.chat_completion') as mock_chat:
                mock_chat.return_value = ChatCompletion(
                    id="chatcmpl-test",
                    object="chat.completion",
                    created=1234567890,
                    model="gpt-4",
                    choices=[{"message": {"content": f"Result {i+1}"}}],
                    usage={"prompt_tokens": 10, "completion_tokens": 5}
                )

                run_response = client.post(
                    f"/tasks/{task_id}/run?company_id={company_id}",
                    headers={"Authorization": f"Bearer {token}"},
                )
                assert run_response.status_code == 200

        # Check total costs
        budget_response = client.get(
            f"/budgets?company_id={company_id}",
            headers={"Authorization": f"Bearer {token}"},
        )
        budget_data = budget_response.json()

        assert budget_data["monthly_budget_usd"] == 100.0
        assert budget_data["current_month_costs_usd"] > 0
        assert budget_data["total_costs_usd"] == budget_data["current_month_costs_usd"]
        assert budget_data["budget_percent_used"] > 0


class TestPhase2BudgetEnforcement:
    """Tests for Phase 2 budget enforcement."""

    def test_company_budget_exceeded_auto_gates_to_waiting_for_approval(self, client):
        """Test that company budget exceeded auto-gates task to waiting_for_approval."""
        # Register user
        client.post(
            "/auth/register",
            json={"email": "budget_enforce_user2@example.com", "password": "password123"},
        )
        login_response = client.post(
            "/auth/login",
            data={"username": "budget_enforce_user2@example.com", "password": "password123"},
        )
        token = login_response.json()["access_token"]

        # Create company with LOW budget to trigger approval wait
        company_response = client.post(
            "/companies",
            json={"name": "Budget Enforce Company"},
            headers={"Authorization": f"Bearer {token}"},
        )
        company_id = company_response.json()["id"]

        # Set very low budget
        client.patch(
            f"/budgets?company_id={company_id}",
            json={"monthly_budget_usd": 0.01},
            headers={"Authorization": f"Bearer {token}"},
        )

        # Create provider with secret
        provider_response = client.post(
            "/providers",
            json={"name": "Test Provider", "base_url": "http://localhost:8080", "secret": "test-api-key"},
            headers={"Authorization": f"Bearer {token}"},
        )
        provider_id = provider_response.json()["id"]

        # Create employee
        employee_response = client.post(
            f"/employees?company_id={company_id}",
            json={
                "name": "Test Employee",
                "role": "Assistant",
                "provider_connection_id": provider_id,
                "provider_model_id": "gpt-4",
            },
            headers={"Authorization": f"Bearer {token}"},
        )
        employee_id = employee_response.json()["id"]

        # Create task
        task_response = client.post(
            f"/tasks?company_id={company_id}",
            json={
                "title": "Budget Exceed Task",
                "prompt": "Test prompt that will exceed budget",
                "employee_id": employee_id,
            },
            headers={"Authorization": f"Bearer {token}"},
        )
        task_id = task_response.json()["id"]

        # Run task - should be paused for budget approval
        with patch('app.adapters.openai.OpenAIAdapter.chat_completion') as mock_chat:
            mock_chat.return_value = ChatCompletion(
                id="chatcmpl-test",
                object="chat.completion",
                created=1234567890,
                model="gpt-4",
                choices=[{"message": {"content": "Result"}}]
            )

            run_response = client.post(
                f"/tasks/{task_id}/run?company_id={company_id}",
                headers={"Authorization": f"Bearer {token}"},
            )

            task_data = run_response.json()
            # Task should be waiting for approval
            assert task_data["status"] == "waiting_for_approval"
            assert task_data["approval_request_id"] is not None

            # There should be a pending approval request
            approvals_response = client.get(
                f"/approvals?company_id={company_id}",
                headers={"Authorization": f"Bearer {token}"},
            )
            approvals = approvals_response.json()
            assert len(approvals) >= 1

    def test_employee_per_task_cap_fails_fast(self, client):
        """Test that employee per-task cap fails fast with BudgetExceeded."""
        # Register user
        client.post(
            "/auth/register",
            json={"email": "cap_user2@example.com", "password": "password123"},
        )
        login_response = client.post(
            "/auth/login",
            data={"username": "cap_user2@example.com", "password": "password123"},
        )
        token = login_response.json()["access_token"]

        # Create company
        company_response = client.post(
            "/companies",
            json={"name": "Cap Company"},
            headers={"Authorization": f"Bearer {token}"},
        )
        company_id = company_response.json()["id"]

        # Create provider
        provider_response = client.post(
            "/providers",
            json={"name": "Test Provider", "base_url": "http://localhost:8080", "secret": "test-api-key"},
            headers={"Authorization": f"Bearer {token}"},
        )
        provider_id = provider_response.json()["id"]

        # Create employee with very low per-task cap
        employee_response = client.post(
            f"/employees?company_id={company_id}",
            json={
                "name": "Capped Employee",
                "role": "Assistant",
                "provider_connection_id": provider_id,
                "provider_model_id": "gpt-4",
                "per_task_cap_usd": 0.001,  # Very low cap
            },
            headers={"Authorization": f"Bearer {token}"},
        )
        employee_id = employee_response.json()["id"]

        # Create task
        task_response = client.post(
            f"/tasks?company_id={company_id}",
            json={
                "title": "Capped Task",
                "prompt": "This task will exceed the per-task cap",
                "employee_id": employee_id,
            },
            headers={"Authorization": f"Bearer {token}"},
        )
        task_id = task_response.json()["id"]

        # Run task - should fail due to employee cap (estimated cost > cap)
        with patch('app.adapters.openai.OpenAIAdapter.chat_completion') as mock_chat:
            mock_chat.return_value = ChatCompletion(
                id="chatcmpl-test",
                object="chat.completion",
                created=1234567890,
                model="gpt-4",
                choices=[{"message": {"content": "Result"}}]
            )

            run_response = client.post(
                f"/tasks/{task_id}/run?company_id={company_id}",
                headers={"Authorization": f"Bearer {token}"},
            )

            task_data = run_response.json()
            # Task should fail due to budget
            assert task_data["status"] == "failed"
            assert "budget" in task_data["error"].lower() or "exceeds" in task_data["error"].lower()

    def test_reject_approval_cancels_task_with_reason(self, client):
        """Test that rejecting an approval cancels the task with the reason."""
        # Register user
        client.post(
            "/auth/register",
            json={"email": "reject_user2@example.com", "password": "password123"},
        )
        login_response = client.post(
            "/auth/login",
            data={"username": "reject_user2@example.com", "password": "password123"},
        )
        token = login_response.json()["access_token"]

        # Create company with low budget
        company_response = client.post(
            "/companies",
            json={"name": "Reject Company"},
            headers={"Authorization": f"Bearer {token}"},
        )
        company_id = company_response.json()["id"]

        # Set budget to trigger approval wait
        client.patch(
            f"/budgets?company_id={company_id}",
            json={"monthly_budget_usd": 0.01},
            headers={"Authorization": f"Bearer {token}"},
        )

        # Create provider and employee
        provider_response = client.post(
            "/providers",
            json={"name": "Test Provider", "base_url": "http://localhost:8080", "secret": "test-api-key"},
            headers={"Authorization": f"Bearer {token}"},
        )
        provider_id = provider_response.json()["id"]

        employee_response = client.post(
            f"/employees?company_id={company_id}",
            json={
                "name": "Test Employee",
                "role": "Assistant",
                "provider_connection_id": provider_id,
                "provider_model_id": "gpt-4",
            },
            headers={"Authorization": f"Bearer {token}"},
        )
        employee_id = employee_response.json()["id"]

        # Create task
        task_response = client.post(
            f"/tasks?company_id={company_id}",
            json={
                "title": "Reject Test Task",
                "prompt": "Test prompt",
                "employee_id": employee_id,
            },
            headers={"Authorization": f"Bearer {token}"},
        )
        task_id = task_response.json()["id"]

        # Run task - it will be paused for budget
        with patch('app.adapters.openai.OpenAIAdapter.chat_completion') as mock_chat:
            mock_chat.return_value = ChatCompletion(
                id="chatcmpl-test",
                object="chat.completion",
                created=1234567890,
                model="gpt-4",
                choices=[{"message": {"content": "Result"}}]
            )

            run_response = client.post(
                f"/tasks/{task_id}/run?company_id={company_id}",
                headers={"Authorization": f"Bearer {token}"},
            )

            task_data = run_response.json()
            assert task_data["status"] == "waiting_for_approval"
            approval_id = task_data["approval_request_id"]

        # Reject the approval
        reject_response = client.post(
            f"/approvals/{approval_id}/reject?company_id={company_id}",
            json={"reason": "Not approved by manager"},
            headers={"Authorization": f"Bearer {token}"},
        )
        assert reject_response.status_code == 200
        approval_data = reject_response.json()
        assert approval_data["status"] == "rejected"

        # Task should be cancelled
        task_final = client.get(
            f"/tasks/{task_id}?company_id={company_id}",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert task_final.json()["status"] == "cancelled"
        assert "reject" in task_final.json()["error"].lower() or "manager" in task_final.json()["error"].lower()

    def test_approve_request_resumes_task(self, client):
        """Test that approving a request resumes the task."""
        # Register user
        client.post(
            "/auth/register",
            json={"email": "workflow_user2@example.com", "password": "password123"},
        )
        login_response = client.post(
            "/auth/login",
            data={"username": "workflow_user2@example.com", "password": "password123"},
        )
        token = login_response.json()["access_token"]

        # Create company
        company_response = client.post(
            "/companies",
            json={"name": "Workflow Company"},
            headers={"Authorization": f"Bearer {token}"},
        )
        company_id = company_response.json()["id"]

        # Set low budget to trigger approval
        client.patch(
            f"/budgets?company_id={company_id}",
            json={"monthly_budget_usd": 0.01},
            headers={"Authorization": f"Bearer {token}"},
        )

        # Setup: Create provider and employee
        provider_response = client.post(
            "/providers",
            json={"name": "Test Provider", "base_url": "http://localhost:8080", "secret": "test-api-key"},
            headers={"Authorization": f"Bearer {token}"},
        )
        provider_id = provider_response.json()["id"]

        employee_response = client.post(
            f"/employees?company_id={company_id}",
            json={
                "name": "Test Employee",
                "role": "Assistant",
                "provider_connection_id": provider_id,
                "provider_model_id": "gpt-4",
            },
            headers={"Authorization": f"Bearer {token}"},
        )
        employee_id = employee_response.json()["id"]

        # Create a task that will be waiting for approval
        task_response = client.post(
            f"/tasks?company_id={company_id}",
            json={
                "title": "Workflow Task",
                "prompt": "Test prompt",
                "employee_id": employee_id,
            },
            headers={"Authorization": f"Bearer {token}"},
        )
        task_id = task_response.json()["id"]

        # Create approval request by forcing budget pause
        with patch('app.budgets.service.BudgetService.check_task_can_run') as mock_check:
            mock_check.return_value = type('obj', (object,), {
                'allowed': True,
                'should_pause': True,
                'pause_reason': 'Test budget pause'
            })()

            with patch('app.adapters.openai.OpenAIAdapter.chat_completion') as mock_chat:
                mock_chat.return_value = ChatCompletion(
                    id="chatcmpl-test",
                    object="chat.completion",
                    created=1234567890,
                    model="gpt-4",
                    choices=[{"message": {"content": "Result"}}]
                )

                run_response = client.post(
                    f"/tasks/{task_id}/run?company_id={company_id}",
                    headers={"Authorization": f"Bearer {token}"},
                )

        task_after = run_response.json()
        assert task_after["status"] == "waiting_for_approval"
        approval_id = task_after["approval_request_id"]

        # Now approve the request. Approve returns immediately and
        # resumes execution in the background, so poll (inside the
        # mock patch) until the resumed task completes.
        import time as _time

        with patch('app.adapters.openai.OpenAIAdapter.chat_completion') as mock_chat:
            mock_chat.return_value = ChatCompletion(
                id="chatcmpl-test", object="chat.completion", created=1234567890,
                model="gpt-4", choices=[{"message": {"content": "Result"}}],
            )
            approve_response = client.post(
                f"/approvals/{approval_id}/approve?company_id={company_id}",
                json={},
                headers={"Authorization": f"Bearer {token}"},
            )
            assert approve_response.status_code == 200
            status = None
            for _ in range(100):
                task_final = client.get(
                    f"/tasks/{task_id}?company_id={company_id}",
                    headers={"Authorization": f"Bearer {token}"},
                )
                status = task_final.json()["status"]
                if status == "completed":
                    break
                _time.sleep(0.05)
        assert status == "completed"

class TestPhase2QueueAndManualApproval:
    def _setup(self, client, email):
        client.post("/auth/register", json={"email": email, "password": "password123"})
        token = client.post("/auth/login", data={"username": email, "password": "password123"}).json()["access_token"]
        h = {"Authorization": f"Bearer {token}"}
        cid = client.post("/companies", json={"name": "Q Co"}, headers=h).json()["id"]
        pid = client.post("/providers", json={"name": "P", "base_url": "http://localhost:8080", "secret": "k"}, headers=h).json()["id"]
        eid = client.post(f"/employees?company_id={cid}", json={"name": "E", "role": "A", "provider_connection_id": pid, "provider_model_id": "gpt-4"}, headers=h).json()["id"]
        return h, cid, eid

    def test_manual_approval_gate(self, client):
        h, cid, eid = self._setup(client, "manual_gate@example.com")
        tid = client.post(f"/tasks?company_id={cid}", json={"title": "T", "prompt": "hi", "employee_id": eid, "requires_approval": True}, headers=h).json()["id"]
        r = client.post(f"/tasks/{tid}/run?company_id={cid}", headers=h)
        assert r.json()["status"] == "waiting_for_approval"
        assert r.json()["approval_request_id"]

    def test_priority_ordering_and_dead_letter_filter(self, client):
        h, cid, eid = self._setup(client, "queue_order@example.com")
        for title, prio in [("low", 1), ("high", 9), ("mid", 5)]:
            client.post(f"/tasks?company_id={cid}", json={"title": title, "prompt": "x", "employee_id": eid, "priority": prio}, headers=h)
        tasks = client.get(f"/tasks?company_id={cid}", headers=h).json()
        assert [t["title"] for t in tasks] == ["high", "mid", "low"]
        dl = client.get(f"/tasks?company_id={cid}&dead_letter=true", headers=h).json()
        assert dl == []

    def test_retry_then_dead_letter(self, client):
        h, cid, eid = self._setup(client, "retry_dlq@example.com")
        tid = client.post(f"/tasks?company_id={cid}", json={"title": "T", "prompt": "hi", "employee_id": eid, "max_retries": 1}, headers=h).json()["id"]
        with patch('app.adapters.openai.OpenAIAdapter.chat_completion', side_effect=RuntimeError("boom")):
            r = client.post(f"/tasks/{tid}/run?company_id={cid}", headers=h)
        data = r.json()
        assert data["status"] == "failed"
        assert data["dead_letter"] is True
        assert data["retry_count"] == 1
