# NEXUS AI — Task & Workflow System

> **Historical design specification (2026-12-17).** Phases 0–8 and later
> upgrades are implemented; for current status see the root `README.md`
> and `CHANGELOG.md`. Where this document and the code disagree, the code wins.


**Status:** Draft (Mode B — awaiting Mode C consistency validation)  
**Last substantive update:** 2026-12-17  
**Source of truth:** `NEXUS_AI_MASTER_BRIEF.md` (master brief, not in public repo), [`PRODUCT_SPEC.md`](PRODUCT_SPEC.md), [`SYSTEM_ARCHITECTURE.md`](SYSTEM_ARCHITECTURE.md), [`AGENT_ENGINE.md`](AGENT_ENGINE.md).

---

## 1. Overview & Core Philosophy

The Task & Workflow System in NEXUS AI manages how work is planned, assigned, executed, monitored, and reviewed across AI employees and human users. Unlike a simple conversational chat transcript, tasks are first-class persistent database entities with explicit states, lifecycles, dependencies, budgets, and audit logs.

### Key Architectural Invariants
- **Persistence First:** Task state, execution steps, and subtask trees are fully persisted in SQLite, ensuring resilience against host restarts or process crashes (`TASK-001`).
- **Strict Status Vocabulary:** Task states follow an unambiguous 9-status lifecycle shared across the backend, desktop, and web clients (`TASK-002`).
- **Bounded Delegation:** Autonomous subtask delegation between employees is strictly bounded by depth limits, circular reference checks, and parent budgets to prevent runaway loops (`TASK-003`).
- **Resource Concurrency Control:** Worker execution is capped by configurable concurrency limits tailored to modest hardware (e.g., Intel i3-3220 / 8GB RAM) (`TASK-004`).

---

## 2. Task Lifecycle & Status State Machine

Every task in NEXUS AI moves through a well-defined lifecycle. Introducing synonyms or custom out-of-band states is strictly prohibited.

### 2.1 Authorized Status Vocabulary (Confirmed)
1. **Draft:** Task is being formulated by a user or supervisor; not yet dispatched to an employee.
2. **Queued:** Task is assigned and waiting in the employee's input queue for available worker capacity.
3. **Running:** Employee agent runtime is actively processing the task (planning, calling model, invoking tools).
4. **Waiting for Approval:** Execution paused pending human approval for a high-risk tool call or policy boundary.
5. **Waiting for Input:** Paused because the employee requires clarification, missing files, or human response.
6. **Blocked:** Unable to proceed due to an unmet task dependency, missing resource, or provider timeout.
7. **Completed:** Task successfully finished; outputs and artifacts recorded.
8. **Failed:** Task terminated due to unhandled error, budget exhaustion, or tool failure after retries.
9. **Cancelled:** Explicitly terminated by a user or supervisor before completion.

### 2.2 Task State Transition Diagram
```mermaid
stateDiagram-v2
    [*] --> Draft
    Draft --> Queued : Dispatch / Assign
    Queued --> Running : Worker Scheduled
    Running --> WaitingForApproval : Risk / Policy Gate
    WaitingForApproval --> Running : Approved
    WaitingForApproval --> Cancelled : Rejected / Cancelled
    Running --> WaitingForInput : Clarification Needed
    WaitingForInput --> Running : Input Provided
    Running --> Blocked : Dependency / Error
    Blocked --> Queued : Dependency Resolved
    Running --> Completed : Success
    Running --> Failed : Unrecoverable Error
    Running --> Cancelled : User Cancel
    Queued --> Cancelled : User Cancel
    Blocked --> Cancelled : User Cancel
```

---

## 3. Projects, Task Hierarchies & Subtask Delegation

### 3.1 Projects & Grouping
- **Project Scope:** Tasks are optionally grouped into projects within a company. Projects track aggregate status, total token consumption, financial cost, and milestone progress (`TASK-010`).
- **Task Dependencies:** Tasks can specify predecessor dependencies (`blocked_by`). A task in `Queued` state cannot transition to `Running` until all predecessor tasks reach `Completed` (`TASK-011`).

### 3.2 Subtask Delegation & Anti-Loop Safeguards
Employees with supervisory or collaborative roles may delegate subtasks to other employees or agents. To prevent infinite agent loops and cascade failures:
- **Maximum Delegation Depth (Confirmed):** Default maximum nesting depth is 3 levels. Attempting delegation beyond max depth triggers a failure event rather than spawning deeper child tasks (`TASK-020`).
- **Circular Reference Detection (Confirmed):** The backend graph validator checks the assignee chain prior to assignment. If employee A delegates to B who delegates back to A (or to an ancestor), the assignment is rejected with a `CircularDelegationError` (`TASK-021`).
- **Budget Inheritance (Confirmed):** Child tasks inherit a slice of the parent task's token and cost budget. Exhausting the child budget halts execution and returns control to the parent task (`TASK-022`).

---

## 4. Queues, Concurrency Limits & Resource Management

### 4.1 Employee Work Queues
Each employee maintains an inbound task queue. By default, queues operate on FIFO priority order, with overrides for priority flags (`urgent`, `normal`, `background`) (`TASK-030`).

### 4.2 Concurrency Limits for Low-End Hardware
To ensure NEXUS AI runs smoothly on modest development machines (e.g. 2-core i3-3220, 8GB RAM), global and employee-level concurrency limits are enforced:
- **Default Global Concurrency:** Maximum 3 concurrent active agent tasks across the entire company by default (`TASK-040`).
- **Per-Employee Concurrency:** Maximum 1 active running task per employee unless explicitly configured otherwise (`TASK-041`).
- **Background Task Throttling:** Background research or indexing tasks automatically yield CPU/memory priority to user-interactive tasks (`TASK-042`).

---

## 5. Retries, Timeouts, Cancellation & Crash Recovery

### 5.1 Retries & Timeouts
- **Transient Provider Errors:** Rate limits (HTTP 429) or transient server errors (HTTP 5xx) trigger exponential backoff retries up to a maximum of 3 attempts (`TASK-050`).
- **Tool Timeouts:** External tool executions and MCP calls have strict configurable timeouts (default 60 seconds). Exceeding the timeout terminates the tool subprocess and marks the step as failed (`TASK-051`).

### 5.2 Cancellation & Emergency Stop
- **Graceful Cancellation:** Cancelling a running task signals the agent runtime to finish the current atomic model/tool step, save state as `Cancelled`, and release worker locks (`TASK-052`).
- **Emergency Stop:** A global emergency stop immediately halts all active workers, revokes pending tool permissions, and persists state across all companies (`TASK-053`).

### 5.3 Crash Recovery
If the NEXUS AI host backend terminates unexpectedly (power loss, process crash):
- On startup, the task orchestrator scans SQLite for tasks stuck in `Running` state (`TASK-060`).
- Tasks whose heartbeats expired are safely transitioned to `Failed` (or `Queued` if configured for safe auto-resume), with audit logs recording the interruption (`TASK-061`).

---

## 6. Budgets, Cost Tracking & Usage Metrics

To prevent runaway API costs, financial and token budgets are enforced:
- **Token Tracking:** Every model call logs prompt tokens, completion tokens, and provider-reported cost (`TASK-070`).
- **Company & Employee Budgets:** Admins can set daily/monthly spending caps per employee and per company (`TASK-071`).
- **Hard Enforcement:** When a budget threshold (e.g., 90%, 100%) is reached, the system emits an alert and blocks further unapproved model calls for that employee/company until reset or increased by an administrator (`TASK-072`).

---

## Summary of Key Requirement IDs
- `TASK-001` through `TASK-004`: Persistence and core workflow invariants.
- `TASK-010` through `TASK-011`: Projects and dependencies.
- `TASK-020` through `TASK-022`: Delegation and anti-loop safeguards.
- `TASK-030` through `TASK-042`: Queues and hardware concurrency caps.
- `TASK-050` through `TASK-061`: Retries, cancellation, and crash recovery.
- `TASK-070` through `TASK-072`: Budgets and usage enforcement.
