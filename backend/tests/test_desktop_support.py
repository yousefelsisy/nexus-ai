"""Tests for desktop packaging support."""

import os
import sys
import tempfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app import secret_store

# Add packaging/backend to path for nexus_backend tests
sys.path.insert(0, str(Path(__file__).parent.parent.parent / "packaging" / "backend"))
import nexus_backend


class TestSecretStoreEnvDir:
    """Tests for NEXUS_SECRET_DIR environment variable support."""

    def test_secret_store_respects_env_dir(self, monkeypatch):
        """Test that secret store uses NEXUS_SECRET_DIR when set."""
        with tempfile.TemporaryDirectory() as tmpdir:
            secret_dir = Path(tmpdir) / "custom-secrets"
            monkeypatch.setenv("NEXUS_SECRET_DIR", str(secret_dir))

            # Force re-read of the secret dir by clearing module cache if needed
            # Store a secret
            secret_store.reset_key_cache()
            secret_store.store_secret("test-ref", "test-value")

            # Check files were created in the custom directory
            assert (secret_dir / "secrets.json").exists()
            assert (secret_dir / "secret.key").exists()

            # Retrieve the secret
            value = secret_store.retrieve_secret("test-ref")
            assert value == "test-value"

    def test_secret_store_default_dir(self, monkeypatch):
        """Test that secret store defaults to ~/.nexus-ai when env not set."""
        with tempfile.TemporaryDirectory() as tmpdir:
            # Mock home directory
            monkeypatch.setenv("HOME", tmpdir)
            # Ensure NEXUS_SECRET_DIR is not set
            monkeypatch.delenv("NEXUS_SECRET_DIR", raising=False)

            # Need to reimport to pick up new HOME
            import importlib
            import app.secret_store as secret_store_module
            importlib.reload(secret_store_module)

            secret_store_module.store_secret("test-ref", "test-value")

            default_dir = Path(tmpdir) / ".nexus-ai"
            assert (default_dir / "secrets.json").exists()
            assert (default_dir / "secret.key").exists()

            value = secret_store_module.retrieve_secret("test-ref")
            assert value == "test-value"

    def test_secret_key_permissions(self, monkeypatch):
        """Test that secret.key has 0600 permissions."""
        with tempfile.TemporaryDirectory() as tmpdir:
            secret_dir = Path(tmpdir) / "custom-secrets"
            monkeypatch.setenv("NEXUS_SECRET_DIR", str(secret_dir))

            secret_store.reset_key_cache()
            secret_store.store_secret("test-ref", "test-value")

            key_file = secret_dir / "secret.key"
            assert key_file.exists()
            # Check permissions are 0600 (owner read/write only)
            assert oct(key_file.stat().st_mode)[-3:] == "600"

    def test_secrets_json_permissions(self, monkeypatch):
        """Test that secrets.json has 0600 permissions."""
        with tempfile.TemporaryDirectory() as tmpdir:
            secret_dir = Path(tmpdir) / "custom-secrets"
            monkeypatch.setenv("NEXUS_SECRET_DIR", str(secret_dir))

            secret_store.reset_key_cache()
            secret_store.store_secret("test-ref", "test-value")

            secrets_file = secret_dir / "secrets.json"
            assert secrets_file.exists()
            # Check permissions are 0600 (owner read/write only)
            assert oct(secrets_file.stat().st_mode)[-3:] == "600"


class TestFrontendServing:
    """Tests for serving built frontend from NEXUS_FRONTEND_DIST."""

    def create_test_dist(self, tmpdir: Path) -> Path:
        """Create a minimal test frontend dist directory."""
        dist = tmpdir / "dist"
        dist.mkdir()
        assets = dist / "assets"
        assets.mkdir()
        (assets / "app.js").write_text("console.log('test');")
        (assets / "style.css").write_text("body {}")
        (dist / "index.html").write_text("<html><body>Test App</body></html>")
        (dist / "sw.js").write_text("self.addEventListener('fetch', () => {})")
        (dist / "manifest.webmanifest").write_text('{"name": "NEXUS AI", "lang": "en"}')
        return dist

    def test_static_assets_served(self, monkeypatch):
        """Test that /assets/* serves static files from dist."""
        with tempfile.TemporaryDirectory() as tmpdir:
            dist = self.create_test_dist(Path(tmpdir))
            monkeypatch.setenv("NEXUS_FRONTEND_DIST", str(dist))

            # Reimport app to pick up new env
            import importlib
            import app.main as main_module
            importlib.reload(main_module)

            client = TestClient(main_module.app, base_url="http://127.0.0.1")

            response = client.get("assets/app.js")
            assert response.status_code == 200
            assert response.text == "console.log('test');"

    def test_index_served_at_root(self, monkeypatch):
        """Test that GET / returns index.html."""
        with tempfile.TemporaryDirectory() as tmpdir:
            dist = self.create_test_dist(Path(tmpdir))
            monkeypatch.setenv("NEXUS_FRONTEND_DIST", str(dist))

            import importlib
            import app.main as main_module
            importlib.reload(main_module)

            client = TestClient(main_module.app, base_url="http://127.0.0.1")

            response = client.get("/")
            assert response.status_code == 200
            assert "Test App" in response.text

    def test_spa_fallback_for_non_api_paths(self, monkeypatch):
        """Test that non-API paths fall back to index.html (SPA routing)."""
        with tempfile.TemporaryDirectory() as tmpdir:
            dist = self.create_test_dist(Path(tmpdir))
            monkeypatch.setenv("NEXUS_FRONTEND_DIST", str(dist))

            import importlib
            import app.main as main_module
            importlib.reload(main_module)

            client = TestClient(main_module.app, base_url="http://127.0.0.1")

            # These should all return index.html
            for path in ["dashboard", "settings", "company/123", "team/456"]:
                response = client.get(path)
                assert response.status_code == 200, f"Failed for {path}"
                assert "Test App" in response.text

    def test_root_files_served_as_themselves(self, monkeypatch):
        """sw.js/manifest must not fall back to index.html (PWA broke)."""
        with tempfile.TemporaryDirectory() as tmpdir:
            dist = self.create_test_dist(Path(tmpdir))
            monkeypatch.setenv("NEXUS_FRONTEND_DIST", str(dist))
            import importlib
            import app.main as main_module
            importlib.reload(main_module)
            client = TestClient(main_module.app, base_url="http://127.0.0.1")
            r = client.get("/sw.js")
            assert r.status_code == 200 and "addEventListener" in r.text
            assert "javascript" in r.headers["content-type"]
            r = client.get("/manifest.webmanifest")
            assert r.status_code == 200 and r.json()["lang"] == "en"
            # Traversal outside dist never serves files
            r = client.get("/../pyproject.toml")
            assert "nexus" not in r.text.lower() or "Test App" in r.text

    def test_api_routes_still_work(self, monkeypatch):
        """Test that API routes have priority and return 404 for unknown."""
        with tempfile.TemporaryDirectory() as tmpdir:
            dist = self.create_test_dist(Path(tmpdir))
            monkeypatch.setenv("NEXUS_FRONTEND_DIST", str(dist))

            import importlib
            import app.main as main_module
            importlib.reload(main_module)

            client = TestClient(main_module.app, base_url="http://127.0.0.1")

            # Known API routes should work (or return proper auth errors)
            response = client.get("/health")
            assert response.status_code == 200
            assert response.json()["status"] == "healthy"

            # Unknown API-like paths should 404 with JSON
            response = client.get("api/unknown")
            assert response.status_code == 404
            assert response.headers["content-type"] == "application/json"

            response = client.get("auth/unknown")
            assert response.status_code == 404
            assert response.headers["content-type"] == "application/json"

    def test_health_endpoint_priority(self, monkeypatch):
        """Test that /health returns JSON, not index.html."""
        with tempfile.TemporaryDirectory() as tmpdir:
            dist = self.create_test_dist(Path(tmpdir))
            monkeypatch.setenv("NEXUS_FRONTEND_DIST", str(dist))

            import importlib
            import app.main as main_module
            importlib.reload(main_module)

            client = TestClient(main_module.app, base_url="http://127.0.0.1")

            response = client.get("/health")
            assert response.status_code == 200
            assert response.headers["content-type"] == "application/json"
            assert response.json()["status"] == "healthy"

    def test_no_frontend_dist_no_crash(self, monkeypatch):
        """Test that app works normally when NEXUS_FRONTEND_DIST is not set."""
        monkeypatch.delenv("NEXUS_FRONTEND_DIST", raising=False)

        import importlib
        import app.main as main_module
        importlib.reload(main_module)

        client = TestClient(main_module.app, base_url="http://127.0.0.1")

        response = client.get("/health")
        assert response.status_code == 200
        assert response.json()["status"] == "healthy"

        # Root should 404 since no frontend
        response = client.get("/")
        assert response.status_code == 404

    def test_invalid_frontend_dist_no_crash(self, monkeypatch):
        """Test that app works when NEXUS_FRONTEND_DIST points to non-existent dir."""
        monkeypatch.setenv("NEXUS_FRONTEND_DIST", "/nonexistent/path")

        import importlib
        import app.main as main_module
        importlib.reload(main_module)

        client = TestClient(main_module.app, base_url="http://127.0.0.1")

        response = client.get("/health")
        assert response.status_code == 200

        response = client.get("/")
        assert response.status_code == 404

    def test_frontend_dist_without_assets(self, monkeypatch):
        """Test that app works when dist exists but has no assets dir."""
        with tempfile.TemporaryDirectory() as tmpdir:
            dist = Path(tmpdir) / "dist"
            dist.mkdir()
            (dist / "index.html").write_text("<html><body>No Assets</body></html>")
            monkeypatch.setenv("NEXUS_FRONTEND_DIST", str(dist))

            import importlib
            import app.main as main_module
            importlib.reload(main_module)

            client = TestClient(main_module.app, base_url="http://127.0.0.1")

            response = client.get("/")
            assert response.status_code == 200
            assert "No Assets" in response.text

            # /assets should 404
            response = client.get("assets/app.js")
            assert response.status_code == 404


class TestNexusBackendEntrypoint:
    """Tests for the nexus_backend.py sidecar entrypoint."""

    def _load(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location(
            "nexus_backend", Path(__file__).resolve().parents[2] / "packaging" / "backend" / "nexus_backend.py")
        mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)
        return mod

    def test_check_flag(self, capsys):
        mod = self._load()
        assert mod.main(["--check"]) == 0
        assert "NEXUS AI Backend" in capsys.readouterr().out

    def test_prepare_env_custom(self, tmp_path, monkeypatch):
        mod = self._load()
        monkeypatch.setenv("NEXUS_DATA_DIR", str(tmp_path))
        import socket

        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            free_port = sock.getsockname()[1]
        monkeypatch.setenv("NEXUS_PORT", str(free_port))
        monkeypatch.delenv("SECRET_KEY", raising=False)
        host, port, data = mod.prepare_env()
        assert (host, port) == ("127.0.0.1", free_port)
        assert (tmp_path / "jwt.secret").exists()
        assert oct((tmp_path / "jwt.secret").stat().st_mode)[-3:] == "600"
        first = (tmp_path / "jwt.secret").read_text()
        monkeypatch.delenv("SECRET_KEY", raising=False)
        mod.prepare_env()
        assert (tmp_path / "jwt.secret").read_text() == first  # reused

    def test_prepare_env_auto_port(self, tmp_path, monkeypatch):
        mod = self._load()
        monkeypatch.setenv("NEXUS_DATA_DIR", str(tmp_path))
        monkeypatch.delenv("NEXUS_PORT", raising=False)
        _, port, _ = mod.prepare_env()
        assert port > 0
