# NEXUS AI — Virtual Office System

> **Historical design specification (2026-12-17).** Phases 0–8 and later
> upgrades are implemented; for current status see the root `README.md`
> and `CHANGELOG.md`. Where this document and the code disagree, the code wins.


**Status:** Draft (Mode B — awaiting Mode C consistency validation)  
**Last substantive update:** 2026-12-17  
**Source of truth:** `NEXUS_AI_MASTER_BRIEF.md` (master brief, not in public repo), [`PRODUCT_SPEC.md`](PRODUCT_SPEC.md), [`SYSTEM_ARCHITECTURE.md`](SYSTEM_ARCHITECTURE.md).

---

## 1. Overview & Core Philosophy

The Virtual Office System in NEXUS AI is a visual management interface representing a company's organizational layout, workspaces, and live agent activity. 

### Key Architectural Invariants
- **Not an Execution Engine:** The virtual office is a visualization and management layer, never the underlying execution engine. Agent reasoning, task orchestration, and tool execution happen securely in the backend agent runtime (`OFF-001`).
- **Single Source of Truth:** Both the 2D top-down view and the 3D interactive view derive their layout, furniture placement, and employee positioning from the exact same shared database schema (`OFF-002`).
- **Low-Resource Friendly:** The default view is a lightweight 2D top-down interface designed to run smoothly on modest hardware (e.g., Intel i3-3220, 8GB RAM) without requiring dedicated GPUs (`OFF-003`).
- **Honest Representation:** Visual animations (such as avatar presence or status badges) strictly reflect real backend states (`idle`, `working`, `waiting_approval`, `blocked`). Decorative animations are clearly demarcated and never fabricated to simulate work that is not actually occurring (`OFF-004`).

---

## 2. Dual-View Architecture (2D & 3D)

### 2.1 2D Top-Down View (Default)
- **Technology:** React-based canvas or SVG/DOM grid layout (`OFF-010`).
- **Purpose:** Provides high-density information, crystal-clear readability, fast loading times, and minimal CPU/memory overhead (`OFF-011`).
- **Features:** Room boundaries, desk locations, employee avatars, status indicators, task assignment tooltips, and quick action menus (`OFF-012`).

### 2.2 3D Interactive View (Three.js)
- **Technology:** Three.js low-poly 3D rendering engine (`OFF-020`).
- **Purpose:** Offers an immersive, customizable spatial view of the company office for users who prefer 3D navigation (`OFF-021`).
- **Performance Safeguards:** Low-poly asset libraries, shadow culling, adjustable rendering quality presets, and the ability to instantly fallback to 2D mode on weaker machines (`OFF-022`).

```mermaid
graph TD
    DB[(Shared Database Layout & State)] --> API[Backend API Layer]
    API --> WS[WebSocket Realtime Sync]
    WS --> View2D[2D Top-Down UI (Default)]
    WS --> View3D[3D Three.js UI (Optional)]
```

---

## 3. Custom Office Builder

Users can design and customize their virtual offices without writing code:
- **Room & Partition Management:** Create, resize, delete, and rename rooms or department zones (`OFF-030`).
- **Furniture & Desks:** Place desks, meeting tables, whiteboards, and decorative items with intuitive grid snapping (`OFF-031`).
- **Employee Workspaces:** Assign specific desks or offices to AI employees, linking physical office positions directly to employee records (`OFF-032`).
- **Layout Persistence:** Office layouts are stored as structured JSON snapshots in SQLite, supporting versioning, export, and import (`OFF-033`).

---

## 4. Employee Inspection & Interaction

Clicking an employee avatar or desk in either the 2D or 3D view opens an inspection panel displaying:
- **Identity & Role:** Display name, job title, department, and reporting manager (`OFF-040`).
- **Live Status:** Current state (`idle`, `working`, `waiting_approval`, `waiting_input`, `blocked`) with real-time WebSocket updates (`OFF-041`).
- **Active Task:** Title, progress percentage, elapsed time, and current sub-step of the active task (`OFF-042`).
- **Recent Activity:** Summary of recent tool invocations and milestone achievements (`OFF-043`).
- **Management Actions:** Quick buttons to pause/resume the employee, assign a new task, view memory, or modify configuration (subject to user permissions) (`OFF-044`).

---

## 5. Honest Representation Policy

To maintain absolute user trust:
- **No Faux Work:** Avatars do not perform simulated typing animations unless an agent is actively executing a model call or tool invocation (`OFF-050`).
- **Transparent Status:** If an agent is waiting for human approval (`waiting_approval`), its office representation clearly displays an approval badge rather than hiding the block (`OFF-051`).

---

## Summary of Key Requirement IDs
- `OFF-001` through `OFF-004`: Architectural invariants and honest state representation.
- `OFF-010` through `OFF-012`: 2D top-down view specifications.
- `OFF-020` through `OFF-022`: 3D Three.js view and performance safeguards.
- `OFF-030` through `OFF-033`: Custom office builder features.
- `OFF-040` through `OFF-044`: Employee inspection and interaction panel.
- `OFF-050` through `OFF-051`: Honest representation rules.
