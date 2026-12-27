import pytest
from fastapi.testclient import TestClient

from app.main import app


class TestCompanies:
    def test_create_company_success(self, client):
        # Register user first
        client.post(
            "/auth/register",
            json={"email": "company_user@example.com", "password": "password123"},
        )

        # Login
        login_response = client.post(
            "/auth/login",
            data={"username": "company_user@example.com", "password": "password123"},
        )
        token = login_response.json()["access_token"]

        # Create company
        response = client.post(
            "/companies",
            json={"name": "Test Company", "description": "A test company"},
            headers={"Authorization": f"Bearer {token}"},
        )

        assert response.status_code == 201
        data = response.json()
        assert data["name"] == "Test Company"
        assert data["description"] == "A test company"
        assert data["status"] == "active"
        assert "id" in data

    def test_list_companies(self, client):
        # Register and login user
        client.post(
            "/auth/register",
            json={"email": "list_company@example.com", "password": "password123"},
        )
        login_response = client.post(
            "/auth/login",
            data={"username": "list_company@example.com", "password": "password123"},
        )
        token = login_response.json()["access_token"]

        # Create company
        client.post(
            "/companies",
            json={"name": "Company 1"},
            headers={"Authorization": f"Bearer {token}"},
        )

        # List companies
        response = client.get(
            "/companies",
            headers={"Authorization": f"Bearer {token}"},
        )

        assert response.status_code == 200
        data = response.json()
        assert len(data) == 1
        assert data[0]["name"] == "Company 1"

    def test_get_company(self, client):
        # Register and login user
        client.post(
            "/auth/register",
            json={"email": "get_company@example.com", "password": "password123"},
        )
        login_response = client.post(
            "/auth/login",
            data={"username": "get_company@example.com", "password": "password123"},
        )
        token = login_response.json()["access_token"]

        # Create company
        create_response = client.post(
            "/companies",
            json={"name": "Get Company Test"},
            headers={"Authorization": f"Bearer {token}"},
        )
        company_id = create_response.json()["id"]

        # Get company
        response = client.get(
            f"/companies/{company_id}",
            headers={"Authorization": f"Bearer {token}"},
        )

        assert response.status_code == 200
        data = response.json()
        assert data["id"] == company_id
        assert data["name"] == "Get Company Test"

    def test_update_company(self, client):
        # Register and login user
        client.post(
            "/auth/register",
            json={"email": "update_company@example.com", "password": "password123"},
        )
        login_response = client.post(
            "/auth/login",
            data={"username": "update_company@example.com", "password": "password123"},
        )
        token = login_response.json()["access_token"]

        # Create company
        create_response = client.post(
            "/companies",
            json={"name": "Original Name", "description": "Original desc"},
            headers={"Authorization": f"Bearer {token}"},
        )
        company_id = create_response.json()["id"]

        # Update company
        response = client.patch(
            f"/companies/{company_id}",
            json={"name": "Updated Name", "description": "Updated desc"},
            headers={"Authorization": f"Bearer {token}"},
        )

        assert response.status_code == 200
        data = response.json()
        assert data["name"] == "Updated Name"
        assert data["description"] == "Updated desc"

    def test_archive_company(self, client):
        # Register and login user
        client.post(
            "/auth/register",
            json={"email": "archive_company@example.com", "password": "password123"},
        )
        login_response = client.post(
            "/auth/login",
            data={"username": "archive_company@example.com", "password": "password123"},
        )
        token = login_response.json()["access_token"]

        # Create company
        create_response = client.post(
            "/companies",
            json={"name": "To Archive"},
            headers={"Authorization": f"Bearer {token}"},
        )
        company_id = create_response.json()["id"]

        # Archive company (soft; DELETE is the hard delete)
        response = client.post(
            f"/companies/{company_id}/archive",
            headers={"Authorization": f"Bearer {token}"},
        )

        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "archived"

    def test_company_ownership_isolation(self, client):
        # Create user 1 and company
        client.post(
            "/auth/register",
            json={"email": "user1@example.com", "password": "password123"},
        )
        login1 = client.post(
            "/auth/login",
            data={"username": "user1@example.com", "password": "password123"},
        )
        token1 = login1.json()["access_token"]

        company_response = client.post(
            "/companies",
            json={"name": "User1 Company"},
            headers={"Authorization": f"Bearer {token1}"},
        )
        company_id = company_response.json()["id"]

        # Create user 2
        client.post(
            "/auth/register",
            json={"email": "user2@example.com", "password": "password123"},
        )
        login2 = client.post(
            "/auth/login",
            data={"username": "user2@example.com", "password": "password123"},
        )
        token2 = login2.json()["access_token"]

        # User 2 cannot access User 1's company
        response = client.get(
            f"/companies/{company_id}",
            headers={"Authorization": f"Bearer {token2}"},
        )

        assert response.status_code == 404

    def test_company_not_found(self, client):
        client.post(
            "/auth/register",
            json={"email": "notfound@example.com", "password": "password123"},
        )
        login_response = client.post(
            "/auth/login",
            data={"username": "notfound@example.com", "password": "password123"},
        )
        token = login_response.json()["access_token"]

        response = client.get(
            "/companies/nonexistent-id",
            headers={"Authorization": f"Bearer {token}"},
        )

        assert response.status_code == 404