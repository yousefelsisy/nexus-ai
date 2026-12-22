# Changelog

All notable changes to NEXUS AI. Versions follow Semantic Versioning;
desktop/backend/frontend versions are kept in lockstep.

## [0.2.1] - 2026-12-22

### Security
- Removed the blanket `null`-origin CORS allowance added in 0.2.0: the
  same-origin build needs no CORS for the phone, and a future
  APK-bundled UI must add an explicit narrow allowance after review.
- LAN security tests: an unpaired device can reach `/health` only;
  private chats/employees/companies reject unauthenticated reads and
  writes, and a pairing token grants nothing until redeemed into a
  session. Loopback stays the default; LAN remains opt-in.

## [0.2.0] - 2026-12-21

### Added
- Mobile pairing for the Android client: stable backend port (NEXUS_PORT,
  default 8000), LAN health/frontend serving, "Pair a phone" QR page with
  5-minute single-use tokens (`nexus://pair?host=…&port=…&token=…`),
  USB/adb-reverse pairing for development, and docs/MOBILE_PAIRING.md.
  New pairing strings added to all 57 locales (English fallback outside
  Arabic, pending native review).

## [0.1.2] — 2026-12-21

### Security
- Desktop dependency overrides clear the remaining Dependabot alerts
  from the electron-builder tree: `tar` 7.5.24 → 8.1.12 (17 high
  advisories, build-time only), `minimatch` 9.0.9/10.2.6 → 11.0.20
  (build-time only), and `semver` 7.7.4 → 7.8.6 (also the copy shipped
  inside `electron-updater`). Electron 45.8.1 → 45.8.2.
- One alert remains open by necessity: `glob` 7.2.3 (moderate,
  build-time only, pulled by `@electron/asar` 3.4.1 and `rimraf` 2.6.3).
  The only fixed release is glob 14, whose API breaks both callers
  (callback removal), so packaging would hang/throw. It runs only while
  packaging, over the app's own folders; revisit when electron-builder
  ships an asar that accepts a fixed glob.
- Backend: declared the `cryptography` dependency the secret store
  already used (pinned 51.0.1 in requirements) and removed the stale
  `jose` hidden import from the PyInstaller spec. `pip-audit` clean.

## [0.1.1] — 2026-12-21

### Fixed
- CI Lint job: backend now has an explicit Ruff configuration and the
  codebase passes it; frontend lint no longer silently skips on failure.
- Frontend tests under Vitest 5 (constructor mocks) and jest-dom v8
  type entry (`@testing-library/jest-dom/vitest`).

### Security
- Replaced unmaintained `python-jose` (known CVEs, pulls vulnerable
  `ecdsa`) with PyJWT for token signing/verification.
- Upgraded FastAPI/Starlette (multiple Starlette CVEs in 0.37.x),
  python-multipart, and pytest (CVE fixed in 9.0.3).

### Changed
- Dependency updates from Dependabot PRs #1–#17 applied and verified
  together: uvicorn, alembic, structlog, httpx, Electron 45,
  electron-builder 26, ESLint 10, Vite 8 / Vitest 5, testing-library,
  and GitHub Actions (checkout/setup-*/artifact actions).
- TypeScript moved to 6.0.3 instead of 7.0.2 (PR #12): typescript-eslint
  does not support TS 7 yet, so 7 would break lint; revisit when it does.

## [0.1.0] — 2026-12-20 (first public release)

### Added
- Virtual companies with departments, ranks, managers and an org chart;
  employees are fully user-defined (role, model, tools, permissions).
- Bring-your-own OpenAI-compatible providers; per-employee model choice;
  provider keys encrypted locally, never shared with team members.
- Tasks with a persistent queue, human approval gates, budgets and cost
  tracking per company/employee; interrupted tasks resume after restart.
- Per-employee tool grants enforced by the backend, sandboxed code
  execution, per-employee skills (vetted import) and private MCP servers
  (backend-isolated per employee).
- Scoped memory (company/employee/task/user) with full-text search,
  injection into tasks, and strict cross-company isolation.
- Interactive 2D and 3D office sharing one layout, live presence from real
  task state, animated seated characters, auto desk assignment.
- Collaboration: owner/admin/member/viewer memberships, single-use invite
  codes, opt-in LAN hosting (localhost by default, never internet-exposed).
- Management workspace: overview dashboard, activity log, notifications
  center, onboarding wizard, command palette (Ctrl+K), dark/light themes,
  task/memory/HR/proposal boards, admin board, private per-employee chat.
- Permission-based employee actions with manager → CEO → owner escalation;
  HR hiring always requires owner approval.
- Desktop app (Electron + bundled backend sidecar): Linux AppImage/.deb,
  Windows NSIS installer via GitHub Actions, close-to-tray background
  running, start-on-login. Installers are unsigned for now.
- UI in 57 languages (638 strings, full key parity, automatic RTL/LTR;
  Arabic is the original). Translations are machine-assisted — native
  speaker review welcome.

### Known limitations
- Sandbox is process-level (rlimits, minimal env, timeout kill); no
  network namespace yet — treat `code.execute` as trusted-code only.
- Free/local models without native tool-calling use a fenced-JSON fallback.
- Windows installer builds only in CI; unsigned (SmartScreen warning).
- Auto-update needs a configured update server.
- mDNS discovery, LAN TLS and operational-transform layout merging are not
  implemented.
