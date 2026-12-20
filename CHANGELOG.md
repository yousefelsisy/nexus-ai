# Changelog

All notable changes to NEXUS AI. Versions follow Semantic Versioning;
desktop/backend/frontend versions are kept in lockstep.

## [0.1.0] — Unreleased (first public release)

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
