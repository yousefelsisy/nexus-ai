# NEXUS AI — Product Specification

> **Historical design specification (2026-12-17).** Phases 0–8 and later
> upgrades are implemented; for current status see the root `README.md`
> and `CHANGELOG.md`. Where this document and the code disagree, the code wins.


**Status:** Draft (Mode B — awaiting Mode C consistency validation)
**Last substantive update:** 2026-12-17
**Source of truth:** `NEXUS_AI_MASTER_BRIEF.md` (master brief, not in public repo). Where this document adds detail beyond the brief, the addition is labeled **Proposed** until the user confirms it.

Related: [SYSTEM_ARCHITECTURE.md](SYSTEM_ARCHITECTURE.md), and the future subsystem specs listed in the master brief §16.

---

## 1. Product definition

NEXUS AI is a **local-first platform for creating and operating virtual companies staffed by configurable AI employees (agents)**.

The core product is an **extensible company-and-agent operating system**: user-defined organizations, dynamic agents, a universal provider/model layer, an extensible tool system, a first-class task system, controlled memory, and observable, human-controlled execution. The virtual office (2D/3D) is **one interface** onto that system — not the product's core, and never its execution engine.

### 1.1 Explicit non-goals

- **Not** a multi-persona chatbot. Chat is one interaction surface among several; the primary abstraction is the task, not the conversation.
- **Not** a 3D game. The office is visualization + navigation; animations must reflect real system state or be clearly decorative (OFF-030).
- **Not** a cloud SaaS by default. The core runs on the user's computer; cloud components are separately evaluated capabilities (SEC-012, COL-020).
- **Not** a fixed-structure business simulator. No hardcoded departments, job titles, org charts, or company types (ORG-001).

### 1.2 Product principles (Confirmed)

| # | Principle | Consequence |
| --- | --- | --- |
| P1 | User-defined structure | Companies, departments, roles, reporting lines, workflows are all data, not code |
| P2 | Provider independence | Providers/models are adapter + catalog entries; provider logic isolated from runtime (PROV-001) |
| P3 | Model flexibility | Per-employee model choice, optional fallbacks, optional task-type routing (PROV-050) |
| P4 | Capability extensibility | New tools/integrations without engine redesign (TOOL-001) |
| P5 | Local-first | Core services + data on the user's machine by default (DEP-001) |
| P6 | Team collaboration | Owners invite members; permissions are granular (COL-001) |
| P7 | Observable execution | What an agent is doing, waiting on, which tools it used, what it produced (AGENT-050) |
| P8 | Human control | Permissions, approval gates, budgets, logs, emergency stop (SEC-020) |
| P9 | Progressive performance | Usable on modest hardware; 2D is the low-resource default (PERF-001) |
| P10 | Honest capability reporting | Unsupported/unverified features shown as such, never implied available (PROV-040) |

---

## 2. Users and personas

| Persona | Description | Primary value | Key workflows |
| --- | --- | --- | --- |
| **Solo operator ("Alex")** | Runs one-person companies on a modest PC; may run several companies for different ventures | Delegate whole workstreams to agents with control and cost visibility | Create company, connect one or two providers, hire 3–10 employees, run tasks in manual/semi-autonomous mode |
| **Team owner ("host")** | Hosts a shared company on their machine; invites teammates | Shared virtual company without a cloud deployment | Invite members, assign roles, monitor budgets/audit, manage provider credentials |
| **Team member** | Joins a hosted company from their own laptop (web client typical) | Work tasks, watch progress, no host-side setup | Browse office, assign/check tasks, approve requests within their permission scope |
| **Tinkerer / power user** | Wants custom providers, local model endpoints, custom tools, MCP servers | Extensibility without engine modification | Add custom adapter/connection, register tools, tune autonomy and limits |

**Unknown:** monetization/persona prioritization for first release. **Deferred:** mobile-client persona (must not be a first-release target — brief §4.3).

---

## 3. Use cases

Priority: **P0** = first-release core, **P1** = early follow-up, **P2** = later. (Priorities are **Proposed**; the brief fixes scope but not release slicing.)

### UC-01 — Create and structure a company (P0)
Actor: any authenticated user with permission. Create a company (name, description, logo, optional business category); add custom departments/sub-departments; arrange reporting relationships among employees. Renaming, moving, archiving, deleting departments must run dependency checks; reporting cycles and orphaned assignments are rejected (ORG-010).

**Acceptance criteria**
1. A user can create ≥ 2 independent companies and switch between them without state bleed (ORG-005).
2. A company with zero departments/employees is valid and presents setup guidance, not an error (UI-020).
3. Deleting a department containing employees or active tasks is blocked with a clear explanation, or requires explicit reassignment (ORG-011).
4. A reporting edge that would create a cycle is rejected at the API with a specific error (ORG-012).
5. No screen assumes a CEO/HR/Engineering structure exists (ORG-002).

### UC-02 — Connect an AI provider and build the model catalog (P0)
Actor: user with provider-credential permission. Add a connection (adapter type, display name, base URL, auth method, secret reference — never a raw secret in ordinary app data, PROV-020). The system validates the endpoint safely, attempts model discovery, normalizes discovered metadata into the unified catalog, records capabilities with uncertainty where metadata is untrustworthy (PROV-030), and marks unavailable/unverified/requires-configuration models clearly (PROV-040). Multiple connections of the same adapter type are independently configurable (PROV-025). Providers with no discovery endpoint are still usable via manual model registration (PROV-035).

**Acceptance criteria**
1. Adding a connection with an invalid credential produces a safe validation error; no secret is echoed in the error or logs (PROV-021, SEC-005).
2. Two connections of the same adapter type (e.g., two OpenAI-compatible endpoints) appear as distinct catalog sources (PROV-025).
3. A provider with no model-listing API can still be used by manually registering a model ID; the catalog entry is marked "manually registered, unverified" (PROV-035).
4. Model names colliding across providers are disambiguated by connection identity; the provider's exact model ID is retained (PROV-032).
5. Every catalog entry shows a capability provenance: verified / adapter-known / unknown (PROV-038).

### UC-03 — Hire and configure an AI employee (P0)
Actor: user with employee-management permission. Create an employee: display name, optional avatar, job title, role description, department, optional reporting manager, personality/communication preferences, system instructions, assigned model + connection (chosen from the catalog via search/filter — never typed by hand in normal use, PROV-060), optional fallback model, optional task-type model policy, enabled tools + permissions, memory policy/scope, autonomy mode, budget/usage limits. Duplicate, pause, resume, archive, delete employees (ORG-020); deletion prefers archival where it would break auditability (ORG-021).

**Acceptance criteria**
1. An employee can be created referencing only models that exist in the catalog; free-text model entry is behind an explicit advanced path (PROV-060).
2. Job title has zero effect on permissions; a "Manager"-titled agent has only the permissions explicitly granted (SEC-015).
3. Pausing an employee stops new work and cancels/holds in-flight work per a defined policy, and resuming restores it cleanly (AGENT-030).
4. Deleting an employee with task history archives rather than destroys, preserving audit trails (ORG-021).
5. Two employees with identical titles but different tool grants behave per their grants (SEC-015).

### UC-04 — Assign and run a task (P0)
Actor: user, or an authorized agent delegating. Create a task (description, priority, owner/assignee, deadline, dependencies), assign to one employee or a group; the agent executes per the lifecycle in §5, producing structured results, progress updates, and audit events. Task statuses: **Draft, Queued, Running, Waiting for Approval, Waiting for Input, Blocked, Completed, Failed, Cancelled** (TASK-010 — exact set, no synonyms elsewhere).

**Acceptance criteria**
1. Every task transition is valid per the state machine in [TASK_WORKFLOW_SYSTEM.md] (to be authored) and every transition emits an audit event (TASK-020).
2. A task survives an application restart: after restart, interrupted Running tasks recover or fail cleanly per persisted state, never silently vanish (AGENT-040).
3. A Waiting-for-Approval task is resumable by an authorized human from any client (desktop or web) (TASK-030).
4. Circular delegation is detected and stopped with a recorded reason; delegation depth is bounded by configuration (TASK-040).
5. Cancelling a Running task stops the agent's next model/tool step at the earliest safe boundary and records partial results (TASK-050).

### UC-05 — Observe work in the office (P0)
Actor: any viewer. Open the company office in 2D (default) or 3D; see rooms/desks assigned to employees; click an employee to see identity, title, department, manager, current status, current task, recent activity, and — permission-gated — model/tools/task progress (OFF-010). Both views render from the same layout + state data (OFF-020).

**Acceptance criteria**
1. Identical employee/task state is shown in 2D and 3D for the same moment (OFF-020).
2. Clicking an employee shows real data only; no fabricated motion presented as work (OFF-030).
3. A viewer without tool/model permission sees the employee card without those fields — enforced server-side, not just hidden (SEC-010).
4. The 2D view remains responsive on the reference low-end hardware (i3-3220/8 GB/HD 2500) with 50 employees and active task churn (PERF-005 — to be measured before claiming).

### UC-06 — Build a custom office (P1)
Actor: user with office-edit permission. Create/remove/resize rooms, place desks and furniture, assign employees to workspaces, define department areas, save layout versions, switch 2D/3D, with snapping/collision constraints and undo/redo for meaningful actions (OFF-040).

**Acceptance criteria**
1. A layout edited in the builder renders identically (semantically) in both views after save.
2. Two desks cannot overlap or overlap a wall; violations are prevented or flagged (OFF-041).
3. Undo/redo covers move, add, remove, resize; refresh-after-undo produces no ghost state (OFF-042 — feasibility **Proposed**; degrade gracefully if not met).

### UC-07 — Grant and enforce tool capabilities (P0)
Actor: user with tool permission grants tools to employees. Tools have formal contracts (ID/version, schemas, execution adapter, permissions, auth, timeout/retry, rate limits, risk class, audit policy, compatibility — TOOL-010). Backend enforces every invocation against the grant; approval gates apply per risk class and autonomy mode (TOOL-020). Untrusted code runs sandboxed with resource limits (SEC-030).

**Acceptance criteria**
1. A tool call not covered by the employee's grant is rejected by the backend with an audit event — including when the model requests it (TOOL-020, SEC-010).
2. A destructive or externally visible action classified high-risk requires approval unless the mode + policy explicitly exempts it (TOOL-021).
3. Tool logs never contain secrets; outputs are redacted per the tool's audit policy (SEC-005).
4. A sandboxed-code tool cannot read outside explicitly granted directories or reach the network against policy (SEC-031).

### UC-08 — Collaborate as a team on a hosted company (P1)
Actor: owner + invited members. Owner invites members (email/username flow **Proposed**), assigns company roles (Owner/Administrator/Manager/Member/Viewer as the starting set — COL-010). Members authenticate, see the shared company over the trusted local network, and work within their grants. Host availability is visible; when the host is down, hosted company services are unavailable and the UI says so (COL-030). Provider API keys are never shared with members; execution happens host-side with usage visibility (COL-040).

**Acceptance criteria**
1. Every protected operation is authorized by the backend; e.g., a Viewer calling the mutation API directly gets a permission error (SEC-010).
2. When the host machine goes offline mid-session, clients show a "host unavailable" state and reconnect cleanly when it returns (COL-030).
3. A member can perform work using an employee backed by the owner's provider key without ever receiving that key (COL-040).
4. Invitation acceptance is auditable; membership removal revokes access at the next authorization check (COL-050).

### UC-09 — Control costs, limits, and emergencies (P0)
Actor: user/owner. Set budgets and usage limits per employee/company; view usage where provider data is available; emergency-stop an employee or all active work (SEC-020).

**Acceptance criteria**
1. Exceeding a budget stops new spending for that scope and surfaces a clear state; already-committed steps resolve per policy (TASK-060).
2. Emergency stop halts all in-flight agent work within one safe boundary (next model/tool step) and persists the halt across restart (SEC-021).
3. Usage reports distinguish provider-reported cost from local estimates; unavailable data is shown as unknown, not zero (PROV-045).

### UC-10 — Extend the system (P1/P2)
Actor: power user/developer. Add custom API connectors, user-created tools (validated + permissioned, TOOL-030), MCP servers (TOOL-040 — evaluation **Proposed**), extension/plugin packages (TOOL-050 — **Proposed**). Extensions gain least-privilege access only (TOOL-060). Also: automatic model-routing policy per employee (PROV-070 — **Proposed**), optional templates for common company structures (ORG-030 — **Deferred** past first release; templates are starting points, never constraints).

---

## 4. Key workflows

### 4.1 Task execution (end-to-end)

```mermaid
sequenceDiagram
    actor U as User
    participant T as Task System
    participant A as Agent Runtime
    participant P as Provider Layer
    participant Cap as Capability System
    participant M as Memory System

    U->>T: Create task → assign employee
    T->>T: Validate → status: Queued
    T->>A: Dispatch (within worker limits)
    A->>A: status: Running; load profile + permissions
    A->>M: Retrieve task-relevant memory (scoped)
    A->>P: Model call (primary model/connection)
    P-->>A: Plan / response / tool request
    A->>Cap: Validate tool call against grants
    Cap-->>A: Denied | Auto-approved | Needs human approval
    Note over A,T: Needs approval → status: Waiting for Approval
    U->>T: Approve / reject
    Cap->>Cap: Execute tool (sandbox/policy)
    Cap-->>A: Tool result (untrusted input)
    A->>P: Continue with results
    P-->>A: Result / further steps
    A->>T: Structured outcome; status: Completed / Failed / Needs input
    A->>M: Persist memory per policy
    T->>T: Audit event for every transition
```

Full lifecycle rules (13 steps, recovery, retries, timeouts, cancellation) are specified in the brief §6.3 and will be elaborated in `docs/AGENT_ENGINE.md` and `docs/TASK_WORKFLOW_SYSTEM.md`.

### 4.2 Provider onboarding → model assignment

```mermaid
flowchart LR
    A[Add connection] --> B[Safe validation]
    B --> C{Adapter supports\ndiscovery?}
    C -- yes --> D[Discover models]
    C -- no --> E[Manual registration<br/>flagged unverified]
    D --> F[Normalize into unified catalog<br/>keep provider ID + connection identity]
    E --> F
    F --> G[Capability determination<br/>verified / adapter-known / unknown]
    G --> H[Catalog searchable in employee editor]
    H --> I[Employee selects model<br/>+ optional fallback]
```

### 4.3 Team collaboration (hosted company)

Owner adds connection → invites member → member authenticates → member works within grants → host goes offline → clients show unavailable state → host returns → reconnect + resync. Detailed in `docs/COLLABORATION.md` (to be authored).

---

## 5. Agent autonomy model (Confirmed)

| Mode | Behavior | Approval boundaries |
| --- | --- | --- |
| **Manual** | User initiates and approves meaningful steps | Every significant step |
| **Semi-autonomous** | Routine permitted steps run; configured boundaries require approval | Per configured boundary set (e.g., high-risk tools, external sends, spend thresholds) |
| **Autonomous** | Works within explicit permissions, budgets, time limits, scope | None beyond hard enforcement (permissions/budgets/scope remain active) |

Autonomy **never** bypasses authorization; all modes use the same permission system (brief §6.4). Autonomy mode is a property of the employee, changeable at any time; changes are audited.

---

## 6. UX requirements (summary)

Full detail belongs in `docs/UI_UX_SPEC.md` (to be authored). Confirmed requirements from the brief §15:

- Clear navigation between companies; consistent employee/task views (UI-010).
- Search and filtering for large lists — employees, tasks, models (UI-015).
- Useful empty states and setup guidance (UI-020).
- Loading, error, offline, and reconnect states, with clear distinction between local / connected / unavailable / degraded (UI-025).
- Accessible labels and keyboard navigation; responsive web layouts (UI-030).
- Visible cost/usage controls where provider data is available (UI-035).
- Clear confirmations for destructive actions (UI-040).
- Logs comprehensible to ordinary users (UI-045).
- No polishing decorative 3D before core workflows are reliable (UI-050).

---

## 7. Non-functional requirements

| ID | Requirement | Status |
| --- | --- | --- |
| PERF-001 | 2D view is the low-resource default; 3D is opt-in | Confirmed |
| PERF-002 | No local LLMs required; external APIs and lightweight local endpoints supported | Confirmed |
| PERF-003 | Default concurrency low (few concurrent agents); configurable upward | Confirmed (exact defaults **Proposed** in SYSTEM_ARCHITECTURE.md) |
| PERF-004 | 3D uses low-poly assets; no high-end GPU features required | Confirmed |
| PERF-005 | Stated min/recommended hardware only after measurement | Confirmed (blocks UC-05 criterion 4 until measured) |
| SEC-001..015 | See security summary §8 and future `docs/SECURITY.md` | Confirmed |
| REL-001 | Backup, restore, data export supported | Confirmed |
| REL-002 | Graceful handling of provider outages and network loss | Confirmed |

## 8. Security summary (product level)

Backend authorization on every protected operation (SEC-010); job title never implies permissions (SEC-015); approval gates + budgets + emergency stop (SEC-020); secrets only as references in app data, stored securely (SEC-005); sandboxed execution with filesystem/network restrictions (SEC-030); external content treated as untrusted — prompt injection cannot grant permissions or override instructions (SEC-040); audit logs with trace IDs, no secrets (SEC-050). Full threat model in `docs/SECURITY.md` (to be authored).

## 9. Acceptance for the product as a whole (Mode C/D input)

The product specification is considered implementable when:

1. Every P0 use case above has unambiguous acceptance criteria and a subsystem owner-document.
2. All subsystem documents (brief §16 list) exist and pass the consistency checklist in the brief §17 Step 4.
3. Open questions in `docs/OPEN_QUESTIONS.md` are either resolved or explicitly accepted as non-blocking for Phase 1.
4. `docs/ROADMAP.md` phases each carry testable acceptance criteria, beginning with foundation (structure, config, migrations, logging, error handling, auth boundaries, test infrastructure) — not 3D decoration.

## 10. Requirement ID index

Prefixes: `PROD-` product-level, `ORG-` organization/employees, `PROV-` providers/models, `TOOL-` tools/capabilities, `TASK-` tasks/workflow, `MEM-` memory, `OFF-` office, `COL-` collaboration, `SEC-` security, `PERF-` performance/reliability, `UI-` UX. IDs referenced above are assigned here for cross-document tracing; detailed indexes accumulate in each subsystem document.

| ID | Summary | Section |
| --- | --- | --- |
| ORG-001/002 | Data-driven org structure; no fixed structures | §1.1, UC-01 |
| ORG-005 | Multiple companies, isolation | UC-01 |
| ORG-010..012 | Department lifecycle, dependency checks, cycle prevention | UC-01 |
| ORG-020/021 | Employee lifecycle; archive-over-delete | UC-03 |
| ORG-030 | Optional templates as starting points | UC-10 |
| PROV-001 | Adapter architecture, no hardcoded list | §1.2 P2 |
| PROV-020/021 | Connection records; secret references; safe validation | UC-02 |
| PROV-025 | Multiple connections per adapter type | UC-02 |
| PROV-030..038 | Discovery, normalization, capability provenance | UC-02 |
| PROV-032 | Cross-provider name collisions disambiguated | UC-02 |
| PROV-035 | Manual registration fallback | UC-02 |
| PROV-040/045 | Honest availability/capability display; cost provenance | UC-02, UC-09 |
| PROV-050/060/070 | Model assignment/fallback/routing; catalog UX | §1.2 P3, UC-03, UC-10 |
| TOOL-010..060 | Tool contracts, enforcement, extensions, least privilege | UC-07, UC-10 |
| TASK-010..060 | Status set, state machine + audit, approvals, anti-loops, cancellation, budgets | UC-04, UC-09 |
| AGENT-030/040/050 | Pause/resume, persistence/recovery, observability | UC-03, UC-04, §1.2 P7 |
| MEM-001 | Scoped, access-controlled memory | §5 of brief; future MEMORY_SYSTEM doc |
| OFF-010..042 | Office views, shared data, honest visuals, builder | UC-05, UC-06 |
| COL-010..050 | Roles, invitations, host availability, key isolation, revocation | UC-08 |
| SEC-005..050 | Security baseline | §8 |
| PERF-001..005 | Performance strategy | §7 |
| UI-010..050 | UX requirements | §6 |
