import pytest
from unittest.mock import AsyncMock, patch
from fastapi.testclient import TestClient

from app.main import app
from app.adapters.openai import ChatCompletion


class TestTasks:
    def test_create_task_success(self, client):
        # Register user
        client.post(
            "/auth/register",
            json={"email": "task_user@example.com", "password": "password123"},
        )
        login_response = client.post(
            "/auth/login",
            data={"username": "task_user@example.com", "password": "password123"},
        )
        token = login_response.json()["access_token"]

        # Create company
        company_response = client.post(
            "/companies",
            json={"name": "Task Test Company", "description": "A test company"},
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
                "system_prompt": "You are a helpful assistant."
            },
            headers={"Authorization": f"Bearer {token}"},
        )
        employee_id = employee_response.json()["id"]

        # Create task
        response = client.post(
            f"/tasks?company_id={company_id}",
            json={
                "title": "Test Task",
                "prompt": "What is 2 + 2?",
                "employee_id": employee_id
            },
            headers={"Authorization": f"Bearer {token}"},
        )

        assert response.status_code == 201
        data = response.json()
        assert data["title"] == "Test Task"
        assert data["prompt"] == "What is 2 + 2?"
        assert data["status"] == "queued"
        assert data["employee_id"] == employee_id
        assert data["company_id"] == company_id
        assert "id" in data

    def test_list_tasks(self, client):
        # Register and login user
        client.post(
            "/auth/register",
            json={"email": "list_task@example.com", "password": "password123"},
        )
        login_response = client.post(
            "/auth/login",
            data={"username": "list_task@example.com", "password": "password123"},
        )
        token = login_response.json()["access_token"]

        # Create company
        company_response = client.post(
            "/companies",
            json={"name": "Task List Company"},
            headers={"Authorization": f"Bearer {token}"},
        )
        company_id = company_response.json()["id"]

        # Create provider, employee
        provider_response = client.post(
            "/providers",
            json={"name": "Test Provider", "base_url": "http://localhost:8080"},
            headers={"Authorization": f"Bearer {token}"},
        )
        provider_id = provider_response.json()["id"]

        employee_response = client.post(
            f"/employees?company_id={company_id}",
            json={"name": "Test Employee", "role": "Assistant",
                  "provider_connection_id": provider_id, "provider_model_id": "gpt-4"},
            headers={"Authorization": f"Bearer {token}"},
        )
        employee_id = employee_response.json()["id"]

        # Create tasks
        client.post(
            f"/tasks?company_id={company_id}",
            json={"title": "Task 1", "prompt": "Prompt 1", "employee_id": employee_id},
            headers={"Authorization": f"Bearer {token}"},
        )
        client.post(
            f"/tasks?company_id={company_id}",
            json={"title": "Task 2", "prompt": "Prompt 2", "employee_id": employee_id},
            headers={"Authorization": f"Bearer {token}"},
        )

        # List tasks
        response = client.get(
            f"/tasks?company_id={company_id}",
            headers={"Authorization": f"Bearer {token}"},
        )

        assert response.status_code == 200
        data = response.json()
        assert len(data) == 2

    def test_get_task(self, client):
        # Register and login user
        client.post(
            "/auth/register",
            json={"email": "get_task@example.com", "password": "password123"},
        )
        login_response = client.post(
            "/auth/login",
            data={"username": "get_task@example.com", "password": "password123"},
        )
        token = login_response.json()["access_token"]

        # Create company
        company_response = client.post(
            "/companies",
            json={"name": "Get Task Company"},
            headers={"Authorization": f"Bearer {token}"},
        )
        company_id = company_response.json()["id"]

        # Create provider, employee
        provider_response = client.post(
            "/providers",
            json={"name": "Test Provider", "base_url": "http://localhost:8080"},
            headers={"Authorization": f"Bearer {token}"},
        )
        provider_id = provider_response.json()["id"]

        employee_response = client.post(
            f"/employees?company_id={company_id}",
            json={"name": "Test Employee", "role": "Assistant",
                  "provider_connection_id": provider_id, "provider_model_id": "gpt-4"},
            headers={"Authorization": f"Bearer {token}"},
        )
        employee_id = employee_response.json()["id"]

        # Create task
        create_response = client.post(
            f"/tasks?company_id={company_id}",
            json={"title": "Test Task for Get", "prompt": "What is 2 + 2?", "employee_id": employee_id},
            headers={"Authorization": f"Bearer {token}"},
        )
        task_id = create_response.json()["id"]

        # Get task
        response = client.get(
            f"/tasks/{task_id}?company_id={company_id}",
            headers={"Authorization": f"Bearer {token}"},
        )

        assert response.status_code == 200
        data = response.json()
        assert data["id"] == task_id
        assert data["title"] == "Test Task for Get"

    def test_update_task(self, client):
        # Register and login user
        client.post(
            "/auth/register",
            json={"email": "update_task@example.com", "password": "password123"},
        )
        login_response = client.post(
            "/auth/login",
            data={"username": "update_task@example.com", "password": "password123"},
        )
        token = login_response.json()["access_token"]

        # Create company
        company_response = client.post(
            "/companies",
            json={"name": "Update Task Company"},
            headers={"Authorization": f"Bearer {token}"},
        )
        company_id = company_response.json()["id"]

        # Create provider, employee
        provider_response = client.post(
            "/providers",
            json={"name": "Test Provider", "base_url": "http://localhost:8080"},
            headers={"Authorization": f"Bearer {token}"},
        )
        provider_id = provider_response.json()["id"]

        employee_response = client.post(
            f"/employees?company_id={company_id}",
            json={"name": "Test Employee", "role": "Assistant",
                  "provider_connection_id": provider_id, "provider_model_id": "gpt-4"},
            headers={"Authorization": f"Bearer {token}"},
        )
        employee_id = employee_response.json()["id"]

        # Create task
        create_response = client.post(
            f"/tasks?company_id={company_id}",
            json={"title": "Original Title", "prompt": "Original prompt", "employee_id": employee_id},
            headers={"Authorization": f"Bearer {token}"},
        )
        task_id = create_response.json()["id"]

        # Update task
        response = client.patch(
            f"/tasks/{task_id}?company_id={company_id}",
            json={"title": "Updated Title", "prompt": "Updated prompt"},
            headers={"Authorization": f"Bearer {token}"},
        )

        assert response.status_code == 200
        data = response.json()
        assert data["title"] == "Updated Title"
        assert data["prompt"] == "Updated prompt"

    def test_delete_task(self, client):
        # Register and login user
        client.post(
            "/auth/register",
            json={"email": "delete_task@example.com", "password": "password123"},
        )
        login_response = client.post(
            "/auth/login",
            data={"username": "delete_task@example.com", "password": "password123"},
        )
        token = login_response.json()["access_token"]

        # Create company
        company_response = client.post(
            "/companies",
            json={"name": "Delete Task Company"},
            headers={"Authorization": f"Bearer {token}"},
        )
        company_id = company_response.json()["id"]

        # Create provider, employee
        provider_response = client.post(
            "/providers",
            json={"name": "Test Provider", "base_url": "http://localhost:8080"},
            headers={"Authorization": f"Bearer {token}"},
        )
        provider_id = provider_response.json()["id"]

        employee_response = client.post(
            f"/employees?company_id={company_id}",
            json={"name": "Test Employee", "role": "Assistant",
                  "provider_connection_id": provider_id, "provider_model_id": "gpt-4"},
            headers={"Authorization": f"Bearer {token}"},
        )
        employee_id = employee_response.json()["id"]

        # Create task
        create_response = client.post(
            f"/tasks?company_id={company_id}",
            json={"title": "Task to Delete", "prompt": "Delete me", "employee_id": employee_id},
            headers={"Authorization": f"Bearer {token}"},
        )
        task_id = create_response.json()["id"]

        # Delete task - we need to delete from employees first due to FK constraint
        # Actually, the task should be deleted
        response = client.delete(
            f"/tasks/{task_id}?company_id={company_id}",
            headers={"Authorization": f"Bearer {token}"},
        )

        assert response.status_code == 200

        # Verify it's deleted
        get_response = client.get(
            f"/tasks/{task_id}?company_id={company_id}",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert get_response.status_code == 404

    def test_task_ownership_isolation(self, client):
        # Create user 1 and company
        client.post(
            "/auth/register",
            json={"email": "task_user1@example.com", "password": "password123"},
        )
        login1 = client.post(
            "/auth/login",
            data={"username": "task_user1@example.com", "password": "password123"},
        )
        token1 = login1.json()["access_token"]

        company_response = client.post(
            "/companies",
            json={"name": "User1 Company"},
            headers={"Authorization": f"Bearer {token1}"},
        )
        company_id = company_response.json()["id"]

        # Create provider and employee for user 1
        provider_response = client.post(
            "/providers",
            json={"name": "Test Provider", "base_url": "http://localhost:8080"},
            headers={"Authorization": f"Bearer {token1}"},
        )
        provider_id = provider_response.json()["id"]

        employee_response = client.post(
            f"/employees?company_id={company_id}",
            json={"name": "Test Employee", "role": "Assistant",
                  "provider_connection_id": provider_id, "provider_model_id": "gpt-4"},
            headers={"Authorization": f"Bearer {token1}"},
        )
        employee_id = employee_response.json()["id"]

        # Create task for user 1
        task_response = client.post(
            f"/tasks?company_id={company_id}",
            json={"title": "User1 Task", "prompt": "User1 prompt", "employee_id": employee_id},
            headers={"Authorization": f"Bearer {token1}"},
        )
        task_id = task_response.json()["id"]

        # Create user 2
        client.post(
            "/auth/register",
            json={"email": "task_user2@example.com", "password": "password123"},
        )
        login2 = client.post(
            "/auth/login",
            data={"username": "task_user2@example.com", "password": "password123"},
        )
        token2 = login2.json()["access_token"]

        # User 2 cannot access User 1's task
        response = client.get(
            f"/tasks/{task_id}?company_id={company_id}",
            headers={"Authorization": f"Bearer {token2}"},
        )

        assert response.status_code == 404

    def test_run_task_success(self, client):
        """Test successful task run with mocked OpenAI adapter."""
        # Register user
        client.post(
            "/auth/register",
            json={"email": "run_task@example.com", "password": "password123"},
        )
        login_response = client.post(
            "/auth/login",
            data={"username": "run_task@example.com", "password": "password123"},
        )
        token = login_response.json()["access_token"]

        # Create company
        company_response = client.post(
            "/companies",
            json={"name": "Run Task Company"},
            headers={"Authorization": f"Bearer {token}"},
        )
        company_id = company_response.json()["id"]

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
                "system_prompt": "You are a helpful assistant."
            },
            headers={"Authorization": f"Bearer {token}"},
        )
        employee_id = employee_response.json()["id"]

        # Create task
        task_response = client.post(
            f"/tasks?company_id={company_id}",
            json={
                "title": "Math Task",
                "prompt": "What is 2 + 2?",
                "employee_id": employee_id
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
                choices=[{"message": {"content": "The answer is 4."}}]
            )

            response = client.post(
                f"/tasks/{task_id}/run?company_id={company_id}",
                headers={"Authorization": f"Bearer {token}"},
            )

        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "completed"
        assert "4" in data["result_text"]

    def test_run_task_failure_no_provider(self, client):
        """Test task run failure when employee has no provider."""
        # Register user
        client.post(
            "/auth/register",
            json={"email": "fail_task@example.com", "password": "password123"},
        )
        login_response = client.post(
            "/auth/login",
            data={"username": "fail_task@example.com", "password": "password123"},
        )
        token = login_response.json()["access_token"]

        # Create company
        company_response = client.post(
            "/companies",
            json={"name": "Fail Task Company"},
            headers={"Authorization": f"Bearer {token}"},
        )
        company_id = company_response.json()["id"]

        # Create employee without provider
        employee_response = client.post(
            f"/employees?company_id={company_id}",
            json={"name": "Unconnected Employee", "role": "Assistant"},
            headers={"Authorization": f"Bearer {token}"},
        )
        employee_id = employee_response.json()["id"]

        # Create task
        task_response = client.post(
            f"/tasks?company_id={company_id}",
            json={
                "title": "Unconnected Task",
                "prompt": "What is 2 + 2?",
                "employee_id": employee_id
            },
            headers={"Authorization": f"Bearer {token}"},
        )
        task_id = task_response.json()["id"]

        # Run task
        response = client.post(
            f"/tasks/{task_id}/run?company_id={company_id}",
            headers={"Authorization": f"Bearer {token}"},
        )

        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "failed"
        assert "provider" in data["error"].lower() or "connection" in data["error"].lower()

    def test_run_task_already_completed(self, client):
        """Test task run fails if task is not in queued status."""
        # Register user
        client.post(
            "/auth/register",
            json={"email": "status_task@example.com", "password": "password123"},
        )
        login_response = client.post(
            "/auth/login",
            data={"username": "status_task@example.com", "password": "password123"},
        )
        token = login_response.json()["access_token"]

        # Create company
        company_response = client.post(
            "/companies",
            json={"name": "Status Task Company"},
            headers={"Authorization": f"Bearer {token}"},
        )
        company_id = company_response.json()["id"]

        # Create provider
        provider_response = client.post(
            "/providers",
            json={"name": "Test Provider", "base_url": "http://localhost:8080"},
            headers={"Authorization": f"Bearer {token}"},
        )
        provider_id = provider_response.json()["id"]

        # Create employee
        employee_response = client.post(
            f"/employees?company_id={company_id}",
            json={"name": "Test Employee", "role": "Assistant",
                  "provider_connection_id": provider_id, "provider_model_id": "gpt-4"},
            headers={"Authorization": f"Bearer {token}"},
        )
        employee_id = employee_response.json()["id"]

        # Create task
        task_response = client.post(
            f"/tasks?company_id={company_id}",
            json={"title": "Status Task", "prompt": "Test prompt", "employee_id": employee_id},
            headers={"Authorization": f"Bearer {token}"},
        )
        task_id = task_response.json()["id"]

        # First, run the task to get it OUT of queued status
        # We need to mock the provider since we're not providing a real API
        with patch('app.adapters.openai.OpenAIAdapter.chat_completion') as mock_chat:
            mock_chat.return_value = ChatCompletion(
                id="chatcmpl-test",
                object="chat.completion",
                created=1234567890,
                model="gpt-4",
                choices=[{"message": {"content": "Task completed successfully"}}]
            )

            # Run the task - it will succeed and be completed
            run_response = client.post(
                f"/tasks/{task_id}/run?company_id={company_id}",
                headers={"Authorization": f"Bearer {token}"},
            )
            assert run_response.status_code == 200

        # Now the task is completed. Try to run it again - should fail
        response = client.post(
            f"/tasks/{task_id}/run?company_id={company_id}",
            headers={"Authorization": f"Bearer {token}"},
        )

        assert response.status_code == 409
        assert "queued" in response.json()["error"]["message"].lower()