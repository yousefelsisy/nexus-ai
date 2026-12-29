# Makefile for NEXUS AI - Local-first platform for virtual companies
# Usage: make [target]

.PHONY: help install backend-install frontend-install dev dev-lan test test-backend test-frontend test-desktop lint backend-lint frontend-lint clean build backend-start frontend-start stop health package package-frontend package-sidecar

# Default target
help:
	@echo "NEXUS AI - Available commands:"
	@echo "  make install      - Install all dependencies (backend + frontend)"
	@echo "  make dev          - Start development servers (backend uvicorn + frontend vite)"
	@echo "  make test         - Run all tests (backend pytest + frontend vitest + desktop node)"
	@echo "  make test-backend - Run backend tests only"
	@echo "  make test-frontend - Run frontend tests only"
	@echo "  make test-desktop - Run desktop shell tests only"
	@echo "  make lint         - Run linting for all code"
	@echo "  make build        - Build frontend for production"
	@echo "  make clean        - Clean build artifacts and node_modules"
	@echo "  make backend-start  - Start backend server only (port 8000)"
	@echo "  make frontend-start - Start frontend server only (port 5173)"
	@echo "  make dev-lan      - LAN hosting (local network only)"
	@echo "  make package      - Build Linux desktop packages"
	@echo "  make health       - Check backend health endpoint"

# Install dependencies
install: backend-install frontend-install

backend-install:
	@echo "Installing backend dependencies..."
	cd backend && python3 -m venv .venv && .venv/bin/pip install -e ".[dev]"

frontend-install:
	@echo "Installing frontend dependencies..."
	cd frontend && npm ci

# Development servers
dev:
	@echo "Backend:  http://127.0.0.1:8000"
	@echo "Frontend: http://127.0.0.1:5173  (Ctrl+C stops both)"
	@trap 'kill 0' INT TERM EXIT; \
	(cd backend && .venv/bin/uvicorn app.main:app --no-proxy-headers --host 127.0.0.1 --port 8000 --reload) & \
	(cd frontend && npx vite --host 127.0.0.1 --port 5173) & \
	wait

backend-start:
	@echo "Starting backend server on 127.0.0.1:8000..."
	cd backend && .venv/bin/uvicorn app.main:app --no-proxy-headers --host 127.0.0.1 --port 8000 --reload

# LAN hosting (Phase 6): serves team members on the local network.
# WARNING: LAN only. Never port-forward to the public internet.
dev-lan:
	@echo "WARNING: LAN mode - backend+frontend bind 0.0.0.0 (local network only)."
	@echo "Never port-forward these ports to the public internet."
	@trap 'kill 0' INT TERM EXIT; \
	(cd backend && NEXUS_LAN=1 NEXUS_HOST=0.0.0.0 NEXUS_PORT=8000 .venv/bin/uvicorn app.main:app --no-proxy-headers --host 0.0.0.0 --port 8000) & \
	(cd frontend && npx vite --host 0.0.0.0 --port 5173) & \
	wait

frontend-start:
	@echo "Starting frontend dev server on 127.0.0.1:5173..."
	cd frontend && npx vite --host 127.0.0.1 --port 5173

# Stop servers (use Ctrl+C in their respective terminals)
stop:
	@echo "Press Ctrl+C to stop the currently running server"

# Run tests
test: test-backend test-frontend test-desktop

test-backend:
	@echo "Running backend tests..."
	cd backend && .venv/bin/pytest tests/ -v --tb=short

test-frontend:
	@echo "Running frontend tests..."
	cd frontend && npx vitest run

test-desktop:
	@echo "Running desktop tests..."
	cd desktop && npm test

# Run linting
lint: backend-lint frontend-lint

backend-lint:
	@echo "Running backend linting..."
	cd backend && .venv/bin/ruff check app/

frontend-lint:
	@echo "Running frontend linting..."
	cd frontend && npm run lint

# Build frontend
build:
	@echo "Building frontend..."
	cd frontend && npm run build

# Clean artifacts
clean:
	@echo "Cleaning build artifacts..."
	rm -rf frontend/dist desktop/dist desktop/sidecar
	rm -rf backend/.pytest_cache
	rm -rf frontend/node_modules/.vite
	find . -type d -name "__pycache__" -exec rm -rf {} + 2>/dev/null || true
	find . -type d -name ".vite" -exec rm -rf {} + 2>/dev/null || true

# Health check
health:
	@echo "Checking backend health..."
	curl -s http://127.0.0.1:8000/health || echo "Backend not running"
# Phase 8 desktop packaging (Electron + PyInstaller sidecar)
package: package-frontend package-sidecar
	cd desktop && npm ci --no-audit --no-fund && npx electron-builder --linux AppImage deb --publish never
	@ls -lh desktop/dist/

package-frontend:
	cd frontend && VITE_API_BASE= npm run build

package-sidecar:
	backend/.venv/bin/pyinstaller packaging/backend/nexus-backend.spec --noconfirm --distpath desktop/sidecar --workpath /tmp/pyi-build
