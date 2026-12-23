# Implementation Roadmap (`docs/ROADMAP.md`)

> **Historical design specification (2026-12-17).** Phases 0–8 and later
> upgrades are implemented; for current status see the root `README.md`
> and `CHANGELOG.md`. Where this document and the code disagree, the code wins.


- **Status:** Draft
- **Date of Last Update:** 2026-12-18
- **Document Role:** Phased implementation plan mapping each phase to goals, scope, dependencies, modules, acceptance criteria, tests, manual verification steps, risks/rollback, and gating open questions. No code — planning only. Mode E has not started.

---

## Phase Overview

| Phase | Name | Goal | Gating Questions |
|-------|------|------|------------------|
| 0 | Foundation | Project structure, config, migrations, logging, errors, auth, test infra | OQ-06 (stack confirmed ✓), OQ-03 (RTL) |
| 1 | Smallest Slice | One company, one employee, one OpenAI-compatible provider, one task E2E, web UI | OQ-06 (confirmed ✓), OQ-02 (web-first ✓), OQ-03 (RTL) |
| 2 | Tasks, Approvals, Budgets | Task lifecycle, approvals, cost tracking, budgets | OQ-06 |
| 3 | Tools, MCP, Sandbox | Built-in tools, MCP server integration, sandboxed execution | OQ-08, OQ-09 |
| 4 | Memory | Company/employee/task memory with scope rules | OQ-10 |
| 5 | 2D Office | Canvas-based office layout, shared state source | OQ-03 (RTL) |
| 6 | Collaboration / LAN | Multi-user on local network, presence, sync | OQ-04 (LAN-only ✓) |
| 7 | 3D Office | Low-poly 3D view sharing 2D layout/state | OQ-01 (indirect) |
| 8 | Desktop Packaging | Packaged installers, auto-update, shell integration | OQ-01, OQ-02 |

---

## Phase 0 — Foundation

**Goal:** Establish a buildable, testable, runnable monorepo skeleton with all cross-cutting concerns in place before any domain code.

### Scope
- Repository structure (monorepo: `backend/`, `frontend/`, `shared/`)
- Configuration system (env-based, typed, validated)
- Database migrations (SQLite WAL, versioned)
- Structured logging (JSON, correlation IDs)
- Error taxonomy + centralized handling
- Authentication (JWT, short-lived access + refresh, rotation)
- Arabic RTL UI architecture foundation
- Test infrastructure (unit, integration, contract, e2e harnesses)
- CI pipeline (Python lint/type check, TypeScript lint/type check)
- Developer tooling (Makefile/Taskfile, dev scripts)

### Dependencies
- None (first phase)

### Modules
| Module | Path | Responsibility |
|--------|------|----------------|
| Config | `backend/app/core/config.py` | Pydantic-settings, `.env` validation |
| DB | `backend/app/core/db.py` | SQLAlchemy async engine, session, migrations (Alembic) |
| Logging | `backend/app/core/logging.py` | structlog, request IDs, log levels |
| Errors | `backend/app/core/errors.py` | Exception hierarchy, HTTP mapping, error codes |
| Auth | `backend/app/core/auth.py` | JWT issue/verify, password hash, token store |
| RTL UI Foundation | `frontend/src/shared/rtl/` | RTL-aware layout primitives, i18n hooks, direction context |
| Tests | `backend/tests/`, `frontend/tests/` | Pytest + httpx, Vitest + React Testing Library, Playwright |
| CI | `.github/workflows/` | Lint → type-check → unit → integration → build |

### Acceptance Criteria
- `make dev` (or equivalent) starts backend + frontend with hot reload
- `make test` passes all test suites in CI order
- Migrations apply cleanly to empty SQLite; rollback works
- Auth endpoints issue/refresh/validate tokens; expired tokens rejected
- Structured logs appear with correlation IDs on every request
- Error responses follow a consistent envelope: `{ "error": { "code": "...", "message": "...", "details": {} } }`
- RTL-aware layout primitives work correctly in Arabic (direction: rtl) without special-case CSS overrides

### Tests
- Unit: config validation, error mapping, token encode/decode, password hash, RTL layout primitives
- Integration: migration up/down, auth login/refresh/logout, protected route access
- Contract: OpenAPI schema matches implementation (schemathesis)
- E2E (smoke): health endpoint, login flow, token refresh

### Manual Verification
1. Clone fresh → run dev script → backend + frontend reachable
2. Register user → login → access protected route → wait for expiry → refresh works
3. Kill/restart backend → SQLite intact, migrations idempotent
4. Check logs: JSON lines, correlation ID propagates across requests
5. Switch UI to Arabic → verify layout mirrors correctly (RTL mode toggle in dev tools)

### Risks / Rollback
| Risk | Mitigation | Rollback |
|------|------------|----------|
| Migration tooling choice locks us in | Alembic is standard; SQL is portable | Revert to raw SQL scripts if needed |
| Auth complexity grows | Keep Phase 0 minimal: email/password only; OAuth later | Revert to session cookie if JWT issues |
| RTL implementation complexity | Build RTL-aware primitives from start; test with actual Arabic content | Simplify to LTR-only; postpone RTL to after feedback |

### Gating Open Questions
- **OQ-06** must be **Confirmed** (FastAPI + React) ✅
- **OQ-03** Arabic RTL support required — RTL-aware layout primitives built in Phase 0

---

## Phase 1 — Smallest Slice (End-to-End)

**Goal:** One company, one employee, one OpenAI-compatible provider connection, one task executed end-to-end, visible in a web UI.

### Scope
- Company CRUD (create, read, update, archive)
- Employee CRUD + model assignment (provider + model ID)
- Provider connection CRUD (OpenAI-compatible: base URL, auth header, secret reference)
- Task CRUD + execution (single turn: prompt → model call → response → persist)
- Web UI: company dashboard, employee list, provider connections, task runner, result view
- API contracts (OpenAPI) for all above
- Arabic string resources for core UI elements

### Dependencies
- Phase 0 complete (config, DB, auth, logging, errors, tests, CI)
- **OQ-06 Confirmed** ✅ (stack)
- **OQ-02 Resolved** ✅ (web-first: UI target is browser)
- **OQ-03** RTL primitives available

### Modules
| Module | Path | Responsibility |
|--------|------|----------------|
| Company | `backend/app/companies/` | Company aggregate, repo, service, API |
| Employee | `backend/app/employees/` | Employee aggregate, model assignment, repo, service, API |
| Provider | `backend/app/providers/` | Connection record (secret ref only), capability discovery, adapter registry |
| Adapter | `backend/app/adapters/` | OpenAI-compatible HTTP client, capability probing, retry/timeout policy |
| Task | `backend/app/tasks/` | Task aggregate, status machine, execution service, result persistence |
| Web UI | `frontend/src/features/` | Dashboard, employee manager, provider connections, task runner, results |

### Acceptance Criteria
- Create company → appears in list → can rename/archive
- Add provider connection (OpenAI-compatible URL + secret ref) → capability probe returns model list
- Hire employee → assign provider + model from probed list
- Create task → assign employee → execute → status: Completed with result persisted
- Web UI shows all above flows without console errors
- No raw secrets in DB; provider record stores only secret reference
- Arabic UI strings display correctly in RTL mode

### Tests
- Unit: status transitions, adapter request/response mapping, capability parsing
- Integration: full task execution against a mock OpenAI-compatible server (WireMock/Prism)
- Contract: API schema matches OpenAPI for all new endpoints
- E2E: create company → provider → employee → task → view result (Playwright); verify Arabic layout toggle

### Manual Verification
1. Start dev stack; open web UI at `http://localhost:5173`
2. Create "Acme Corp" company
3. Add provider: `http://localhost:4000/v1` (mock server), secret ref `openai-key-1`
4. Probe → see model list (e.g., `gpt-4o-mini`)
5. Hire "Analyst" employee → assign provider + `gpt-4o-mini`
6. Create task: "Summarize the attached text" + input
7. Run → observe status: Queued → Running → Completed
8. View result; verify persisted in DB
9. Restart backend → task history intact
10. Switch UI to Arabic → verify RTL layout, strings display correctly

### Risks / Rollback
| Risk | Mitigation | Rollback |
|------|------------|----------|
| Provider capability discovery flakes | Retry with backoff; cache results; record `Unknown` not `Supported` | Disable probe; manual model entry |
| Secret reference resolution fails | Clear error codes; test with OS keychain mock | Fallback to env var for Phase 1 only |
| Adapter HTTP client leaks connections | Use `httpx.AsyncClient` with limits; lifespan management | Revert to sync `requests` temporarily |

### Gating Open Questions
- **OQ-06 Confirmed** ✅ (stack)
- **OQ-02** = web-first ✅ (UI target)
- **OQ-03** RTL primitives available

---

## Phase 2 — Tasks, Approvals, Budgets

**Goal:** Full task lifecycle with approvals, cost tracking, and budget enforcement per company/employee.

### Scope
- Task status vocabulary enforcement (Draft, Queued, Running, Waiting for Approval, Waiting for Input, Blocked, Completed, Failed, Cancelled)
- Approval gates: manual (human) + automatic (budget, policy)
- Cost model: token counting per provider/model, USD estimation, per-task + cumulative
- Budgets: company-level (monthly), employee-level (per-task cap), alerting
- Task queue: priority, concurrency limit, retry policy, dead-letter
- API + UI for approvals, budget config, cost dashboards

### Dependencies
- Phase 1 complete (company, employee, provider, task execution)

### Modules
| Module | Path | Responsibility |
|--------|------|----------------|
| Task Lifecycle | `backend/app/tasks/lifecycle.py` | Status machine, transitions, validation |
| Approvals | `backend/app/approvals/` | Approval requests, reviewers, auto-approval rules |
| Cost Tracking | `backend/app/costs/` | Token accounting, pricing table, aggregation |
| Budgets | `backend/app/budgets/` | Budget entities, enforcement, alerts |
| Queue | `backend/app/queue/` | Priority queue, concurrency, retry, DLQ |

### Acceptance Criteria
- Task respects status vocabulary; invalid transitions rejected (409)
- Approval gate pauses task at `Waiting for Approval`; resume on approve/reject
- Cost recorded per task (prompt + completion tokens × model price)
- Company budget exceeded → new tasks go to `Waiting for Approval` (auto-gate)
- Employee per-task cap enforced; exceeding tasks fail fast
- UI shows real-time cost per task, cumulative per company, budget progress bars
- Queue processes tasks with configurable concurrency; failed tasks retry → DLQ

### Tests
- Unit: status machine, cost calc, budget enforcement logic, queue ordering
- Integration: approval flow, budget gate, cost persistence, queue concurrency
- Contract: approval, budget, cost endpoints match OpenAPI
- E2E: task hits budget gate → approve → completes; cost appears in dashboard

### Manual Verification
1. Set company budget: $10/month; employee cap: $0.50/task
2. Run tasks until budget exhausted → next task auto-pauses at `Waiting for Approval`
3. Approve via UI → task runs → cost recorded
4. Exceed employee cap → task fails with `BudgetExceeded` error code
5. Check dashboard: per-task cost, monthly total, budget bar

### Risks / Rollback
| Risk | Mitigation | Rollback |
|------|------------|----------|
| Pricing table drift | Versioned pricing config; fallback to conservative estimates | Hardcode known model prices |
| Queue starvation | Priority aging; observability metrics | Disable queue; sync execution only |

### Gating Open Questions
- None new (OQ-06 already confirmed)

---

## Phase 3 — Tools, MCP, Sandbox

**Goal:** Built-in tools (filesystem, web search, code execution), MCP server integration, and sandboxed execution for untrusted tool code.

### Scope
- Tool registry: built-in tools with manifests (name, description, parameters, permissions)
- Tool permission model: per-employee grants (filesystem paths, network domains, commands)
- MCP client: connect to stdio/HTTP MCP servers, discover tools, invoke with permission check
- Sandbox: process-level isolation (rlimits, filesystem allowlist, network policy) — Phase 1 of OQ-09
- Tool execution service: timeout, retries, result serialization, audit log
- UI: tool marketplace (built-in only), permission grants, execution logs

### Dependencies
- Phase 2 complete (tasks, approvals, budgets — tools consume budget, may need approval)

### Modules
| Module | Path | Responsibility |
|--------|------|----------------|
| Tool Registry | `backend/app/tools/registry.py` | Manifests, discovery, validation |
| Permissions | `backend/app/tools/permissions.py` | Grant/check/revoke per employee |
| MCP Client | `backend/app/tools/mcp_client.py` | Transport, handshake, tool invocation |
| Sandbox | `backend/app/tools/sandbox.py` | Process isolation, resource limits, allowlists |
| Execution | `backend/app/tools/execution.py` | Orchestration, timeout, audit, result handling |

### Acceptance Criteria
- Employee granted `filesystem.read` on `/data` → tool succeeds; denied → `PermissionDenied`
- MCP server (stdio) connects → tools discovered → invocation works with permission check
- Code execution tool runs in sandbox: CPU/memory limits enforced, no network unless allowed, FS restricted to allowlist
- All tool invocations logged with employee, tool, params (redacted), result, duration
- UI shows tool list, grants, execution history with timestamps

### Tests
- Unit: permission logic, manifest validation, sandbox limit enforcement
- Integration: MCP handshake + tool call, sandbox escape attempts (should fail), budget consumption by tools
- Contract: tool invocation endpoints match OpenAPI
- E2E: grant tool → run task using tool → see result in UI; revoke grant → task fails at tool step

### Manual Verification
1. Start MCP filesystem server (stdio) pointed at `/tmp/mcp-test`
2. Grant employee `mcp.filesystem.read` on that path
3. Create task: "List files in /tmp/mcp-test" → employee uses MCP tool
4. Verify result shows file list; audit log entry exists
5. Revoke grant → re-run → task fails with permission error
6. Test code execution: run Python snippet → confirm sandbox limits (timeout, memory)

### Risks / Rollback
| Risk | Mitigation | Rollback |
|------|------------|----------|
| Sandbox escape on Linux | bubblewrap if available; clear docs on residual risk | Disable code execution tool; keep only safe built-ins |
| MCP server instability | Supervisor restarts; health checks; timeout defaults | Fallback to built-in tools only |

### Gating Open Questions
- **OQ-08** (secret storage) — needed for MCP server credentials
- **OQ-09** (sandbox strategy) — Phase 1 uses process-level; document residual risk

---

## Phase 4 — Memory

**Goal:** Persistent, scoped memory for companies, employees, and tasks with explicit access rules and cross-company isolation.

### Scope
- Memory types: company (shared), employee (private), task (ephemeral), user (cross-company)
- Memory CRUD + semantic search (SQLite FTS5 + vector extension optional)
- Access rules: company members see company memory; employee sees own + company; tasks see task + employee + company
- Memory injection: automatic context inclusion for task execution (configurable budget)
- Retention: TTL, archive, purge policies
- UI: memory browser, search, pin/unpin, visibility badges

### Dependencies
- Phase 3 complete (tools may read/write memory)

### Modules
| Module | Path | Responsibility |
|--------|------|----------------|
| Memory Core | `backend/app/memory/` | Entities, repos, access control, search |
| Injection | `backend/app/memory/injection.py` | Context assembly for task execution |
| Retention | `backend/app/memory/retention.py` | TTL, archive, purge jobs |

### Acceptance Criteria
- Company memory visible to all members; employee memory private to employee + admins
- Task execution receives relevant memory context (token budget respected)
- Semantic search returns ranked results across accessible memories
- Cross-company isolation: Company A never sees Company B memory (enforced at repo layer)
- Retention job archives/purges per policy; manual override in UI
- UI shows memory graph: company → employees → tasks, with visibility icons

### Tests
- Unit: access control matrix, context assembly token budgeting, search ranking
- Integration: memory CRUD + search, cross-company isolation, retention job
- Contract: memory endpoints match OpenAPI
- E2E: create company memory → employee adds task memory → task execution includes both → search finds both

### Manual Verification
1. Create company "Acme" → add company memory "Acme style guide"
2. Hire employee "Analyst" → add employee memory "My note-taking template"
3. Create task → execute → verify both memories injected in context (check logs)
4. Search "style guide" → returns company memory
5. Create second company "Globex" → verify Acme memories not visible
6. Run retention job → verify TTL archived memories hidden from default views

### Risks / Rollback
| Risk | Mitigation | Rollback |
|------|------------|----------|
| Vector search dependency | Start with FTS5 only; pgvector/SQLite-vec later if needed | Disable semantic search; keyword only |
| Context window overflow | Token budget + summarization; hard cap | Reduce injection budget; manual selection |

### Gating Open Questions
- **OQ-10** (extension trust model) — memory access by extensions needs policy

---

## Phase 5 — 2D Office

**Goal:** Canvas-based 2D office layout with real-time presence, sharing one layout/state data source with future 3D view. Arabic RTL-aware layout primitives.

### Scope
- Office layout: rooms, desks, zones (JSON schema, versioned)
- Employee placement: assign to desk/zone, persist position
- Presence: online/idle/away, avatar, status text
- Shared state source: single layout document (YAML/JSON) read by 2D and 3D
- Canvas rendering: React Flow / Konva / custom — pan, zoom, drag, resize
- RTL-aware layout: Arabic UI mirrors correctly without CSS hacks
- Real-time sync: WebSocket / Server-Sent Events for presence + layout edits
- UI: office view tab, layout editor (admin), presence indicators

### Dependencies
- Phase 1 complete (company, employee — office needs employees to place)
- **OQ-03 Resolved** ✅ (RTL-aware layout primitives from start)

### Modules
| Module | Path | Responsibility |
|--------|------|----------------|
| Layout | `backend/app/office/layout.py` | Layout schema, versioning, CRUD |
| Presence | `backend/app/office/presence.py` | Connection tracking, status, broadcast |
| Realtime | `backend/app/realtime/` | WebSocket manager, Redis pub/sub (optional, later) |
| 2D Canvas | `frontend/src/features/office/` | Canvas, drag-drop, presence overlay |
| RTL Primitives | `frontend/src/shared/rtl/` | Direction context, mirrored positioning, LTR/RTL toggle |

### Acceptance Criteria
- Layout loads → desks/zones render → employees appear at assigned positions
- Drag desk → position persists → other clients see update in <200ms
- Presence: employee online → green dot; idle 5min → yellow; disconnect → gray
- Layout editor: admin adds/removes rooms, desks; version history; revert
- Shared state: same layout JSON loads in 2D (this phase) and 3D (Phase 7)
- RTL: layout mirrors correctly when UI language = Arabic; positions transform correctly

### Tests
- Unit: layout schema validation, position clamping, presence state machine, RTL transform logic
- Integration: WebSocket connect/disconnect, broadcast ordering, layout version conflicts
- Contract: realtime events match schema
- E2E: two browser tabs → move desk in one → see update in other; presence changes; Arabic toggle → layout mirrors

### Manual Verification
1. Open office view → see desks, employees at positions
2. Drag "Analyst" desk to new room → refresh → position retained
3. Open second tab (incognito) as different user → move desk → first tab updates
4. Wait 6 min → presence goes idle → yellow indicator
5. Switch UI to Arabic → verify layout mirrors, positions transform correctly, text is RTL
6. Move desk in RTL mode → position change persists correctly

### Risks / Rollback
| Risk | Mitigation | Rollback |
|------|------------|----------|
| Realtime complexity | Start with SSE (simpler); WebSocket later if needed | Polling fallback (5s) |
| Layout version conflicts | Optimistic locking + client-side merge | Last-write-wins with warning |
| RTL position transforms | Dedicated RTL layout engine; test with various screen sizes | Simplified RTL: scale -1 on X axis only |

### Gating Open Questions
- **OQ-03** (UI language/RTL) — resolved, RTL primitives built in Phase 0/5

---

## Phase 6 — Collaboration / LAN

**Goal:** Multi-user access on local network with auth, presence, and data sync — no public internet exposure.

### Scope
- Multi-tenant company membership (invite, roles: owner, admin, member, viewer)
- LAN discovery: mDNS / Bonjour for "NEXUS AI on <hostname>"
- Shared backend: single backend instance serves all LAN clients
- Auth: email/password + invite tokens; session sync across tabs
- Real-time: presence, task updates, office layout edits broadcast to all members
- Conflict resolution: last-write-wins with operational transform for layout
- UI: team roster, invites, role management, shared office view

### Dependencies
- Phase 5 complete (office layout + presence — collaboration builds on it)
- **OQ-04 Resolved** ✅ (defer public internet; LAN only)

### Modules
| Module | Path | Responsibility |
|--------|------|----------------|
| Membership | `backend/app/collab/membership.py` | Invites, roles, permissions |
| Discovery | `backend/app/collab/discovery.py` | mDNS advertisement, service metadata |
| Sync | `backend/app/collab/sync.py` | Event broadcast, conflict resolution |
| UI | `frontend/src/features/collab/` | Roster, invites, shared office |

### Acceptance Criteria
- Owner sends invite link → recipient joins company → sees office, employees, tasks
- Roles enforced: viewer cannot edit layout; admin can invite; owner can delete company
- mDNS: `nexus-ai.local` resolves → browser opens → login → joined company
- Two users on same LAN edit layout concurrently → merges without data loss
- Task status changes broadcast → all members see update in real time
- No public port exposure; firewall rules documented for LAN-only

### Tests
- Unit: role permission matrix, invite token validation, conflict resolution logic
- Integration: mDNS advertisement (mock), multi-client WebSocket sync, role enforcement
- Contract: collaboration events match schema
- E2E: two machines on LAN → discover → join → co-edit layout → see each other's cursors

### Manual Verification
1. Machine A: start backend → `nexus-ai.local` advertised
2. Machine B: browser → `http://nexus-ai.local` → login via invite
3. Both users in office view → User A moves desk → User B sees it
4. User B (viewer) tries to move desk → rejected (403)
5. User A (admin) invites User C → User C joins → sees shared state
6. Verify no external internet access required

### Risks / Rollback
| Risk | Mitigation | Rollback |
|------|------------|----------|
| mDNS not working on some networks | Fallback: manual IP entry; QR code with URL | Disable discovery; manual config only |
| Sync conflicts on high latency | OT for layout; LWW for tasks; configurable | Disable real-time; poll every 5s |

### Gating Open Questions
- **OQ-04** = defer public internet (LAN-only confirmed ✓)

---

## Phase 7 — 3D Office

**Goal:** Low-poly 3D office view sharing the exact same layout/state data source as 2D.

### Scope
- Three.js scene: rooms, desks, avatars (low-poly, <50k triangles total)
- Shared layout loader: reads same JSON/YAML as 2D → generates 3D meshes
- Camera controls: orbit, first-person, desk-focus
- Presence: same presence system → 3D avatar position + status
- Performance: 30 fps on Intel HD 2500 (8 GB RAM); quality presets
- UI: toggle 2D/3D tab; same layout editor affects both

### Dependencies
- Phase 5 complete (2D layout + shared state source)
- Phase 6 complete (presence system reused)

### Modules
| Module | Path | Responsibility |
|--------|------|----------------|
| 3D Scene | `frontend/src/features/office/three/` | Three.js setup, loaders, render loop |
| Layout Bridge | `frontend/src/features/office/layoutBridge.ts` | Shared layout → 2D coords + 3D transforms |
| Avatars | `frontend/src/features/office/avatars/` | Low-poly models, animation, status indicators |

### Acceptance Criteria
- Toggle 2D ↔ 3D → same layout, same employee positions
- 30 fps on dev machine (i3-3220, HD 2500) at 1080p, low preset
- Desk drag in 2D → 3D position updates; vice versa
- Presence avatars match 2D status (color, label)
- Layout editor changes → both views update
- Memory: <500 MB GPU/CPU combined for 3D view

### Tests
- Unit: layout bridge coordinate transforms, mesh generation from schema
- Integration: 2D/3D sync, presence mapping, performance budget (CI: headless Three.js + stats)
- Contract: none new (reuses layout API)
- E2E: open 3D → navigate → switch to 2D → position consistent

### Manual Verification
1. Open 3D view → see low-poly office, avatars at desks
2. Orbit camera → 30 fps sustained (check stats overlay)
3. Drag desk in 2D → switch to 3D → desk moved
4. Switch quality preset: low/medium/high → fps changes accordingly
5. Second user joins → avatar appears in both views

### Risks / Rollback
| Risk | Mitigation | Rollback |
|------|------------|----------|
| Performance on HD 2500 | Instanced meshes; frustum culling; low-poly assets; quality presets | 3D view optional; hide tab if <20 fps |
| Three.js bundle size | Dynamic import; tree-shake; only core + loaders | Load 3D chunk on demand |

### Gating Open Questions
- **OQ-01** (desktop shell) — indirect; 3D may influence shell choice (GPU access) but not required

---

## Phase 8 — Desktop Packaging

**Goal:** Packaged desktop application with installer, auto-update, and OS integration. Web-first approach means desktop shell integrates with existing web infrastructure.

### Scope
- Shell selection (Tauri / pywebview / neutralino) per **OQ-01**
- Build pipeline: backend bundled (PyInstaller / uv + pipx) + frontend built → shell
- Installers: Windows (MSI/EXE), Linux (AppImage/.deb)
- Auto-update: signed updates, delta patches, rollback
- OS integration: start menu / desktop entry, file associations, tray icon, notifications
- Single-instance enforcement, secure IPC (backend ↔ frontend)
- Code signing (Windows EV cert / Linux GPG) — budget permitting

### Dependencies
- Phases 0–7 complete (full feature set to package)
- **OQ-01** resolved (shell choice) — deferred but will be decided when packaging begins
- **OQ-02 Resolved** ✅ (desktop packaging is final polish, not core delivery)

### Modules
| Module | Path | Responsibility |
|--------|------|----------------|
| Backend Bundle | `packaging/backend/` | PyInstaller spec, hidden imports, data files |
| Frontend Build | `packaging/frontend/` | Vite build, asset hashing, shell injection |
| Shell Config | `packaging/shell/` | Electron/Tauri/pywebview config, IPC, menu, tray |
| Installers | `packaging/installers/` | WiX / NSIS / AppImage / deb scripts |
| Updater | `packaging/updater/` | Update server manifest, signature verify, apply |

### Acceptance Criteria
- `make package` produces signed installer for Windows + Linux
- Installer installs → start menu entry → launches → full app works (backend + frontend + 2D/3D)
- Auto-update: new version downloaded → verified → applied → restart → new version runs
- Single instance: second launch focuses existing window
- Tray icon: show/hide, quit, notifications for task completion
- Resource usage: <1 GB RAM idle (backend + frontend + shell)

### Tests
- Unit: updater signature verification, IPC protocol
- Integration: install → launch → run Phase 1 E2E flow → update → verify
- Contract: none new
- E2E (manual): clean VM → install → use for 10 min → update → verify data intact

### Manual Verification
1. Build installers on Windows + Ubuntu CI runners
2. Install on clean Windows 10 VM → launch → create company → task → office
3. Install on clean Ubuntu 24.04 VM → same flow
4. Publish update → app auto-updates → verify version bump
5. Check RAM: idle <1 GB; task running <1.5 GB

### Risks / Rollback
| Risk | Mitigation | Rollback |
|------|------------|----------|
| Shell memory overhead | Tauri preferred (lowest); measure early | Fallback to web-only distribution |
| Code signing cost/complexity | Start unsigned; add when budget allows | Unsigned with SHA256 verification |
| Backend bundle size | uv + pipx for minimal deps; strip binaries | Accept larger download |

### Gating Open Questions
- **OQ-01** (desktop shell) — must be resolved before packaging design
- **OQ-02** (web-first vs desktop-first) ✅ — web-first confirmed; packaging is polish

---

## Cross-Phase Dependency Graph

```
Phase 0 (Foundation)
    │
    ▼
Phase 1 (Smallest Slice) ◄── OQ-06, OQ-02, OQ-03
    │
    ▼
Phase 2 (Tasks, Approvals, Budgets)
    │
    ▼
Phase 3 (Tools, MCP, Sandbox) ◄── OQ-08, OQ-09
    │
    ▼
Phase 4 (Memory) ◄── OQ-10
    │
    ▼
Phase 5 (2D Office) ◄── OQ-03
    │
    ▼
Phase 6 (Collaboration/LAN) ◄── OQ-04
    │
    ▼
Phase 7 (3D Office)
    │
    ▼
Phase 8 (Desktop Packaging) ◄── OQ-01, OQ-02
```

---

## Open Questions Summary (Gating per Phase)

| Phase | Must Resolve | Can Defer |
|-------|--------------|-----------|
| 0 | OQ-06 ✓, OQ-03 ✓ | — |
| 1 | OQ-06 ✓, OQ-02 ✓, OQ-03 ✓ | — |
| 2 | — | — |
| 3 | OQ-08, OQ-09 (Phase 1 approach) | OQ-09 (container upgrade) |
| 4 | OQ-10 (policy) | — |
| 5 | OQ-03 ✓ | — |
| 6 | OQ-04 ✓ (LAN-only) | — |
| 7 | — | OQ-01 (shell GPU) |
| 8 | OQ-01, OQ-02 | — |

---

## Definition of Done (Per Phase)

A phase is **Completed** when:
1. All acceptance criteria verified (automated + manual)
2. All tests pass in CI (unit, integration, contract, e2e)
3. Manual verification checklist signed off
4. Documentation updated: API docs, architecture decision records, memory files
5. No `Blocking` or `Failed` tasks remain for the phase
6. User has approved the demo (for Phases 1, 5, 7, 8 — visible milestones)

---

## Next Steps

1. **✅ OQ-06 Confirmed** (2026-12-18): FastAPI + React + Three.js stack approved
2. **✅ OQ-02 Confirmed** (2026-12-18): Web-first for initial release
3. **✅ OQ-03 Confirmed** (2026-12-18): Arabic RTL UI priority
4. **✅ OQ-04 Confirmed** (2026-12-18): Local network only, VPN/Tailscale for remote access
5. **OAQ-05 Deferred** (2026-12-18): Pricing/licensing postponed
6. **OQ-01 Deferred** (2026-12-18): Desktop shell to be evaluated after Phase 1

---

## Implementation Decisions Registered

| Decision | Date | ADR |
|---|---|---|
| ADR-003: FastAPI + React + Three.js | 2026-12-18 | docs/DECISIONS.md |
| ADR-009: Web-First Initial Release | 2026-12-18 | docs/DECISIONS.md |
| ADR-010: Arabic RTL UI Priority | 2026-12-18 | docs/DECISIONS.md |
| ADR-011: Local Network Only | 2026-12-18 | docs/DECISIONS.md |
| ADR-012: Pricing/Licensing Deferred | 2026-12-18 | docs/DECISIONS.md |

---

*End of Roadmap. This document is a plan — code now exists: Phases 0–8 implemented. Implementation begins only after user approval at Mode D/E boundary.*
## Post-0.3.0: Tauri (Rust) desktop shell — approved by Yousef 2026-12-22
Replace Electron with Tauri for a much smaller installer and lower RAM, keeping the
React frontend and Python backend unchanged (ADR-013 migration path). Steps:
install Rust toolchain, scaffold src-tauri, port tray/background/sidecar management,
verify Windows/Linux builds in CI, compare size/RAM vs Electron, then switch
releases. Backend Rust rewrite is a separate later decision, not part of this.

## 0.4 features — seven ideas approved by Yousef 2026-12-22

Approved as one batch and implemented behind a single lazy-loaded
"الاجتماعات والنمو" (Meetings & growth) section; see `docs/FEATURES_0_4.md`
for how each works, its limits and its security notes.

1. **AI meetings** — employees meet around an agenda for a set number of
   rounds; the owner can intervene mid-meeting and must approve the
   resulting action items before they become real work.
2. **Autonomous workday + morning report** — recurring schedules run
   employee work at a set time/frequency; a morning report summarises what
   happened and what needs the owner.
3. **Marketplace** — install a skill from a URL and add employees from
   ready-made templates.
4. **Visual memory** — attach images (with title/description) to company
   memory so employees can refer to what things look like.
5. **Retail cash-on-delivery store template** — one click creates a
   company pre-set for a cash-on-delivery retail store (order intake,
   confirmation and shipping follow-up).
6. **PWA + notifications** — installable web app (manifest + service
   worker), browser notification permission, Web Push subscription and an
   in-app notification list with mark-as-read.
7. **Simulations** — run a hypothetical scenario with the employees before
   doing it for real; a simulation performs no real actions.

The Tauri (Rust) desktop-shell migration above **stays on the roadmap
unchanged** — these features are web/PWA work and neither replace nor
delay it; the same React frontend ships inside the Tauri shell later.
