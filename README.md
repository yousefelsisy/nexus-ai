# NEXUS AI

[![CI](https://github.com/yousefelsisy/nexus-ai/actions/workflows/ci.yml/badge.svg)](https://github.com/yousefelsisy/nexus-ai/actions/workflows/ci.yml)
[![Desktop packages](https://github.com/yousefelsisy/nexus-ai/actions/workflows/desktop.yml/badge.svg)](https://github.com/yousefelsisy/nexus-ai/actions/workflows/desktop.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

**English** | [العربية](README.ar.md)

**NEXUS AI** is a local-first platform for creating and operating virtual
companies staffed by configurable AI employees (agents). You create one or
more companies, design each company's virtual office, hire AI employees,
define their roles and reporting lines, connect AI providers, pick a model
per employee, grant tools and permissions, assign work, and watch activity
from a management dashboard and an interactive 2D/3D office.

It is **not** a chatbot with several personas, and the 3D office is **not**
the core. The core is an extensible company-and-agent operating system; the
office is one interface onto it. Everything is user-defined — no fixed
company type, department list, employee count, or set of job titles. Your
data, company memory, and provider keys stay on your own machine.

> Status: early development (v0.10.0). Phases 0–8 are implemented:
> foundation, companies/employees/tasks, approvals & budgets, tools/MCP/
> sandbox, memory, 2D office, collaboration/LAN, 3D office, and desktop
> packaging — plus live meetings, autonomous workday schedules with a
> morning report, a skills/templates marketplace, visual memory, decision
> simulation, mobile QR pairing, and a clean, resizable office where the
> user places their own decor.

**Which file do I download?** On the
[latest release page](https://github.com/yousefelsisy/nexus-ai/releases/latest),
under **Assets**: Windows → the `.exe` installer. Linux (Ubuntu/Debian) →
the `.deb` to install, or the `.AppImage` to run directly with no
installation. `SHA256SUMS.txt` is only for verifying file integrity —
you don't run it. The source code is attached to every release as
**`nexus-ai-vX.Y.Z-source.zip`** (also under **Assets**).

## Screenshots

![Overview dashboard](screenshots/overview.png)

| 2D office | 3D office |
|---|---|
| ![2D office](screenshots/office-2d.png) | ![3D office](screenshots/office-3d.png) |

| Projects | GitHub Skills Store |
|---|---|
| ![Projects](screenshots/projects.png) | ![GitHub Skills Store](screenshots/skills-store.png) |

| Updates & Backup | Local Network |
|---|---|
| ![Updates & Backup](screenshots/updates-backup.png) | ![Local Network](screenshots/local-network.png) |

## Features

- **Virtual companies & org structure** — companies, departments, employees
  with roles, managers, and hiring flows; nothing is hardcoded.
- **Bring your own provider** — connect OpenAI-compatible APIs and local
  gateways (e.g. Ollama, vLLM, or similar); choose a model per employee.
  Provider keys are stored encrypted locally and never sent to team members.
- **Tasks with guardrails** — persistent task queue, human approvals,
  budgets and cost tracking per company/employee.
- **Tools, skills & MCP** — per-employee tool grants and permissions
  enforced by the backend, sandboxed code execution, per-employee skills,
  and MCP server connections.
- **Scoped memory** — company/employee/task/user memory with full-text
  search, injection into tasks, and strict cross-company isolation.
- **2D & 3D office** — rooms, desks and zones with live presence from real
  task state; both views share one layout.
- **Collaboration** — owner/admin/member/viewer memberships, single-use
  invite codes, and opt-in LAN hosting for your local network.
- **Desktop app** — Electron shell with the backend bundled as a sidecar;
  Linux AppImage/.deb and a Windows installer built by GitHub Actions.
- **Multi-language UI** — 57 languages, 1,143 UI strings with full key
  parity (Arabic RTL original; English, Spanish, French, German, Japanese,
  Korean, Chinese, Hebrew, Persian, Urdu and many more), automatic
  RTL/LTR, language switcher in the sidebar and on the login page.
  Translations are machine-assisted; native-speaker review is welcome.
  See `docs/I18N.md`.
- **Management workspace** — overview dashboard, activity log,
  notifications center, first-run onboarding wizard, global command
  palette (`Ctrl+K`) with keyboard shortcuts, dark/light themes,
  task/memory/HR/proposal boards, an admin board collecting everything
  awaiting your decision, and private per-employee (including CEO) chat.
- **Permission-based employee actions** — permitted employees act directly
  (audited); others escalate proposals manager → CEO → owner. HR hiring
  always needs owner approval — never silent hiring.
- **Meetings & growth** — live turn-based meetings whose action items become
  tasks only with owner approval, daily workday schedules with a morning
  report, a security-scanned skills/templates marketplace, visual memory,
  and advisory decision simulation that executes nothing.
- **Your office, your decor** — a clean, spacious starter office (32x20)
  you can resize (presets or custom), with an opt-in decor catalog you
  place, drag, rotate and resize yourself in both 2D and 3D.
- **Projects** — past and current projects with status filters, each
  with its own folder.
- **GitHub Skills Store** — search public Agent Skills on GitHub ranked
  by stars, with a security-scan preview before any install.
- **Updates & Backup** — checks GitHub releases on open (silent when up
  to date), backs up automatically before downloading an update, and
  Export/Import buttons for your data (exports never contain API keys).
- **Mobile pairing** — pair your phone by QR code over your own LAN;
  loopback is the default, LAN is opt-in, and private records always
  require an authenticated session.
- **Background desktop running** — close the window to the tray and tasks
  keep running; interrupted tasks resume after restart.

## Quick start (web / dev mode)

Prerequisites: Python 3.12+, Node.js 22.12+ (or 20.19+), npm, GNU make.

```bash
git clone https://github.com/yousefelsisy/nexus-ai.git
cd nexus-ai

make install                    # creates backend/.venv; installs backend + frontend deps
make dev                        # backend on 127.0.0.1:8000, frontend on 127.0.0.1:5173
```

Then open <http://127.0.0.1:5173>, register the first (owner) account, add a
provider, and create your first company.

```bash
make test          # backend pytest + frontend vitest + desktop tests
make test-backend  # backend only
make test-frontend # frontend only
make test-desktop  # desktop shell only
make build         # production frontend build
make health        # check the backend health endpoint
make dev-lan       # opt-in LAN hosting (local network only — never port-forward)
```

Configuration: copy [`.env.example`](.env.example) to `backend/.env` and adjust
(the backend loads `.env` from its working directory).
Never commit a real `.env`.

## Desktop app

```bash
make package       # Linux: AppImage + .deb in desktop/dist/
```

Windows installers (NSIS `.exe`) cannot be cross-built reliably from Linux;
they are built by GitHub Actions on `windows-latest`
([`.github/workflows/desktop.yml`](.github/workflows/desktop.yml), manual
run) and attached to GitHub Releases on version tags
([`.github/workflows/release.yml`](.github/workflows/release.yml)).
Installers are currently **unsigned**, so Windows SmartScreen may warn on
first run. Details: [docs/DESKTOP.md](docs/DESKTOP.md).

## Architecture

| Layer | Tech |
|---|---|
| Backend | Python 3.12 + FastAPI, modular monolith (`backend/app/`) |
| Frontend | React + TypeScript + Vite, Three.js for the 3D office (`frontend/src/`) |
| Database | SQLite (WAL mode), Alembic migrations |
| Desktop | Electron shell + PyInstaller backend sidecar (`desktop/`, `packaging/`) |
| Deployment | Local-first: binds `127.0.0.1` by default; LAN is explicit opt-in |

One shared backend API serves the web UI and the desktop app. All
authorization is enforced by the backend — hiding UI is never the security
boundary. See [docs/SYSTEM_ARCHITECTURE.md](docs/SYSTEM_ARCHITECTURE.md).

## Documentation

Design and specification documents live in [`docs/`](docs/), including
[product spec](docs/PRODUCT_SPEC.md),
[system architecture](docs/SYSTEM_ARCHITECTURE.md),
[provider system](docs/PROVIDER_SYSTEM.md),
[capability system](docs/CAPABILITY_SYSTEM.md),
[memory system](docs/MEMORY_SYSTEM.md),
[office system](docs/OFFICE_SYSTEM.md),
[collaboration](docs/COLLABORATION.md),
[security design](docs/SECURITY.md),
[desktop packaging](docs/DESKTOP.md), and the
[roadmap](docs/ROADMAP.md).

## Paid services

NEXUS AI is free and open source. Paid services around it — client setup,
ready-made company templates, monthly maintenance, and training — are
offered locally in Egypt with payment by Vodafone Cash (no Visa or
international payment method needed). See
[docs/MONETIZATION.md](docs/MONETIZATION.md).

## Contributing

Contributions are welcome — see [CONTRIBUTING.md](CONTRIBUTING.md) and the
[Code of Conduct](CODE_OF_CONDUCT.md). Found a security issue? Please follow
[SECURITY.md](SECURITY.md) instead of opening a public issue.

## License

[MIT](LICENSE) © 2026 NEXUS AI contributors.

Mobile pairing: see [docs/MOBILE_PAIRING.md](docs/MOBILE_PAIRING.md).
