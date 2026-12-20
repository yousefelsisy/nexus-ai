# NEXUS AI — Local Deployment & Operations

> **Historical design specification (2026-12-17).** Phases 0–8 and later
> upgrades are implemented; for current status see the root `README.md`
> and `CHANGELOG.md`. Where this document and the code disagree, the code wins.


**Status:** Draft (Mode B — awaiting Mode C consistency validation)
**Last substantive update:** 2026-12-17
**Source of truth:** `NEXUS_AI_MASTER_BRIEF.md` (master brief, not in public repo) §4.1, §14; [`SYSTEM_ARCHITECTURE.md`](SYSTEM_ARCHITECTURE.md) §6–7; [`SECURITY.md`](SECURITY.md) §6, §7, §11.

Related: [COLLABORATION.md](COLLABORATION.md) (host/member networking), [API_CONTRACTS.md](API_CONTRACTS.md) (ports, health endpoints), [SECURITY.md](SECURITY.md) (bind policy, secrets, backups).

> **Everything in this document is Proposed until the corresponding Phase 1 implementation decisions are confirmed.** No installation method, path, or packaging choice is Confirmed yet; this document defines the target operating model that Modes C/D will validate.

---

## 1. Deployment model

One **host machine** runs the NEXUS AI core: the modular-monolith backend (API + WebSocket, agent runtime, task system, provider layer, tool execution, memory), the SQLite database, and the secret store. The **desktop application** is the primary local host and management experience; **web clients** (team members, or the same user from another device) connect to the same core over the trusted LAN with authentication.

- "Local-first" refers to the core + data, not to models: AI models are external APIs or user-run local endpoints ([SYSTEM_ARCHITECTURE.md](SYSTEM_ARCHITECTURE.md) §1).
- Default network binding is `127.0.0.1` (localhost only). LAN binding and remote access are explicit, gated actions ([SECURITY.md](SECURITY.md) §7, [COLLABORATION.md](COLLABORATION.md) §4).

## 2. Installation

### 2.1 Target platforms (Confirmed)

- **Windows 10+** (developer's primary platform) and **Ubuntu 24.04 LTS**. These are the only platforms with first-class support claims in v1; anything else is best-effort and untested until measured.

### 2.2 Components & distribution (Proposed)

| Component | Windows | Ubuntu |
| --- | --- | --- |
| Core backend | Bundled Python runtime (embedded distribution) or system Python 3.11+ | System Python 3.11+ (apt) or bundled |
| Desktop app | Installer (MSIX or NSIS — compared in §3) | .deb package / AppImage candidate |
| Web client | Served by the core (static assets) | Served by the core |
| Database | SQLite file, zero-install | SQLite file, zero-install |

Install steps (target UX, Proposed):

1. Run the installer (or `apt install`/AppImage on Ubuntu).
2. First launch: the desktop app starts the core as a supervised local service, creates the data directory, initializes the database, and runs migrations.
3. First-run wizard: create the owner account → (optionally) add a provider connection → create a company.
4. Optional team hosting: explicitly enable LAN access (drives TLS setup + firewall prompt, per [SECURITY.md](SECURITY.md) §7).

### 2.3 Prerequisites

- **Windows:** 64-bit Windows 10 19045+; no admin rights required for a per-user install (Proposed); Microsoft Visual C++ runtime (bundled).
- **Ubuntu:** 24.04 LTS; `libsecret` for keychain secret storage (headless fallback: encrypted-file store per [SECURITY.md](SECURITY.md) §6).
- No local LLM runtime, no Docker, no database server required (Confirmed design constraints — brief §14).

## 3. Desktop packaging (open decision)

Candidates to compare before Phase 1 (all **Proposed**; comparison criteria per brief §14 — maintenance burden, memory footprint, OS support on the i3-3220 reference machine):

| Candidate | Memory | Maintenance | Notes |
| --- | --- | --- | --- |
| Tauri (Rust shell + webview) | Lowest | Moderate (Rust toolchain) | Uses OS webview; WebView2 on Windows, WebKitGTK on Ubuntu |
| Electron | High (risk on 8 GB RAM) | Low | Mature; heaviest footprint |
| Python-native (pywebview) | Low–moderate | Low | Simplest with a Python backend; weaker packaging story |
| Web-app-only (no desktop shell v1) | Lowest | Lowest | Desktop app reduced to a supervised service + browser UI; trade-off: weaker service lifecycle/diagnostics UX |

**Unknown:** final choice — tracked as SYSTEM_ARCHITECTURE §10.1. Phase 1 must not block on it: the core is shell-agnostic either way.

## 4. Local services & lifecycle

| Service | Port (default, Proposed) | Binding | Notes |
| --- | --- | --- | --- |
| Core API + WebSocket | `7333` | `127.0.0.1` default; LAN on explicit enable | Single process; no separate worker/queue services in v1 (in-process workers) |
| Web client assets | served by the core | same | No separate web server |

- **Supervision:** the desktop app starts/stops/monitors the core; on Ubuntu an optional systemd user service (`nexus-core.service`) supports headless hosting (Proposed). Crash behavior: automatic restart with exponential backoff; persistent task state recovers per [AGENT_ENGINE.md](AGENT_ENGINE.md) recovery rules (AGENT-040).
- **Single-instance rule:** one core per data directory; a second launch attaches to the running instance instead of starting a competing process.
- **Shutdown:** graceful stop drains running agent steps to safe boundaries, persists state, then exits (TASK state machine).
- **Diagnostics:** health endpoint (unauthenticated, no company data) + a diagnostics page in the desktop app: core version, DB status, secret-store availability, connection health, recent errors (UI-025 states map to these).

## 5. Configuration & data locations

Configuration is file-based for bootstrap values and database-based for everything the UI manages. Default paths (Proposed):

| Item | Windows | Ubuntu |
| --- | --- | --- |
| Data directory | `%LOCALAPPDATA%\NexusAI\` | `~/.local/share/nexus-ai/` |
| Database | `<data>/nexus.db` (+ WAL/SHM) | `<data>/nexus.db` |
| Config file | `<data>/config.toml` | `<data>/config.toml` |
| Logs | `<data>/logs/` (rotated) | `<data>/logs/` |
| Backups (default) | user-chosen; suggested `<data>/backups/` | user-chosen |
| Office layout assets | in DB (JSON layout snapshots, OFF-033) | in DB |
| **Secrets** | **not** in the data directory — OS keychain (Windows Credential Manager); headless fallback: `<data>/secrets.enc` | OS keychain (Secret Service/libsecret); headless fallback: `<data>/secrets.enc` |

Key configuration keys (Proposed): `bind_host`, `port`, `lan_access_enabled`, `max_concurrent_agents` (default low — PERF-003), `worker_limits`, `memory_budget_mb`, `visual_quality` (`low|medium|high`), `model_refresh_schedule`, `audit_retention_days`, `session_idle_timeout`.

All concurrency, memory, and visual-quality settings are user-configurable with low defaults (brief §14 hardware constraints).

## 6. Backup & restore (REL-001)

- **What to back up:** the data directory (DB + config). The DB is copied while the core is stopped, or via SQLite's online backup API / `VACUUM INTO` while running (Proposed implementation detail).
- **Secrets:** default backups contain secret *references* only and are inert without the original keychain — an acceptable safety property. Credential-inclusive export is opt-in with an explicit warning ([SECURITY.md](SECURITY.md) §11).
- **Restore:** stop the core, replace the data directory (or restore into a fresh install), start, and let migrations reconcile. A restore referencing missing keychain secrets must list exactly which connections need re-authentication rather than failing silently (SEC-080).
- **Export:** user-facing data export (companies, tasks, memory, audit log, office layouts) as a portable archive; memory and audit export are the user-ownership path required by MEM-003.
- **Not covered by v1:** scheduled automatic backups (Deferred — no scheduler infrastructure; document a manual habit instead). Cloud backup integration: out of scope.

## 7. Updates

- **Update check:** opt-in update notifications (no silent auto-update in v1 — Proposed). Distribution: new installer/deb release; user-initiated upgrade.
- **Database migrations:** Alembic-managed, tested upgrade *and* downgrade paths (DATABASE_SCHEMA §1). The updater runs migrations before the new core accepts requests; a failed migration leaves the previous version runnable (rollback-safe upgrade, Proposed acceptance criterion).
- **Pre-update safety:** the updater prompts for a backup before migrating (UI-040 confirmation pattern).
- **Downgrades:** supported only to the previous minor version, and only when the migration set is downgrade-clean; otherwise the UI says so plainly.

## 8. Low-resource hardware guidance

Reference development machine (Confirmed constraints): **Intel Core i3-3220 (2 cores/4 threads, 3.3 GHz), 8 GB DDR3, Intel HD 2500, SSD; Windows 10 and Ubuntu 24.04.**

Design consequences (Confirmed, brief §14; measured thresholds are PERF-005 and come only after benchmarking):

| Concern | Guidance |
| --- | --- |
| Rendering | 2D view is the default; 3D (low-poly, Three.js) is opt-in with quality presets and an instant fallback to 2D (OFF-022, PERF-001/004) |
| Concurrency | Default 1–2 concurrent agent workers; configurable upward; queue rather than thrash (PERF-003) |
| Memory budget | Core targets a modest resident footprint; memory budget + worker caps configurable; avoid loading large context windows for many employees simultaneously |
| 3D | No GPU-dependent features (shadows culled, low-poly assets); HD 2500 must render the default scene (PERF-004 — verify by measurement before claiming) |
| Local models | Not required; if a user connects a local endpoint (Ollama etc.), its resource use is their choice — NEXUS does not load models itself (PERF-002) |
| Disk | SQLite + WAL keeps write amplification low; logs rotated with retention cap |
| Ubuntu specifics | WebKitGTK (if Tauri) can be memory-heavier than WebView2 — a factor in the §3 packaging comparison |

**Not yet claimed:** minimum/recommended hardware specifications (PERF-005 blocks any published spec until measured on the reference machine).

## 9. Operational runbook (target state)

- **Start/stop:** desktop app controls; `systemctl --user start/stop nexus-core` on Ubuntu headless (Proposed).
- **Reset a connection:** credentials UI → replace secret → safe re-validation (PROV-021).
- **Suspected secret compromise:** replace the provider key at the provider, update it in NEXUS, review audit log for outbound anomalies, revoke sessions if the host itself is suspected ([SECURITY.md](SECURITY.md) §6).
- **Host going offline (team hosting):** documented limitation — hosted company services are unavailable until the host returns (COL-030); members see the "host unavailable" state.
- **Recovery after crash/restart:** tasks recover from persisted state (Running → resume or clean Failed); no silent task loss (AGENT-040).

## 10. Requirement ID index

| ID | Summary | Section |
| --- | --- | --- |
| DEP-001 | Local-first core on user's machine | §1 |
| DEP-005 | Supported platforms: Windows 10+, Ubuntu 24.04 | §2.1 |
| DEP-010 | No Docker/DB server/local LLM as install prerequisites | §2.3 |
| DEP-015 | Bind policy: localhost default, LAN gated, no public ports | §1, [SECURITY.md] §7 |
| DEP-020 | Service lifecycle & supervision | §4 |
| DEP-030 | Data/config locations, config keys | §5 |
| DEP-040 | Backup/restore/export; secret handling in backups | §6 |
| DEP-045 | Updates with rollback-safe migrations | §7 |
| DEP-050 | Low-resource hardware strategy | §8 |
| PERF-001..005 | Performance strategy & measurement gate | §8 |
