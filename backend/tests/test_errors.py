import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.errors import (
    ErrorCodes,
    error_response,
    NexusException,
    UnauthenticatedError,
)


class TestErrorResponse:
    def test_error_response_format(self):
        response = error_response(
            status_code=401,
            code=ErrorCodes.UNAUTHENTICATED,
            message="Invalid credentials",
        )

        assert "error" in response
        assert response["error"]["code"] == "unauthenticated"
        assert response["error"]["message"] == "Invalid credentials"
        assert "correlation_id" in response["error"]
        assert response["error"]["details"] is None

    def test_error_response_with_details(self):
        response = error_response(
            status_code=422,
            code=ErrorCodes.VALIDATION_FAILED,
            message="Validation failed",
            details={"fields": ["email", "password"]},
        )

        assert response["error"]["code"] == "validation_failed"
        assert response["error"]["details"]["fields"] == ["email", "password"]

    def test_unauthenticated_error(self):
        error = UnauthenticatedError("Token expired")

        assert error.code == ErrorCodes.UNAUTHENTICATED
        assert error.status_code == 401
        assert error.message == "Token expired"


class TestErrorHandler:
    def test_401_returns_error_envelope(self):
        client = TestClient(app, base_url="http://127.0.0.1")
        response = client.get("/auth/me")

        assert response.status_code == 401
        data = response.json()

        assert "error" in data
        assert "code" in data["error"]
        assert "message" in data["error"]
        assert "correlation_id" in data["error"]

    def test_404_returns_not_found_code(self, client):
        response = client.get("/nonexistent-endpoint")

        assert response.status_code == 404


@pytest.fixture
def client():
    return TestClient(app, base_url="http://127.0.0.1")