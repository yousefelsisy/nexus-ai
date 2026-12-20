import pytest
import time
from datetime import datetime, timedelta
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.main import app
from app.db import User, RefreshToken, async_session_factory, Base
from app.auth import get_password_hash, hash_token


class TestRegistration:
    def test_register_user_success(self, client):
        response = client.post(
            "/auth/register",
            json={"email": "test@example.com", "password": "securepassword123"},
        )

        assert response.status_code == 200
        data = response.json()
        assert "access_token" in data
        assert data.get("token_type") == "bearer"

    def test_register_duplicate_email(self, client):
        client.post(
            "/auth/register",
            json={"email": "duplicate@example.com", "password": "password123"},
        )

        response = client.post(
            "/auth/register",
            json={"email": "duplicate@example.com", "password": "password456"},
        )

        assert response.status_code == 409

    def test_register_returns_error_envelope(self, client):
        response = client.post(
            "/auth/register",
            json={"email": "test@example.com", "password": "password123"},
        )

        if response.status_code != 200:
            data = response.json()
            assert "error" in data
            assert "code" in data["error"]
            assert "message" in data["error"]
            assert "correlation_id" in data["error"]


class TestLogin:
    def test_login_success(self, client):
        client.post(
            "/auth/register",
            json={"email": "login@example.com", "password": "password123"},
        )

        response = client.post(
            "/auth/login",
            data={"username": "login@example.com", "password": "password123"},
        )

        assert response.status_code == 200
        data = response.json()
        assert "access_token" in data

    def test_login_wrong_password(self, client):
        client.post(
            "/auth/register",
            json={"email": "wrongpass@example.com", "password": "correctpassword"},
        )

        response = client.post(
            "/auth/login",
            data={"username": "wrongpass@example.com", "password": "wrongpassword"},
        )

        assert response.status_code == 401

    def test_login_nonexistent_user(self, client):
        response = client.post(
            "/auth/login",
            data={"username": "nonexistent@example.com", "password": "password123"},
        )

        assert response.status_code == 401


class TestTokenRefresh:
    def test_refresh_token_success(self, client):
        reg_response = client.post(
            "/auth/register",
            json={"email": "refresh@example.com", "password": "password123"},
        )

        access_token = reg_response.json()["access_token"]
        refresh_token = reg_response.json()["refresh_token"]

        response = client.post(
            "/auth/refresh",
            json={"refresh_token": refresh_token},
        )

        assert response.status_code == 200
        data = response.json()
        assert "access_token" in data

    def test_refresh_token_invalid(self, client):
        response = client.post(
            "/auth/refresh",
            json={"refresh_token": "invalid-token"},
        )

        assert response.status_code == 401

    def test_refresh_token_rotation(self, client):
        client.post(
            "/auth/register",
            json={"email": "rotation@example.com", "password": "password123"},
        )

        login_response = client.post(
            "/auth/login",
            data={"username": "rotation@example.com", "password": "password123"},
        )

        refresh_token = login_response.json()["refresh_token"]

        first_refresh = client.post(
            "/auth/refresh",
            json={"refresh_token": refresh_token},
        )
        assert first_refresh.status_code == 200

        second_refresh = client.post(
            "/auth/refresh",
            json={"refresh_token": refresh_token},
        )
        assert second_refresh.status_code == 401


class TestGetCurrentUser:
    def test_auth_me_success(self, client):
        reg_response = client.post(
            "/auth/register",
            json={"email": "me@example.com", "password": "password123"},
        )
        token = reg_response.json()["access_token"]

        response = client.get(
            "/auth/me",
            headers={"Authorization": f"Bearer {token}"},
        )

        assert response.status_code == 200
        data = response.json()
        assert data["email"] == "me@example.com"
        assert "id" in data

    def test_auth_me_no_token(self, client):
        response = client.get("/auth/me")
        assert response.status_code == 401

    def test_auth_me_invalid_token(self, client):
        response = client.get(
            "/auth/me",
            headers={"Authorization": "Bearer invalid-token"},
        )
        assert response.status_code == 401

    def test_auth_me_returns_error_envelope(self, client):
        response = client.get("/auth/me")
        assert response.status_code == 401

        data = response.json()
        assert "error" in data
        assert data["error"]["code"] == "unauthenticated"