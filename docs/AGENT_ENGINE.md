# NEXUS AI — Agent Engine

> **Historical design specification (2026-12-17).** Phases 0–8 and later
> upgrades are implemented; for current status see the root `README.md`
> and `CHANGELOG.md`. Where this document and the code disagree, the code wins.


**Status:** Draft (Mode B — awaiting Mode C consistency validation)  
**Last substantive update:** 2026-12-17  
**Source of truth:** `NEXUS_AI_MASTER_BRIEF.md` (master brief, not in public repo), [`PRODUCT_SPEC.md`](PRODUCT_SPEC.md), [`SYSTEM_ARCHITECTURE.md`](SYSTEM_ARCHITECTURE.md).

---

## 1. Employee Model & Profile

An AI employee in NEXUS AI is a persistent agent configuration managed by the agent runtime. 

### 1.1 Profile Structure
- **Identity:** UUID, display name, avatar, job title, role description, department, reporting manager.
- **Operating Policy:** System instructions / core system prompt, personality and communication style.
- **Model Configuration:** Assigned primary model, optional fallback model, task-specific model routing policy.
- **Capabilities & Permissions:** Enabled tool grants, execution scopes.
- **Memory & Autonomy:** Memory scope policy, autonomy mode (`manual`, `semi_autonomous`, `autonomous`), budget and usage limits.
- **Runtime State:** Current status (`idle`, `working`, `waiting_approval`, `waiting_input`, `blocked`, `paused`), current task reference, and historical trace references.

> **Crucial Invariant:** Job titles never imply permissions (SEC-015). A title such as "Manager" grants zero administrative or execution privileges unless explicitly authorized via `tool_grants` and access roles.

---

## 2. Agent Execution Lifecycle

When a task is dispatched to an employee, the agent runtime executes a traceable 13-step lifecycle:

```mermaid
flowchart TD
    A[1. Receive / Accept Task] --> B[2. Validate Task & Permissions]
    B --> C[3. Load Employee Profile & Scoped Memory]
    C --> D[4. Resolve Model & Provider Connection]
    D --> E[5. Model Planning / Response Call]
    E --> F{6. Tool Call Requested?}
    F -- no --> K[11. Validate Outcome against Requirements]
    F -- yes --> G[7. Validate Tool Call against Grants]
    G --> H{8. Approval Required?}
    H -- yes --> I[State: Waiting for Approval]
    I --> J[Human Approval / Rejection]
    J --> G
    H -- no --> L[9. Execute Tool in Sandbox / Policy]
    L --> M[10. Return Tool Results to Model]
    M --> E
    K --> N[12. Persist Results, Logs & Memory Updates]
    N --> O[13. Report Completion / Failure / Input Need]
```

1. **Receive / Accept Task:** Task moves from `Queued` to `Running`.
2. **Validate Task & Permissions:** Backend verifies employee authority.
3. **Load Profile & Memory:** Agent retrieves system instructions and relevant scoped memory.
4. **Resolve Model:** Primary model selected from catalog; fallback standby ready.
5. **Model Call:** Model receives prompt and context.
6. **Tool Request Evaluation:** Checks if model requested tool invocations.
7. **Tool Grant Check:** Verifies employee is granted the requested tool.
8. **Approval Gate:** If risk class or autonomy mode demands, halts and sets status to `Waiting for Approval`.
9. **Tool Execution:** Executes approved tool within sandbox and policy limits (SEC-030).
10. **Result Feeding:** Appends tool results (treated as untrusted data — SEC-040) back to the model context.
11. **Outcome Validation:** Checks task completion criteria.
12. **Persistence:** Saves outcomes, audit events, and memory updates to SQLite.
13. **Finalization:** Sets task status to `Completed`, `Failed`, or `Waiting for Input`.

---

## 3. Tool Calls, Approval Gates & Autonomy Modes

### 3.1 Autonomy Modes (Confirmed)
- **Manual:** Agent stops and requests human approval at every meaningful execution step.
- **Semi-autonomous:** Routine permitted actions run automatically; high-risk tools, external communication, or budget thresholds trigger approval gates.
- **Autonomous:** Agent executes within explicit permissions, time limits, and budget caps without human intervention (while hard authorization constraints remain strictly enforced).

### 3.2 Approval Workflow
```mermaid
sequenceDiagram
    participant A as Agent Runtime
    participant C as Capability System
    participant U as Human User (UI/API)
    participant DB as Database

    A->>C: Request tool invocation (e.g. file write / external API)
    C->>C: Check grant & risk classification
    alt Requires Approval (Semi-autonomous / High-Risk / Manual)
        C->>DB: Set task status: Waiting for Approval
        C->>U: Emit WebSocket event (Approval Required)
        U->>C: Submit approval (Approve / Reject)
        C->>DB: Resume task state
    end
    C->>C: Execute tool in sandbox / policy
    C-->>A: Tool result
```

---

## 4. Recovery, Persistence & Loop Safeguards

- **Crash Recovery:** All task steps and agent states are persisted in SQLite. If the host application restarts, interrupted `Running` tasks resume or fail cleanly per state machine rules, never silently vanishing (AGENT-040).
- **Anti-Circular Delegation:** Employees cannot enter runaway delegation loops. Maximum delegation depth is bounded by configuration, and circular task assignments are rejected.
- **Token & Cost Budgets:** Budgets are enforced per employee and company. Exceeding a budget halts new spending and surfaces a clear UI state (TASK-060).
- **Emergency Stop:** A global or employee-scoped emergency stop halts all active agent work at the next safe boundary (next model/tool step) and persists the halt across restarts (SEC-021).
