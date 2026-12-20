import pytest
from fastapi.testclient import TestClient

from app.main import app


class TestProviders:
    def test_create_provider_success(self, client):
        # Register user
        client.post(
            "/auth/register",
            json={"email": "provider_user@example.com", "password": "password123"},
        )
        login_response = client.post(
            "/auth/login",
            data={"username": "provider_user@example.com", "password": "password123"},
        )
        token = login_response.json()["access_token"]

        # Create provider
        response = client.post(
            "/providers",
            json={
                "name": "Test Provider",
                "base_url": "http://localhost:8080",
                "secret": "test-api-key"
            },
            headers={"Authorization": f"Bearer {token}"},
        )

        assert response.status_code == 201
        data = response.json()
        assert data["name"] == "Test Provider"
        assert data["base_url"] == "http://localhost:8080"
        assert data["status"] == "untested"
        assert data["has_secret"] == True

    def test_list_providers(self, client):
        # Register user
        client.post(
            "/auth/register",
            json={"email": "list_provider@example.com", "password": "password123"},
        )
        login_response = client.post(
            "/auth/login",
            data={"username": "list_provider@example.com", "password": "password123"},
        )
        token = login_response.json()["access_token"]

        # Create provider
        client.post(
            "/providers",
            json={"name": "Provider 1", "base_url": "http://localhost:8080"},
            headers={"Authorization": f"Bearer {token}"},
        )

        # List providers
        response = client.get(
            "/providers",
            headers={"Authorization": f"Bearer {token}"},
        )

        assert response.status_code == 200
        data = response.json()
        assert len(data) == 1
        assert data[0]["name"] == "Provider 1"

    def test_get_provider(self, client):
        # Register user
        client.post(
            "/auth/register",
            json={"email": "get_provider@example.com", "password": "password123"},
        )
        login_response = client.post(
            "/auth/login",
            data={"username": "get_provider@example.com", "password": "password123"},
        )
        token = login_response.json()["access_token"]

        # Create provider
        create_response = client.post(
            "/providers",
            json={"name": "Get Provider Test", "base_url": "http://localhost:8080"},
            headers={"Authorization": f"Bearer {token}"},
        )
        provider_id = create_response.json()["id"]

        # Get provider
        response = client.get(
            f"/providers/{provider_id}",
            headers={"Authorization": f"Bearer {token}"},
        )

        assert response.status_code == 200
        data = response.json()
        assert data["id"] == provider_id
        assert data["name"] == "Get Provider Test"

    def test_update_provider(self, client):
        # Register user
        client.post(
            "/auth/register",
            json={"email": "update_provider@example.com", "password": "password123"},
        )
        login_response = client.post(
            "/auth/login",
            data={"username": "update_provider@example.com", "password": "password123"},
        )
        token = login_response.json()["access_token"]

        # Create provider
        create_response = client.post(
            "/providers",
            json={"name": "Original Name", "base_url": "http://localhost:8080"},
            headers={"Authorization": f"Bearer {token}"},
        )
        provider_id = create_response.json()["id"]

        # Update provider
        response = client.patch(
            f"/providers/{provider_id}",
            json={"name": "Updated Name", "status": "active"},
            headers={"Authorization": f"Bearer {token}"},
        )

        assert response.status_code == 200
        data = response.json()
        assert data["name"] == "Updated Name"
        assert data["status"] == "active"

    def test_delete_provider(self, client):
        # Register user
        client.post(
            "/auth/register",
            json={"email": "delete_provider@example.com", "password": "password123"},
        )
        login_response = client.post(
            "/auth/login",
            data={"username": "delete_provider@example.com", "password": "password123"},
        )
        token = login_response.json()["access_token"]

        # Create provider
        create_response = client.post(
            "/providers",
            json={"name": "To Delete", "base_url": "http://localhost:8080"},
            headers={"Authorization": f"Bearer {token}"},
        )
        provider_id = create_response.json()["id"]

        # Delete provider
        response = client.delete(
            f"/providers/{provider_id}",
            headers={"Authorization": f"Bearer {token}"},
        )

        assert response.status_code == 200

        # Verify it's deleted
        get_response = client.get(
            f"/providers/{provider_id}",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert get_response.status_code == 404

    def test_provider_ownership_isolation(self, client):
        # Create user 1 and provider
        client.post(
            "/auth/register",
            json={"email": "provider_user1@example.com", "password": "password123"},
        )
        login1 = client.post(
            "/auth/login",
            data={"username": "provider_user1@example.com", "password": "password123"},
        )
        token1 = login1.json()["access_token"]

        provider_response = client.post(
            "/providers",
            json={"name": "User1 Provider", "base_url": "http://localhost:8080"},
            headers={"Authorization": f"Bearer {token1}"},
        )
        provider_id = provider_response.json()["id"]

        # Create user 2
        client.post(
            "/auth/register",
            json={"email": "provider_user2@example.com", "password": "password123"},
        )
        login2 = client.post(
            "/auth/login",
            data={"username": "provider_user2@example.com", "password": "password123"},
        )
        token2 = login2.json()["access_token"]

        # User 2 cannot access User 1's provider
        response = client.get(
            f"/providers/{provider_id}",
            headers={"Authorization": f"Bearer {token2}"},
        )

        assert response.status_code == 404