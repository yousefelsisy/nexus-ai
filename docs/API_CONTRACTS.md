# NEXUS AI — API Contracts

> **Historical design specification (2026-12-17).** Phases 0–8 and later
> upgrades are implemented; for current status see the root `README.md`
> and `CHANGELOG.md`. Where this document and the code disagree, the code wins.


**Status:** Draft (Mode B — awaiting Mode C consistency validation)
**Last substantive update:** 2026-12-17
**Source of truth:** `NEXUS_AI_MASTER_BRIEF.md` (master brief, not in public repo) §16; [`SYSTEM_ARCHITECTURE.md`](SYSTEM_ARCHITECTURE.md) §3, §10.4; [`DATABASE_SCHEMA.md`](DATABASE_SCHEMA.md).

Related: [COLLABORATION.md](COLLABORATION.md) (auth, roles), [SECURITY.md](SECURITY.md) (authN/authZ, error redaction), [LOCAL_DEPLOYMENT.md](LOCAL_DEPLOYMENT.md) (port, binding), [TASK_WORKFLOW_SYSTEM.md](TASK_WORKFLOW_SYSTEM.md) (status vocabulary), [UI_UX_SPEC.md](UI_UX_SPEC.md) (client states driven by these contracts).

> **All schemas below are Proposed** until Phase 1 freezes the wire format. Contracts follow the stack direction (FastAPI + WebSockets, SYSTEM_ARCHITECTURE §7); endpoints are grouped per resource and are the **single shared surface** for desktop and web clients (API-001) — no client-specific business logic or duplicate routes.


## Current contract notes (2026-12-27, code wins)

### Company delete vs archive, permissions

- `DELETE /companies/{id}` is a **true hard delete** (owner or company
  admin of that company only; member/viewer `403`, non-member `404`).
  It cascades in one transaction over every company-scoped row
  (employees, tasks, chats, memories, boards, memberships, invites,
  office layout, company skills/MCP servers incl. their stored
  secrets, …). User accounts, provider connections and user projects
  survive; projects are unlinked (`company_id: null`), folders kept.
  Response: the deleted snapshot with `status: "deleted"`,
  `deleted: true`, and `deleted_counts` per table (plus
  `projects_unlinked`). The UI must confirm before calling it; no
  server-side confirm token is required.
- Archive is separate and reversible: `POST /companies/{id}/archive`
  (admin+) or `PATCH /companies/{id}` with `status: "archived"` /
  `"active"`.
- Every `CompanyPublic` carries `my_role`, a `permissions` object
  (the exact matrix the backend enforces, incl.
  `can_delete_company`), and flat `can_delete_company` /
  `can_update_company` booleans. Owner/admin have every flag true
  for their own company and nothing in any other company. Company
  admin also manages admins/invites and deletes linked projects;
  the owner row itself cannot be demoted or removed.

### Login payload: default company + onboarding

`POST /auth/login`, `POST /auth/register` and `GET /auth/me` carry
account state so the UI needs no device-local guessing:

- `default_company_id` / `default_company {id, name, my_role}` /
  `has_company` / `company_count`: the oldest non-archived owned
  company, else oldest non-archived membership company, else null.
  An account with an existing company unlocks company pages
  immediately on login from this alone.
- `onboarding {status, should_show, path, step, used_before,
  completed_at}` (token responses also flatten
  `onboarding_should_show`): per-account, first-ever only, persisted
  server-side (`users.onboarding_*`, incl. `onboarding_completed_at`).
  `should_show` is true only while `pending`/`in_progress`.
  `path: "returning_choice"` only for the first-ever account on the
  install; every later new account is `path: "new"` with
  `used_before: false` (never the returning/restore branch).
  Existing accounts that finished, skipped, or predate the feature
  report `should_show: false` forever.
- `PATCH /auth/me/onboarding {status?, step?, used_before?}` persists
  wizard progress for the caller's account only and returns the
  onboarding object. Terminal states are sticky: a manual reopen
  never resurrects auto-open.

### LAN status truthfulness

`GET /lan/status` / `POST /lan/start` / `POST /lan/stop` return
`state` (`stopped|starting|running|stopping`), `starting`/`stopping`
booleans and a monotonic `state_version` (drop stale responses with
a lower version). From the moment stop begins, `running`/`enabled`/
`saved_enabled` are false; start/stop are idempotent, and a start
issued during a stop waits for it and then starts. See
[LAN_SERVER.md](LAN_SERVER.md).

---

## 1. REST conventions (API-010)

- **Base URL:** `http(s)://<host>:<port>/api/v1/` — versioned prefix; breaking changes bump the version.
- **Format:** JSON bodies, UTF-8; dates as ISO 8601 UTC; IDs as UUID strings.
- **Auth:** `Authorization: Bearer <session token>` on every route except `POST /auth/login`, `POST /auth/refresh`, and the unauthenticated `GET /health` (no company data on it).
- **Company context:** the active company is a request header `X-Company-Id`; the backend re-derives membership/authorization from the session (the header is a selector, not an authority — SEC-064).
- **CRUD verbs:** `GET` (list/read), `POST` (create/action), `PATCH` (partial update), `DELETE` (delete — where the subsystem permits; prefer archive semantics per ORG-021).
- **Actions that aren't CRUD:** `POST /<resource>/{id}/<action>` (e.g. `/tasks/{id}/cancel`, `/employees/{id}/pause`).
- **Pagination (API-011):** cursor-based — `?cursor=<opaque>&limit=<n>` (default 50, max 200); response envelope carries `next_cursor` and `has_more`.
- **Filtering/sorting:** `?status=&department_id=&q=` query params; sort via `?sort=field&order=asc|desc`. Filter sets per resource listed with the endpoint.
- **Idempotency:** mutating POSTs accept an optional `Idempotency-Key` header; replays within a window return the original result (Proposed).
- **Field visibility is server-side:** responses already filtered by the caller's permissions (SEC-062); clients must not rely on absent fields to detect "hidden" data.

## 2. Error format (API-020)

Every non-2xx response uses one envelope:

```json
{
  "error": {
    "code": "permission_denied",
    "message": "You do not have permission to edit this employee.",
    "details": { "required_permission": "employee.manage" },
    "trace_id": "8f14e45f-ea1b-4c3a-9d2e-7b1a2c3d4e5f"
  }
}
```

| Field | Rules |
| --- | --- |
| `code` | Stable machine-readable string from the registry below; never a provider-specific leak |
| `message` | Human-readable, safe to display; **never contains secrets or raw provider errors** (SEC-005, PROV-021) |
| `details` | Optional structured context; validated to be secret-free |
| `trace_id` | Matches the audit log and server logs (SEC-050); shown in UI error states so users can report it (UI-045) |

Standard `code` registry (initial set, Proposed):

| Code | HTTP | Meaning |
| --- | --- | --- |
| `unauthenticated` | 401 | Missing/invalid/expired session |
| `permission_denied` | 403 | Authenticated but not authorized (incl. cross-company ID guesses — same response, SEC-062) |
| `not_found` | 404 | Resource absent **or** invisible to caller |
| `validation_failed` | 422 | Schema/semantic validation; `details.fields[]` names offending fields |
| `conflict` | 409 | State conflict (e.g. reporting cycle ORG-012, duplicate workspace) |
| `dependency_blocked` | 409 | Delete/move blocked by references (ORG-011) |
| `budget_exhausted` | 402/409 | Task/scope budget exceeded (TASK-060) |
| `approval_required` | 202 | Action accepted but parked at an approval gate (body carries the approval reference) |
| `provider_unavailable` | 503 | Upstream provider outage (REL-002); `details.provider_connection_id` |
| `rate_limited` | 429 | Server-side rate limit; `Retry-After` header |
| `host_unavailable` | 503 | Core degraded mode / maintenance |
| `internal_error` | 500 | Unexpected; always logged with `trace_id` |

## 3. Key endpoints per resource

### 3.1 Auth & session

| Method & path | Purpose |
| --- | --- |
| `POST /auth/login` | Credential login → session token + expiry (SEC-060) |
| `POST /auth/refresh` | Rotate session |
| `POST /auth/logout` | Revoke current session |
| `GET /auth/me` | Authenticated user + company memberships/roles |
| `POST /invitations` · `POST /invitations/accept` · `DELETE /invitations/{id}` | Invitation lifecycle (COL-020..022) |

### 3.2 Companies & organization

| Method & path | Purpose |
| --- | --- |
| `GET/POST /companies` · `GET/PATCH/DELETE /companies/{id}` | Company CRUD (ORG-005) |
| `POST /companies/{id}/activate` | Switch active company (session re-auth context, SEC-064) |
| `GET/POST /companies/{id}/departments` · `PATCH/DELETE /departments/{id}` | Department lifecycle with dependency checks (ORG-010..012) |
| `GET/POST /employees` · `GET/PATCH/DELETE /employees/{id}` | Employee CRUD (ORG-020) |
| `POST /employees/{id}/archive` · `/pause` · `/resume` · `/duplicate` | Lifecycle actions (ORG-021, AGENT-030) |
| `PUT /employees/{id}/reporting-manager` | Reporting edge; cycle → `conflict` (ORG-012) |

### 3.3 Providers & models

| Method & path | Purpose |
| --- | --- |
| `GET/POST /provider-connections` · `GET/PATCH/DELETE /provider-connections/{id}` | Connection records; secret fields are **write-only** (SEC-065) |
| `POST /provider-connections/{id}/validate` | Safe credential validation → status, never echoes the secret (PROV-021) |
| `POST /provider-connections/{id}/discover` | Trigger model discovery → catalog diff |
| `GET /models?connection_id=&capability=&q=` | Unified catalog search/filter (PROV-030..045); entries carry capability provenance |
| `POST /models` | Manual registration fallback, flagged unverified (PROV-035) |
| `GET /provider-connections/{id}/health` | Last health check + status |

### 3.4 Tools & grants

| Method & path | Purpose |
| --- | --- |
| `GET /tools` | Tool registry with contracts (TOOL-010) |
| `GET/PUT /employees/{id}/tool-grants` | Grant management (TOOL-020) |
| `GET /approvals?status=pending` · `POST /approvals/{id}/approve|reject` | Human approval queue (TASK-030) |
| `GET/PUT /mcp-servers` | MCP server registration (TOOL-040) |

### 3.5 Tasks & projects

| Method & path | Purpose |
| --- | --- |
| `GET/POST /projects` · `GET/PATCH/DELETE /projects/{id}` | Project grouping |
| `GET/POST /tasks` · `GET/PATCH/DELETE /tasks/{id}` | Task CRUD; statuses restricted to the fixed vocabulary (TASK-010) |
| `POST /tasks/{id}/assign` · `/cancel` · `/retry` · `/delegate` | Actions; delegation runs anti-loop checks (TASK-040) |
| `GET /tasks/{id}/events` | Ordered execution trace (steps, tool calls, model calls) — the observability surface (AGENT-050) |
| `POST /tasks/{id}/input` | Provide requested human input (Waiting for Input → Running) |

### 3.6 Memory

| Method & path | Purpose |
| --- | --- |
| `GET /memory?scope=&scope_id=&q=` | List/search within permitted scopes (MEM-001) |
| `POST /memory` · `PATCH/DELETE /memory/{id}` | Create/edit/delete per scope rules (MEM-003) |
| `GET /memory/export?scope=...` | User-owned export |

### 3.7 Office

| Method & path | Purpose |
| --- | --- |
| `GET /companies/{id}/office-layout` · `PUT` | Canonical layout (single source for 2D+3D, OFF-020) |
| `POST /office-layout/versions` · `GET /office-layout/versions` | Layout versioning (OFF-033) |
| `GET /companies/{id}/office-state` | Live display state (employee positions, statuses) — read model |
| `PUT /workspaces/{employee_id}` | Desk/room assignment (OFF-032) |

### 3.8 Governance & system

| Method & path | Purpose |
| --- | --- |
| `GET /audit?actor=&type=&from=&to=` | Audit log query (SEC-050); read-gated by role |
| `GET/PUT /budgets?scope=` · `GET /usage` | Budgets + usage with provenance (PROV-045, TASK-060) |
| `POST /emergency-stop` · `POST /emergency-stop/release` | Global halt; explicit release (SEC-020/021) |
| `GET /memberships` · `PATCH /memberships/{id}` | Member roles; removal revokes access (COL-050) |
| `GET /health` (unauthenticated) | Liveness only — no company data |
| `GET /diagnostics` (auth) | Core version, DB status, secret-store availability, connection health |

## 4. Representative schemas

```json
// Employee (GET /employees/{id}) — fields filtered by caller permission
{
  "id": "uuid",
  "company_id": "uuid",
  "display_name": "Ada",
  "avatar_url": null,
  "job_title": "Backend Engineer",
  "role_description": "…",
  "department_id": "uuid|null",
  "reporting_manager_id": "uuid|null",
  "model": { "model_id": "uuid", "connection_id": "uuid", "display_name": "…", "provenance": "verified" },
  "fallback_model_id": null,
  "autonomy_mode": "semi_autonomous",
  "budget": { "max_tokens_per_task": 100000, "max_cost_usd": null },
  "status": "idle",
  "current_task_id": null,
  "created_at": "2026-12-17T10:00:00Z",
  "updated_at": "2026-12-17T10:00:00Z"
}
```

```json
// Task (GET /tasks/{id})
{
  "id": "uuid",
  "company_id": "uuid",
  "project_id": "uuid|null",
  "parent_task_id": null,
  "title": "Draft Q1 report",
  "description": "…",
  "status": "Running",
  "priority": "high",
  "assignee_employee_id": "uuid",
  "created_by_user_id": "uuid",
  "deadline": "2026-12-20T17:00:00Z",
  "dependencies": ["uuid"],
  "progress": { "percent": 40, "current_step": "summarizing sources" },
  "budget_state": { "tokens_used": 42000, "limit": 100000, "exhausted": false },
  "trace_id": "…",
  "created_at": "…", "updated_at": "…"
}
```

Task `status` values — exactly and only: `Draft, Queued, Running, Waiting for Approval, Waiting for Input, Blocked, Completed, Failed, Cancelled` (TASK-010; wire values snake_cased, e.g. `waiting_for_approval`). Invalid transitions are rejected `validation_failed` with the state machine reference.

## 5. WebSocket events (API-030)

- **Endpoint:** `ws(s)://<host>:<port>/api/v1/ws?company_id=<id>` — same session auth (token in `Sec-WebSocket-Protocol` or a one-time ticket from `POST /auth/ws-ticket`, Proposed).
- **Envelopes are JSON** with a common shape:

```json
{ "type": "task.status_changed", "company_id": "uuid", "trace_id": "…", "data": { "task_id": "uuid", "from": "Queued", "to": "Running" }, "seq": 1284, "ts": "2026-12-17T10:00:05Z" }
```

- **Monotonic `seq` per connection** enables gap detection; clients resync via REST snapshots (the WS-primary/snapshot-fallback strategy of SYSTEM_ARCHITECTURE §10.4).

| Event type | Payload | Notes |
| --- | --- | --- |
| `task.status_changed` | task_id, from, to | Every transition (TASK-020) |
| `task.progress` | task_id, percent, current_step | Throttled |
| `task.awaiting_approval` | task_id, approval_id, tool summary + originating context | Surfaces the injection-aware approval prompt (SEC-071) |
| `employee.status_changed` | employee_id, status, current_task_id | `idle/working/waiting_approval/waiting_input/blocked/paused` |
| `employee.updated` | employee_id, changed fields | Profile edits |
| `office.state_changed` | layout_version, changed workspaces/statuses | Drives 2D and 3D identically (OFF-020) |
| `model_catalog.updated` | connection_id, added/changed/removed model IDs | Discovery refresh |
| `connection.health_changed` | connection_id, status | Provider outage visibility (REL-002) |
| `budget.threshold_reached` | scope, used, limit | UI-035 usage visibility |
| `membership.changed` | user_id, role, effect | Includes own-session revocation events (COL-050) |
| `emergency_stop.changed` | active: bool, by_user_id | Global halt state (SEC-020) |
| `host.status` | `available / degraded / shutting_down` | COL-030 availability honesty |

- **Subscription model:** clients receive events for their active company only; fine-grained topic filters (`?topics=task,office`) are Proposed. Authorization is evaluated at event-emit time — a member who loses permission mid-session stops receiving events for those objects (SEC-062).

## 6. Consistency notes

- Statuses, roles, event names, and error codes use the **exact vocabulary** defined here and in [TASK_WORKFLOW_SYSTEM.md](TASK_WORKFLOW_SYSTEM.md)/[COLLABORATION.md](COLLABORATION.md) — no synonyms (brief §7 naming rule).
- Everything a client can do is a documented endpoint here; no side channels, no client-embedded business rules (API-001).
- Testing contract: every endpoint/event in this document is the checklist source for the API test suite (TEST prefix IDs assigned in [TESTING.md](TESTING.md) when authored).

## 7. Requirement ID index

| ID | Summary | Section |
| --- | --- | --- |
| API-001 | One shared API + domain model for both clients | header, §6 |
| API-010/011 | REST conventions; pagination | §1 |
| API-020 | Error envelope + code registry | §2 |
| API-030 | WebSocket event contract | §5 |
| API-040 | Approval queue endpoints | §3.4 |
| API-050 | Emergency stop endpoints | §3.8 |
| API-060 | WS auth & resync strategy | §5 |
