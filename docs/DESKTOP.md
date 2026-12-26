# NEXUS AI Desktop (Phase 8)

Electron shell (`desktop/`) wrapping the frontend (English by default,
57 UI languages with RTL support), with
the FastAPI backend bundled as a PyInstaller sidecar (`nexus-backend`).
Shell decision: ADR-013 in `docs/DECISIONS.md` (Electron now; Tauri remains a
drop-in future option because frontend+sidecar are shell-agnostic).

## How it runs

1. Shell takes a single-instance lock (second launch focuses the window).
2. Shell picks the stable backend port (`NEXUS_PORT`, default **8000**;
   a free port only if that one is taken), logs it, and spawns the sidecar
   with:
   - `NEXUS_DATA_DIR` = `<userData>/data` (SQLite DB, encrypted secret store,
     persisted JWT secret — created on first run, kept across upgrades)
   - `NEXUS_FRONTEND_DIST` = bundled frontend build (served same-origin by
     the backend, so the UI calls relative API paths)
   - `NEXUS_PORT`, `NEXUS_HOST=127.0.0.1` (LAN only if `NEXUS_LAN=1`, which
     binds 0.0.0.0 — local network only, never port-forward)
3. Shell waits for `NEXUS_BACKEND_READY` / `GET /health`, opens the window at
   `http://127.0.0.1:<port>/`. Backend logs: `<userData>/logs/backend.log`.
4. Quit (window/tray) terminates the sidecar.

## Reach it from a phone on the same Wi-Fi (LAN, fixed port)

Launch the desktop app with LAN mode and the fixed port, then open
`http://PC_IP:8000/` on the phone (same UI and data; sign-in still
required, and `GET /health` answers on the LAN). Allow the app through
the OS firewall on private networks only; never port-forward it to the
internet. See `docs/MOBILE_PAIRING.md` for QR pairing.

```bash
# Linux / macOS
NEXUS_LAN=1 NEXUS_PORT=8000 ./NEXUS-AI-<version>-x86_64.AppImage
```

```powershell
# Windows (PowerShell)
$env:NEXUS_LAN = "1"; $env:NEXUS_PORT = "8000"; & ".\NEXUS AI.exe"
```

## Build locally (Linux)

```bash
make package        # frontend build + PyInstaller sidecar + AppImage/.deb
ls desktop/dist/    # NEXUS-AI-<version>-x86_64.AppImage, NEXUS-AI-<version>-amd64.deb
```

## Windows installer

A Windows `.exe` cannot be built on the Linux VM. Two options:

- **GitHub Actions (recommended):** push a `v*` tag or run the
  "Desktop packages" workflow manually (`.github/workflows/desktop.yml`).
  The `windows-latest` job produces the NSIS installer artifact
  `nexus-ai-win`; the Ubuntu job produces AppImage/.deb.
- **On a Windows 10 machine:** install Python 3.12 + Node 22, then:
  `py -m venv backend\.venv`, `backend\.venv\Scripts\pip install -e backend pyinstaller`,
  build frontend with `VITE_API_BASE=` empty, run PyInstaller with
  `packaging\backend\nexus-backend.spec --distpath desktop\sidecar`,
  then in `desktop\`: `npm ci` and `npx electron-builder --win nsis --publish never`.

## Auto-update & signing (honest status)

- Auto-update code is wired (electron-updater, generic provider) but
  **inactive** until `NEXUS_UPDATE_URL` points at a real update server
  hosting `latest.yml` + installers. No update server exists yet.
- Installers are **unsigned**. Windows SmartScreen will warn on first run;
  Linux packages install without signature checks. Code signing needs a
  paid certificate (deferred with pricing, ADR-012). Verify downloads by
  SHA256 checksum published alongside releases.

## Data locations

| OS | Data dir |
|----|----------|
| Windows | `%APPDATA%\NEXUS AI\data` |
| Linux | `~/.config/NEXUS AI/data` |

Contains `nexus.db`, `secrets.json` + `secret.key` (encrypted provider
keys), `jwt.secret`. Back up this folder to back up everything.

## Background running
Closing the window minimizes NEXUS AI to the tray by default: the backend and task queue keep running and in-progress tasks continue. Only "إنهاء NEXUS AI نهائيًا" (Quit) in the tray menu stops the app fully. Tray menu also toggles close-to-tray and start-on-login (persisted in userData/settings.json). On startup, interrupted running tasks are re-queued and queued tasks resume automatically; all data persists in the local database. In web/dev mode the backend keeps running as long as its process runs.
