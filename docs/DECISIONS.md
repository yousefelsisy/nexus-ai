# Architecture Decision Records (`docs/DECISIONS.md`)

> **Historical design specification (2026-12-17).** Phases 0–8 and later
> upgrades are implemented; for current status see the root `README.md`
> and `CHANGELOG.md`. Where this document and the code disagree, the code wins.


- **Status:** Reviewed
- **Date of Last Update:** 2026-12-18
- **Document Role:** Authoritative record of accepted, rejected, or deferred architecture and product decisions.

---

## How to read this file

Each decision is an ADR with **Context**, **Options Considered**, **Decision**, **Consequences**, and **Status**. Statuses are:

- **Confirmed** — decision made and binding on the architecture.
- **Proposed** — recommendation documented, awaiting user confirmation.
- **Deferred** — explicitly postponed; revisit by a trigger condition.
- **Unknown** — not yet investigated enough to propose.

When a later user decision supersedes one recorded here, mark the old entry **Superseded by ADR-XXX** and keep it for history.

---

## ADR-001: Local-First Modular Monolith

**Status:** Confirmed

**Context:** NEXUS AI must run on the user's computer by default, support team collaboration where one host machine serves invited members, and be developed on modest hardware (Intel i3-3220, 8 GB RAM, Intel HD 2500 graphics). A distributed architecture (microservices, external brokers) would impose operational burden and resource demands incompatible with local-first operation.

**Options Considered:**
1. Microservices with independent deployments and a message broker (e.g., Kafka/Redis).
2. Serverless/cloud-hosted backend with thin local clients.
3. Modular monolith: one deployable backend process with strict internal module boundaries.

**Decision:** Adopt a **modular monolith**. The backend is a single deployable service with clearly bounded internal modules (organization, agent engine, provider registry, tools, tasks, memory, office, collaboration). Module boundaries are enforced by code review and internal interfaces so services can be split later only if evidence demands it.

**Consequences:**
- Single process simplifies installation, backup, and local debugging.
- No Redis, Kubernetes, or message-queue infrastructure unless a demonstrated need arises.
- Internal interfaces must be kept honest — a module reaching directly into another module's database tables is an architecture violation.
- Scaling to many concurrent hosts is out of scope initially; if required later, module split is the migration path.

---

## ADR-002: SQLite as the Initial Database

**Status:** Confirmed

**Context:** Local-first deployment needs zero-configuration, file-based persistence. The host machine runs the database alongside the app. Future team deployments may grow beyond SQLite's concurrency envelope.

**Options Considered:**
1. SQLite (file-based, embedded).
2. PostgreSQL (client-server, richer concurrency).
3. Document stores (MongoDB) or embedded KV (LevelDB).

**Decision:** Use **SQLite** as the primary datastore for the initial implementation. Design the data-access layer so PostgreSQL can be adopted later without rewriting domain logic.

**Consequences:**
- Zero-install database; easy backup (file copy) and migration.
- Concurrent write contention must be respected: keep transactions short, use WAL mode, and avoid long-running write locks during agent execution.
- The data layer must avoid SQLite-specific SQL where practical, or isolate such SQL behind repository interfaces.
- PostgreSQL adoption becomes relevant only for multi-host or high-concurrency deployments.

---

## ADR-003: FastAPI + React (Confirmed)

**Status:** Confirmed (2026-12-18)

**Context:** The master brief suggests Python + FastAPI for the backend and React + TypeScript for the frontend. These need validation against the local-first and low-resource constraints, and explicit confirmation.

**Options Considered:**
1. Python FastAPI backend + React/TypeScript frontend.
2. Node.js/Express or NestJS full-stack JavaScript.
3. Go backend with a lighter footprint.

**Decision:** Adopt **FastAPI (Python)** for the backend API and agent runtime, and **React + TypeScript** for the web client. Three.js for the optional 3D office view. Desktop shell technology (Tauri, Electron, pywebview) will be evaluated after core phases.

**Consequences:**
- FastAPI provides async support suited to concurrent agent I/O and automatic OpenAPI schema generation feeding `docs/API_CONTRACTS.md`.
- React+TS enables sharing UI components between desktop shell and web client, satisfying the "one shared domain model" invariant.
- Python's async model must be used carefully to avoid blocking the event loop during tool execution.
- Web-first approach allows faster iteration; desktop packaging deferred to later phase.
- Architecture remains open to Tauri, Electron, or other shell options without rework.

---

## ADR-009: Web-First Initial Release

**Status:** Confirmed (2026-12-18)

**Context:** Should the first usable release target the web client (connect to a locally running core in a browser), or the full packaged desktop application?

**Options Considered:**
1. Web-first: browser-based UI connecting to local core service.
2. Desktop-first: packaged application with integrated shell.

**Decision:** **Web-first** for initial phases. Users access the application via browser (localhost) while the core runs as a local service. Desktop packaging with Tauri/Electron/pywebview will be done in a later phase.

**Consequences:**
- Faster iteration during early phases.
- Simpler setup: just start the core service and open the browser.
- Team members can access the same local web interface.
- Desktop shell decision can be deferred without blocking core development.

---

## ADR-010: Arabic RTL UI Priority

**Status:** Confirmed (2026-12-18)

**Context:** The user context indicates Arabic language support needs. Should RTL layout be built from day one?

**Options Considered:**
1. English-first UI, retrofit Arabic/RTL later (expensive).
2. Arabic RTL as first-class requirement from Phase 0.

**Decision:** **Arabic RTL UI first** using an i18n-ready architecture with RTL-aware layout primitives. The UI is built to support both Arabic (RTL) and English (LTR) from the start, with Arabic as the primary development language.

**Consequences:**
- i18n infrastructure (translation keys, direction-aware CSS) must be built into the UI framework from the beginning.
- Layout components must work correctly in RTL without special-case handling.
- English support added alongside Arabic, not as a retrofit.

---

## ADR-011: No Internet Exposure / Local Network Only

**Status:** Confirmed (2026-12-18)

**Context:** How should remote team members access the hosted company?

**Options Considered:**
1. Expose unauthenticated port to public internet (unsafe, disallowed by master brief).
2. Local network only, with VPN/Tailscale for remote access.
3. Managed relay service (requires infrastructure).

**Decision:** **Local network only by default**. No services are exposed to the public internet without explicit user approval. For remote access, document VPN/Tailscale as the supported path. The user must explicitly approve any VPN or tunnel configuration.

**Consequences:**
- Core service binds only to localhost (127.0.0.1) by default.
- Local network binding (0.0.0.0) is an opt-in configuration with clear warnings.
- Security boundary: no unauthenticated public ports are ever exposed.
- Remote access requires explicit user action via Tailscale or similar VPN.

---

## ADR-012: Pricing / Licensing Deferred

**Status:** Deferred (2026-12-18)

**Context:** Should pricing/licensing model be decided now?

**Decision:** Defer pricing/licensing decisions until needed. The project is personal at this stage, and the architecture remains license-neutral (no proprietary-only dependencies).

**Consequences:**
- No subscription fees or licensing constraints in early phases.
- Architecture does not depend on monetization models.
- Re-evaluate when reaching production/distribution phase.

---

## ADR-004: Provider Adapter Architecture

**Status:** Confirmed

**Context:** The product must support an extensible set of AI providers (OpenAI-compatible, Anthropic-compatible, native APIs, local model servers, custom HTTP adapters) without hardcoding a provider list. Capabilities differ per model/connection and must be verified, not assumed.

**Options Considered:**
1. Hardcoded integration per provider inside the agent runtime.
2. Universal HTTP gateway library (e.g., LiteLLM) as the sole integration path.
3. Pluggable provider adapter interface with per-provider implementations, of which LiteLLM may be one optional adapter.

**Decision:** Build a **provider adapter interface** as the architectural boundary. Each connection is an adapter instance with typed capability discovery, model listing (where supported), health checks, and a normalized model registry. Adapters are independent of the agent runtime. LiteLLM may be evaluated as an optional adapter/gateway but must never be the only path.

**Consequences:**
- Model discovery must handle providers without listing endpoints (manual registration fallback).
- Capability metadata must record uncertainty rather than guessing (Supported / Unsupported / Unknown / Requires Configuration).
- Adapter contract must be stable so third-party extensions can add providers without core changes.

---

## ADR-005: 2D Default, 3D Optional

**Status:** Confirmed

**Context:** The virtual office is a core product feature with both 2D top-down and 3D interactive views. Development hardware has integrated graphics (Intel HD 2500) with no discrete GPU; product principle says visual richness must not make the app unusable.

**Options Considered:**
1. 3D-only office view (Three.js).
2. 2D-only office view (SVG/Canvas).
3. Both views sharing one layout/state data source, with 2D as the default and 3D opt-in.

**Decision:** Implement **both views backed by one shared office layout/state data source**, with **2D as the default** and 3D as an opt-in, performance-aware mode using low-poly assets. The office is a *view* over real application state — never the execution engine.

**Consequences:**
- 2D remains fully functional on integrated graphics and low-end machines.
- 3D scenes must be low-poly, lazy-loaded, and degrade gracefully.
- Office animations must map to real system states (e.g., agent running task) or be clearly decorative; fabricating "working" animations that imply work is prohibited.
- One canonical layout schema shared by both renderers avoids data drift between views.

---

## ADR-006: Backend-Enforced Permissions

**Status:** Confirmed

**Context:** Multi-user collaboration with roles (Owner, Administrator, Manager, Member, Viewer) means permission checks must be trustworthy. Client-side hiding of UI elements alone cannot be security.

**Options Considered:**
1. Enforce permissions in the frontend only (fast, insecure).
2. Enforce in both backend and frontend, with the backend as the source of truth.

**Decision:** **All protected operations are authorized by the backend** on every request. The frontend may hide controls for UX, but hiding is never a security measure. Job titles never imply permissions; autonomy mode never bypasses authorization.

**Consequences:**
- Every API endpoint must declare and check required permissions.
- Tool invocation permissions are validated server-side before execution, not at UI-click time.
- Tests must verify unauthorized access is rejected (e.g., Viewer attempting to modify an agent config receives 403).

---

## ADR-007: Persistent Task State (No In-Memory Chat Loop)

**Status:** Confirmed

**Context:** Agent tasks may be long-running, interrupted by shutdowns, or need human approval. An in-memory chat loop would lose state on process restart and cannot support recovery.

**Options Considered:**
1. In-memory async loop as the only task engine.
2. Durable, persistent task state machine with a queue of runnable tasks and recovery on restart.

**Decision:** Tasks are **persistent records with explicit status** (Draft, Queued, Running, Waiting for Approval, Waiting for Input, Blocked, Completed, Failed, Cancelled) and recoverable execution state. On restart, tasks in `Running` are evaluated for safe resumption or clean failure. The task engine is not a chat loop.

**Consequences:**
- Every task state transition is written to the database before proceeding.
- Agent runtime must be idempotent or safely resumable at checkpoint boundaries.
- Waiting-for-approval and waiting-for-input tasks survive restarts without losing context.

---

## ADR-008: Desktop Shell — Undecided

**Status:** Unknown (Deferred pending investigation)

**Context:** The product needs both a desktop application (installation, local service lifecycle, local settings, diagnostics) and a web interface. The desktop shell technology was deliberately left open in the master brief ("Evaluate suitable desktop shell — compare maintenance, memory use, and OS support").

**Options Considered (to evaluate):**
1. **Electron** — mature ecosystem, but high memory footprint (problematic on 8 GB RAM).
2. **Tauri** — Rust-based, much smaller memory footprint, but newer and requires Rust toolchain.
3. **Neutralino / NW.js** — lighter alternatives with smaller communities.
4. **Local web app + browser** — no shell at all; the desktop app is just a local web server plus a browser window or shortcut. Minimal maintenance cost.
5. **PyWebView / pywebview** — Python-native shell wrapping the FastAPI frontend; aligns with Python backend.

**Decision:** **Not yet decided.** Defer until a short evaluation comparing memory footprint, OS support (Windows 10 + Ubuntu 24.04), packaging complexity, and maintenance burden is documented. The web client and shared React codebase decision is independent of this choice — whichever shell is chosen will render the same React UI.

**Consequences:**
- Development of the shared React UI can proceed before this decision is made.
- The local service lifecycle manager (start/stop/update core) is required regardless of shell choice and can be designed shell-agnostically.
- Tracked in `docs/OPEN_QUESTIONS.md` (OQ-01).

---

## ADR-013: Desktop Shell — Electron now, Tauri migration path kept (supersedes ADR-008)

**Status:** Confirmed (Phase 8, 2026-12-19; resolves OQ-01)

**Context:** Phase 8 packages the existing web app as a desktop application for
modest hardware (i3-3220, 8 GB RAM, Intel HD 2500, Windows 10 + Ubuntu).
Tauri is the lightest shell but requires a Rust toolchain plus WebKitGTK
development libraries, neither available on the build VM, and its Windows
build needs MSVC/WebView2 tooling that cannot be verified here. Electron
builds and launches verifiably on this Linux VM today (AppImage/.deb), and
its Windows NSIS installer is produced by the GitHub Actions workflow
(`.github/workflows/desktop.yml`) on a windows-latest runner.

**Decision:** Ship Phase 8 with **Electron** wrapping the unchanged Arabic
RTL frontend, with the FastAPI backend bundled as a PyInstaller sidecar
process managed by the shell (auto port, health check, data dir under the
OS user-data folder, logs, single instance, tray). The architecture stays
shell-agnostic — static frontend + sidecar HTTP API on 127.0.0.1 — so a
future Tauri shell can replace Electron without touching frontend/backend.
LAN mode remains opt-in (`NEXUS_LAN=1`); default bind is localhost only.
Auto-update is config-only until an update server exists
(`NEXUS_UPDATE_URL`); installers are unsigned until signing certificates
are available (budget decision, ADR-012).

**Consequences:**
- Higher idle RAM than Tauri (Electron + Chromium); still within the
  roadmap budget (<1 GB idle) and acceptable on 8 GB.
- Windows installer cannot be produced on the Linux VM; CI builds it.
- Revisit Tauri if Electron memory hurts on the target machine.
