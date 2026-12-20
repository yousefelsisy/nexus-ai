# Windows Build Checklist (audited 2026-12-19)

Status: **Status** Reviewed · Last substantive update 2026-12-19

## Verified on Linux VM
- [x] Fresh venv `pip install -e backend` (main deps only, as CI does) + `from app.main import app` — after fixes below.
- [x] Frontend relative imports case-sensitive clean; no Windows reserved filenames; YAML valid; actionlint clean on both workflows.
- [x] `electron-builder --win dir` packages a real PE32+ `NEXUS AI.exe` (win-unpacked) — config, icon.ico, asar, frontend-dist all pack.
- [x] icon.ico generated multi-size (16–256) from brand icon.png.
- [x] Sidecar binary name/platform logic (`nexus-backend.exe` on win32) + per-platform extraResources filters.

## Bugs found by this audit and fixed
1. `pip install -e backend` failed: setuptools flat-layout found two top-level packages (`app`, `alembic`) → added `[tool.setuptools.packages.find] include=["app*"]`. **CI Windows job would have failed at step 1.**
2. `python-uuid4>=2.0.0` does not exist on PyPI (stdlib uuid is used) → removed. **CI would have failed.**
3. Missing runtime deps in main dependencies (only present locally / in dev extras): `aiosqlite`, `email-validator`, `python-multipart`, `SQLAlchemy[asyncio]` (greenlet) → added. **Sidecar would have crashed on first boot.**
4. Workflow: `/tmp/pyi-build` fallback removed (invalid on Windows), PyInstaller pinned `>=6,<7`, desktop `npm ci`, added sidecar smoke test (boot + `/health`) before packaging.
5. electron-builder: NSIS config (per-user, changeable dir, shortcuts), artifact names without spaces (`NEXUS-AI-Setup-<version>.exe`), `signAndEditExecutable:false` for unsigned builds, win x64 explicit.

## CI-only (cannot verify on Linux)
- [ ] PyInstaller produces `nexus-backend.exe` on windows-latest and smoke test passes there.
- [ ] NSIS installer builds and installs on Windows 10; SmartScreen warning expected (unsigned).
- [ ] Tray/close-to-tray/start-on-login behavior on real Windows.
- [ ] Auto-update (needs update server + signing; deferred ADR-012).

## How to build
Push a `v*` tag or run "Desktop packages" workflow manually; download `nexus-ai-win` artifact. See docs/DESKTOP.md.
