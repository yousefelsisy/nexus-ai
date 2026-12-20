# NEXUS AI — System Architecture

> **Historical design specification (2026-12-17).** Phases 0–8 and later
> upgrades are implemented; for current status see the root `README.md`
> and `CHANGELOG.md`. Where this document and the code disagree, the code wins.


**Status:** Draft (Mode B — awaiting Mode C consistency validation)
**Last substantive update:** 2026-12-17
**Source of truth:** `NEXUS_AI_MASTER_BRIEF.md` (master brief, not in public repo). Technology choices below follow the brief's §14 "suggested technical direction" and are **Proposed to validate** unless marked **Confirmed**.

Related: [PRODUCT_SPEC.md](PRODUCT_SPEC.md). Future sibling docs: DATABASE_SCHEMA, PROVIDER_SYSTEM, AGENT_ENGINE, CAPABILITY_SYSTEM, TASK_WORKFLOW_SYSTEM, MEMORY_SYSTEM, OFFICE_SYSTEM, COLLABORATION, SECURITY, LOCAL_DEPLOYMENT, API_CONTRACTS, UI_UX_SPEC (brief §16).

---

## 1. Architectural stance

**Confirmed:** a **modular monolith** — one manageable deployment, clear internal module boundaries and interfaces, split later only on demonstrated need. No Redis, Kubernetes, microservice fleet, or multiple databases initially (brief §14).

**Confirmed:** **local-first**. The core application (API, agent runtime, database, tool execution) runs on the user's computer. The desktop app is the primary local host and management experience; the web client connects to the same local core over the network with authentication. "Local-first" does **not** mean models run locally — external AI APIs are used when configured; local model endpoints may be connected. The UI must make this distinction explicit (PROV-045).

**Confirmed:** desktop and web clients share **one** backend API and domain model; no business logic in clients (API-001). Architecture stays open to a future mobile client; mobile is not a first-release target.

## 2. System context

```mermaid
flowchart TB
    subgraph UserDevices["User's devices (trusted local network)"]
        D[Desktop app<br/>primary host + full management]
        W[Web client<br/>browser access for team members]
    end

    subgraph HostMachine["Host computer — NEXUS AI core (local-first)"]
        API[API + WebSocket server]
        subgraph Core["Modular monolith"]
            ORG[Org & Employee module]
            RUN[Agent Runtime]
            TASK[Task System]
            PROV[Provider Layer]
            CAP[Capability/Tool System]
            MEM[Memory System]
            OFFD[Office Data]
            SEC[Auth & Authorization]
            AUD[Audit & Budgets]
        end
        DB[(SQLite database)]
        SECRETS[(Secret storage<br/>OS keychain / encrypted store)]
        SANDBOX[Sandboxed tool execution]
    end

    subgraph External["External services (configured by user)"]
        AIP[AI provider APIs<br/>cloud-hosted models]
        LM[Local model endpoints<br/>user-run]
        EXT[External business APIs / MCP servers]
    end

    D -->|"embedded or localhost HTTP/WS"| API
    W -->|"HTTP/WS over trusted LAN, authenticated"| API
    API --> Core
    Core --> DB
    Core --> SECRETS
    RUN --> PROV
    PROV -->|"HTTPS, user-configured keys"| AIP
    PROV -->|"local HTTP"| LM
    CAP --> SANDBOX
    CAP --> EXT
```

Trust boundaries: (1) clients ↔ core API — authenticated, encrypted in transit whenever traffic leaves the machine; (2) core ↔ external AI providers — user-configured credentials, never shared with team members; (3) core ↔ sandbox — untrusted tool/code execution with resource and network limits; (4) external content (web pages, tool results, documents) into the core — **untrusted data**, never instructions (SEC-040).

## 3. Component overview

| Component | Responsibility (boundary contract) | Status |
| --- | --- | --- |
| **API & Realtime Gateway** | HTTP REST + WebSocket event stream; the only client-facing surface; authN/authZ enforcement point | Proposed stack: FastAPI + WS |
| **Org & Employee module** | Companies, departments, employee profiles, reporting graph, membership/roles | Proposed |
| **Agent Runtime** | Executes the 13-step lifecycle (brief §6.3); stateless per step, state persisted; schedules planning, tool requests, memory reads/writes | Proposed |
| **Task System** | First-class task/project subsystem: statuses, dependencies, queues, delegation guards, budgets hooks | Proposed |
| **Provider Layer** | Adapter interface + connection records + model discovery + unified catalog; **replaceable**; LiteLLM may be an optional adapter/gateway but never a hard dependency (brief §7.5) | Proposed |
| **Capability/Tool System** | Tool registry with formal contracts; permission checks; execution adapters; MCP/custom connectors; sandbox policy | Proposed |
| **Memory System** | Scoped, access-controlled memory (employee/task/department/company/user); retrieval per task; retention policies | Proposed |
| **Office Data module** | Canonical office layout + live employee/task display state; consumed by both 2D and 3D renderers | Proposed |
| **Auth & Authorization** | Sessions, invitations, company roles, granular permissions; every protected operation checked here | Proposed |
| **Audit & Budgets** | Audit events with trace IDs for every significant action/tool call/task transition; budget accounting and stop enforcement | Proposed |
| **Persistence** | SQLite initially; PostgreSQL evaluated later for larger/multi-host needs (CONFIRMED direction; migration **Deferred** until evidence) | Proposed implementation |
| **Secret storage** | OS keychain or encrypted local store; app data holds only secret references | Proposed |

Design rules across all modules:

- Modules communicate through **interfaces**, not shared internals, so any module (especially the provider layer) is replaceable (brief rule 6, PROV-001).
- The office module is a **data consumer and producer of display state only** — it is never the execution engine (brief §17 Step 4 checklist).
- Background work is a lightweight in-process worker/queue initially; no extra infrastructure (brief §14).

## 4. Component interaction — agent execution

```mermaid
sequenceDiagram
    participant API as API Gateway
    participant TASK as Task System
    participant RUN as Agent Runtime
    participant PROV as Provider Layer
    participant CAP as Capability System
    participant MEM as Memory System
    participant AUD as Audit & Budgets
    participant DB as Database

    API->>TASK: Create/assign task
    TASK->>DB: Persist (Queued) + audit event
    TASK->>RUN: Dispatch within worker limits
    RUN->>DB: Load employee profile + permissions
    RUN->>MEM: Retrieve scoped memory
    RUN->>PROV: Model call (primary/fallback per policy)
    PROV-->>RUN: Response / tool request
    RUN->>CAP: Tool call validation
    CAP->>CAP: Backend permission check (grant, risk, mode)
    CAP-->>RUN: Denied / approved / needs human
    Note over RUN,TASK: Needs human → Waiting for Approval (persisted)
    CAP->>CAP: Execute in sandbox/policy environment
    CAP-->>RUN: Result (treated as untrusted input)
    RUN->>PROV: Continue
    RUN->>DB: Persist outcome + memory updates
    RUN->>AUD: Trace IDs on every transition/tool call
    RUN->>TASK: Final status; WS event to subscribed clients
```

Failure behavior: every step is resumable from persisted state; an interrupted Running task recovers or fails cleanly on restart (AGENT-040). Provider outages and network loss degrade gracefully (REL-002) — tasks move to Blocked/Failed with reasons, clients show degraded state.

## 5. Data flow and domain model (logical)

Canonical entities (detailed schema in future `docs/DATABASE_SCHEMA.md`): **Company**, **Department** (self-referencing tree), **Employee** (profile per brief §6.1), **ReportingEdge** (manager relation, cycle-checked), **User**, **Membership/Role** (per company), **ProviderConnection**, **Model** (catalog entry keyed by connection + provider model ID), **Tool** (contract) / **ToolGrant** (employee↔tool + permissions), **Task** / **Project**, **MemoryEntry** (scoped), **OfficeLayout** / **WorkspaceAssignment**, **AuditEvent**, **Budget/UsageRecord**, **SecretReference**.

Invariants enforced at the data layer:

- No reporting cycles; no orphaned department/employee references (ORG-012).
- Model identity = (connection, provider model ID); names may collide across providers (PROV-032).
- Memory rows carry scope + access policy; cross-company reads impossible without authorization (MEM-001).
- Office layout is a single canonical structure; 2D and 3D are projections (OFF-020).
- App data stores secret **references** only (SEC-005).

## 6. Deployment model

### 6.1 Personal use (first target)

Desktop app installs and supervises the core on the same machine (packaging approach **Proposed** — candidates to be compared in `docs/LOCAL_DEPLOYMENT.md` on maintenance, memory footprint, and OS support per brief §14; no choice is Confirmed). Everything local: DB, runtime, sandbox. AI calls go out to configured providers.

### 6.2 Team collaboration (hosted company)

The owner's machine is the **host**. Team members connect from their own devices via the web client over the **trusted local network**, authenticated, TLS/secure transport when traffic leaves the machine (COL-020). Host availability is a first-class observable state; host shutdown ⇒ hosted company services unavailable until return — documented limitation, shown honestly in the UI (COL-030).

```mermaid
flowchart LR
    subgraph Host["Owner's machine (host)"]
        CORE[NEXUS core + DB]
    end
    subgraph LAN["Trusted local network"]
        M1[Member laptop — web client]
        M2[Member desktop — web or desktop client]
    end
    M1 & M2 -->|"authenticated, encrypted"| CORE
    CORE -.->|Remote access over internet:<br/>VPN/tunnel or managed relay —<br/>separately evaluated, never an open port| R[Public internet]
```

**Confirmed:** remote access over the public internet will **not** be implemented as an exposed port. Options (private VPN/tunnel now; managed relay later) are evaluated with trade-offs in `docs/COLLABORATION.md` before any implementation; no public exposure without explicit user approval (brief §4.2).

### 6.3 Multi-host / larger deployments

**Deferred.** PostgreSQL and any splitting into services are considered only when single-host SQLite demonstrably limits real usage (brief §14).

## 7. Technology stack (Proposed to validate — brief §14)

| Layer | Direction | Rationale / constraints |
| --- | --- | --- |
| Frontend | React + TypeScript | Shared foundations for desktop + web |
| 2D UI | React-based | Lightweight, accessible, the low-resource default |
| 3D | Three.js | Low-poly, performance-aware; 2D-first product philosophy |
| Backend | Python + FastAPI | API + orchestration; WS for realtime |
| Realtime | WebSockets | Live status/collaboration updates |
| Database | SQLite → (later) PostgreSQL | Local-first single-host foundation |
| Background work | Lightweight in-process worker/queue | No extra infra initially |
| Provider layer | Adapter interface (LiteLLM optional, not mandatory) | Replaceability is the requirement (PROV-001) |
| Extensions | MCP + custom API connectors + plugin packages (evaluated) | Least privilege (TOOL-060) |
| Desktop shell | Evaluate candidates | Compared on maintenance, memory, OS support |

This stack is chosen to fit the reference development machine (i3-3220, 8 GB RAM, Intel HD 2500, SSD; Windows 10 and Ubuntu 24.04): no local LLMs required, low default concurrency, 2D default rendering, configurable concurrency/memory/visual quality (PERF-001..005). Min/recommended hardware specs are published only after measurement (PERF-005).

## 8. Cross-cutting concerns

- **Security:** backend authorization on every protected operation; sandboxed tool execution; secrets as references; audit trail with trace IDs; emergency stop spans the runtime and all active work (SEC-020). Detail in future `docs/SECURITY.md`.
- **Observability:** structured logs (no secrets), task/agent status streams over WS, user-comprehensible activity logs (UI-045).
- **Configuration:** concurrency, memory usage, visual quality, refresh schedules all user-configurable (brief §14 hardware constraints).
- **Error handling:** typed errors at module boundaries; client-visible states for local / connected / unavailable / degraded (UI-025).
- **Migrations:** SQLite migration tooling from Phase 1 (REL-001, database doc to define approach).

## 9. Consistency commitments (Mode C checklist anchors)

This document is written to satisfy the brief §17 Step 4 checks: single shared API/domain model (§1), local-first + team access compatibility (§6), provider layer independent of agent runtime (§3, §4), discovery-without-listing handled (PROV-035), capabilities verified not assumed (PROV-038), backend tool-permission enforcement (§4), persistent recoverable tasks (§4), scoped memory (§5), shared 2D/3D data (§5), office ≠ execution engine (§3), resource limits for low-end hardware (§7), and no claims of implemented features (Status headers + memory files).

## 10. Open architectural questions

Tracked in `docs/OPEN_QUESTIONS.md` (to be authored in Mode B/D); the major ones seeded here:

1. Desktop shell/packaging choice (impact: install size, memory, auto-update, OS support). **Unknown.**
2. Exact default concurrency and worker-queue design (impact: hardware fit vs. throughput). **Unknown** until measurement.
3. MCP integration depth — tool transport only vs. full server lifecycle management. **Proposed: transport + discovery first.**
4. WebSocket event schema vs. REST polling for web clients on constrained hosts. **Proposed: WS primary, snapshot REST fallback.**
5. Secret storage mechanism per OS (keychain vs. encrypted file with passphrase). **Unknown; keychain preferred where available.**
