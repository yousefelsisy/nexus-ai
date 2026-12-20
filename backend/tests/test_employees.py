import pytest
from fastapi.testclient import TestClient

from app.main import app


class TestEmployees:
    def test_create_employee_success(self, client):
        # Register user
        client.post(
            "/auth/register",
            json={"email": "employee_user@example.com", "password": "password123"},
        )
        login_response = client.post(
            "/auth/login",
            data={"username": "employee_user@example.com", "password": "password123"},
        )
        token = login_response.json()["access_token"]

        # Create company first
        company_response = client.post(
            "/companies",
            json={"name": "Test Company for Employees", "description": "A test company"},
            headers={"Authorization": f"Bearer {token}"},
        )
        company_id = company_response.json()["id"]

        # Create employee
        response = client.post(
            f"/employees?company_id={company_id}",
            json={
                "name": "John Doe",
                "role": "Software Engineer",
                "system_prompt": "You are a helpful assistant."
            },
            headers={"Authorization": f"Bearer {token}"},
        )

        assert response.status_code == 201
        data = response.json()
        assert data["name"] == "John Doe"
        assert data["role"] == "Software Engineer"
        assert data["system_prompt"] == "You are a helpful assistant."
        assert data["status"] == "active"
        assert data["company_id"] == company_id
        assert "id" in data

    def test_list_employees(self, client):
        # Register and login user
        client.post(
            "/auth/register",
            json={"email": "list_employee@example.com", "password": "password123"},
        )
        login_response = client.post(
            "/auth/login",
            data={"username": "list_employee@example.com", "password": "password123"},
        )
        token = login_response.json()["access_token"]

        # Create company
        company_response = client.post(
            "/companies",
            json={"name": "Employee List Company"},
            headers={"Authorization": f"Bearer {token}"},
        )
        company_id = company_response.json()["id"]

        # Create employees
        client.post(
            f"/employees?company_id={company_id}",
            json={"name": "Alice", "role": "Manager"},
            headers={"Authorization": f"Bearer {token}"},
        )
        client.post(
            f"/employees?company_id={company_id}",
            json={"name": "Bob", "role": "Developer"},
            headers={"Authorization": f"Bearer {token}"},
        )

        # List employees
        response = client.get(
            f"/employees?company_id={company_id}",
            headers={"Authorization": f"Bearer {token}"},
        )

        assert response.status_code == 200
        data = response.json()
        assert len(data) == 2

    def test_get_employee(self, client):
        # Register and login user
        client.post(
            "/auth/register",
            json={"email": "get_employee@example.com", "password": "password123"},
        )
        login_response = client.post(
            "/auth/login",
            data={"username": "get_employee@example.com", "password": "password123"},
        )
        token = login_response.json()["access_token"]

        # Create company
        company_response = client.post(
            "/companies",
            json={"name": "Get Employee Company"},
            headers={"Authorization": f"Bearer {token}"},
        )
        company_id = company_response.json()["id"]

        # Create employee
        create_response = client.post(
            f"/employees?company_id={company_id}",
            json={"name": "Test Employee", "role": "Analyst"},
            headers={"Authorization": f"Bearer {token}"},
        )
        employee_id = create_response.json()["id"]

        # Get employee
        response = client.get(
            f"/employees/{employee_id}?company_id={company_id}",
            headers={"Authorization": f"Bearer {token}"},
        )

        assert response.status_code == 200
        data = response.json()
        assert data["id"] == employee_id
        assert data["name"] == "Test Employee"

    def test_update_employee(self, client):
        # Register and login user
        client.post(
            "/auth/register",
            json={"email": "update_employee@example.com", "password": "password123"},
        )
        login_response = client.post(
            "/auth/login",
            data={"username": "update_employee@example.com", "password": "password123"},
        )
        token = login_response.json()["access_token"]

        # Create company
        company_response = client.post(
            "/companies",
            json={"name": "Update Employee Company"},
            headers={"Authorization": f"Bearer {token}"},
        )
        company_id = company_response.json()["id"]

        # Create employee
        create_response = client.post(
            f"/employees?company_id={company_id}",
            json={"name": "Original Name", "role": "Original Role", "system_prompt": "Original prompt"},
            headers={"Authorization": f"Bearer {token}"},
        )
        employee_id = create_response.json()["id"]

        # Update employee
        response = client.patch(
            f"/employees/{employee_id}?company_id={company_id}",
            json={
                "name": "Updated Name",
                "role": "Updated Role",
                "system_prompt": "Updated prompt"
            },
            headers={"Authorization": f"Bearer {token}"},
        )

        assert response.status_code == 200
        data = response.json()
        assert data["name"] == "Updated Name"
        assert data["role"] == "Updated Role"
        assert data["system_prompt"] == "Updated prompt"

    def test_delete_employee(self, client):
        # Register and login user
        client.post(
            "/auth/register",
            json={"email": "delete_employee@example.com", "password": "password123"},
        )
        login_response = client.post(
            "/auth/login",
            data={"username": "delete_employee@example.com", "password": "password123"},
        )
        token = login_response.json()["access_token"]

        # Create company
        company_response = client.post(
            "/companies",
            json={"name": "Delete Employee Company"},
            headers={"Authorization": f"Bearer {token}"},
        )
        company_id = company_response.json()["id"]

        # Create employee
        create_response = client.post(
            f"/employees?company_id={company_id}",
            json={"name": "To Delete Employee", "role": "Temp"},
            headers={"Authorization": f"Bearer {token}"},
        )
        employee_id = create_response.json()["id"]

        # Delete employee
        response = client.delete(
            f"/employees/{employee_id}?company_id={company_id}",
            headers={"Authorization": f"Bearer {token}"},
        )

        assert response.status_code == 200

        # Verify it's deleted
        get_response = client.get(
            f"/employees/{employee_id}?company_id={company_id}",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert get_response.status_code == 404

    def test_employee_ownership_isolation(self, client):
        # Create user 1 and company
        client.post(
            "/auth/register",
            json={"email": "emp_user1@example.com", "password": "password123"},
        )
        login1 = client.post(
            "/auth/login",
            data={"username": "emp_user1@example.com", "password": "password123"},
        )
        token1 = login1.json()["access_token"]

        company_response = client.post(
            "/companies",
            json={"name": "User1 Company"},
            headers={"Authorization": f"Bearer {token1}"},
        )
        company_id = company_response.json()["id"]

        employee_response = client.post(
            f"/employees?company_id={company_id}",
            json={"name": "User1 Employee", "role": "Developer"},
            headers={"Authorization": f"Bearer {token1}"},
        )
        employee_id = employee_response.json()["id"]

        # Create user 2
        client.post(
            "/auth/register",
            json={"email": "emp_user2@example.com", "password": "password123"},
        )
        login2 = client.post(
            "/auth/login",
            data={"username": "emp_user2@example.com", "password": "password123"},
        )
        token2 = login2.json()["access_token"]

        # User 2 cannot access User 1's employee
        response = client.get(
            f"/employees/{employee_id}?company_id={company_id}",
            headers={"Authorization": f"Bearer {token2}"},
        )

        assert response.status_code == 404

    def test_employee_with_provider_and_model(self, client):
        # Register and login user
        client.post(
            "/auth/register",
            json={"email": "emp_provider@example.com", "password": "password123"},
        )
        login_response = client.post(
            "/auth/login",
            data={"username": "emp_provider@example.com", "password": "password123"},
        )
        token = login_response.json()["access_token"]

        # Create company
        company_response = client.post(
            "/companies",
            json={"name": "Employee Provider Company"},
            headers={"Authorization": f"Bearer {token}"},
        )
        company_id = company_response.json()["id"]

        # Create provider
        provider_response = client.post(
            "/providers",
            json={
                "name": "Test Provider",
                "base_url": "http://localhost:8080",
                "secret": "test-api-key"
            },
            headers={"Authorization": f"Bearer {token}"},
        )
        provider_id = provider_response.json()["id"]

        # Create employee with provider and model
        response = client.post(
            f"/employees?company_id={company_id}",
            json={
                "name": "AI Employee",
                "role": "Assistant",
                "provider_connection_id": provider_id,
                "provider_model_id": "gpt-4",
                "system_prompt": "You are a helpful AI assistant."
            },
            headers={"Authorization": f"Bearer {token}"},
        )

        assert response.status_code == 201
        data = response.json()
        assert data["provider_connection_id"] == provider_id
        assert data["provider_model_id"] == "gpt-4"