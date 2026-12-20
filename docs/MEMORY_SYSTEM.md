# NEXUS AI — Memory & Knowledge System

> **Historical design specification (2026-12-17).** Phases 0–8 and later
> upgrades are implemented; for current status see the root `README.md`
> and `CHANGELOG.md`. Where this document and the code disagree, the code wins.


**Status:** Draft (Mode B — awaiting Mode C consistency validation)  
**Last substantive update:** 2026-12-17  
**Source of truth:** `NEXUS_AI_MASTER_BRIEF.md` (master brief, not in public repo), [`PRODUCT_SPEC.md`](PRODUCT_SPEC.md), [`SYSTEM_ARCHITECTURE.md`](SYSTEM_ARCHITECTURE.md).

---

## 1. Overview & Core Philosophy

The Memory & Knowledge System in NEXUS AI provides structured, scoped retention of facts, guidelines, project context, and user preferences. Unlike an unbounded chat transcript dump, memory is governed by explicit scopes, read/write access policies, automated conflict resolution, and comprehensive user inspection and deletion controls.

### Key Architectural Invariants
- **Strict Scoping & Isolation:** Memories are bound to explicit scopes (Employee, Task, Department, Company, User). Cross-company memory leakage is architecturally prevented (`MEM-001`).
- **Verifiable Truth:** Recalled memory entries are treated as historical context rather than absolute dogma; outdated or conflicting memories are flagged and resolved (`MEM-002`).
- **User Ownership:** Users retain absolute authority to inspect, correct, export, or delete any stored memory record at any time (`MEM-003`).

---

## 2. Memory Scopes & Hierarchy

Memories in NEXUS AI are organized into five discrete hierarchical scopes, each with distinct access rules and lifespan characteristics.

### 2.1 Authorized Memory Scopes (Confirmed)
1. **Employee Memory (`employee`):** Private or semi-private notes, learned working style, and execution heuristics specific to an individual AI employee (`MEM-010`).
2. **Task/Project Memory (`task` / `project`):** Context, decisions, interim findings, and technical notes generated during the execution of a specific task or project (`MEM-011`).
3. **Department / Shared Team Memory (`department`):** Shared knowledge, guidelines, and standards accessible to all members (human and AI) assigned to a specific department (`MEM-012`).
4. **Company Knowledge (`company`):** High-level company policies, vision documents, tech stacks, and core resources accessible across the entire organization (`MEM-013`).
5. **User Preferences (`user`):** Cross-company preferences, communication style, and global instructions configured by a specific human user (`MEM-014`).

### 2.2 Memory Scope Access Matrix
```mermaid
graph TD
    subgraph Scopes
        E[Employee Memory]
        T[Task / Project Memory]
        D[Department Memory]
        C[Company Knowledge]
        U[User Preferences]
    end

    subgraph Access Rules
        E -->|Readable by| Agent_Owner[Assigned Agent & Supervisors]
        T -->|Readable by| Task_Team[Assigned Task Participants]
        D -->|Readable by| Dept_Members[All Department Members]
        C -->|Readable by| Company_Members[All Company Members]
        U -->|Readable by| User_Agents[Agents interacting with User]
    end
```

---

## 3. Memory Creation, Update & Retrieval

### 3.1 Creation & Extraction
- **Explicit Storage:** Users or agents can explicitly record a fact or rule into memory via tool calls or UI commands (`MEM-020`).
- **Summarized Extraction:** At the conclusion of a major task or project phase, the agent runtime can distill key learnings into persistent memory entries, subject to user review or policy (`MEM-021`).

### 3.2 Retrieval & Context Injection
- **Targeted Scoping:** When an agent begins a task, the runtime queries memory stores matching the task's company, department, project, and employee scope (`MEM-030`).
- **Relevance Ranking:** Retrieved memory chunks are ranked by semantic relevance and recency, then injected into the model context window as structured system context (`MEM-031`).
- **Verification Rule:** If a recalled memory references a specific file path, function, or API flag, the agent runtime or model must verify its current existence before acting on it (`MEM-032`).

---

## 4. Conflict Resolution & Stale Information

- **Conflict Detection:** When a newly recorded memory contradicts an existing memory within the same scope, the system flags the conflict for review or automatically supersedes the older entry based on timestamp and confidence (`MEM-040`).
- **Staleness Decay:** Memories older than a configurable threshold without reinforcement or access are marked as `stale` and archived rather than actively injected into prompts (`MEM-041`).

---

## 5. Privacy, Retention & Security

- **Cross-Company Isolation:** Multi-tenant database queries enforce company ID filters at the ORM layer. Company A's employees can never read Company B's memory records (`MEM-050`).
- **Secret Exclusion:** Automated filters scan memory write requests for potential secrets, API keys, and passwords, rejecting storage if sensitive patterns are detected (`MEM-051`).
- **Retention Policies:** Users can configure retention periods (e.g., retain task memory for 90 days, retain company knowledge indefinitely) (`MEM-052`).

---

## 6. User Inspection, Correction, Export & Deletion

NEXUS AI provides comprehensive transparency and control over all stored memories:
- **Inspection UI:** Users can view, search, and filter all memory records across employee, department, company, and user scopes (`MEM-060`).
- **Inline Correction:** Users can edit memory content directly in the management dashboard (`MEM-061`).
- **Exporting:** Users can export all memory data in structured JSON or Markdown format (`MEM-062`).
- **Deletion:** Users can selectively delete individual memory entries or wipe an entire scope instantly (`MEM-063`).

---

## Summary of Key Requirement IDs
- `MEM-001` through `MEM-003`: Core memory invariants and user ownership.
- `MEM-010` through `MEM-014`: Five authorized memory scopes.
- `MEM-020` through `MEM-022`: Creation and distillation.
- `MEM-030` through `MEM-032`: Retrieval and verification.
- `MEM-040` through `MEM-041`: Conflict resolution and staleness.
- `MEM-050` through `MEM-052`: Privacy, isolation, and retention.
- `MEM-060` through `MEM-063`: User inspection, correction, export, and deletion controls.
