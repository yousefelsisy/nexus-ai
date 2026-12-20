# NEXUS AI — UI/UX Specification

> **Historical design specification (2026-12-17).** Phases 0–8 and later
> upgrades are implemented; for current status see the root `README.md`
> and `CHANGELOG.md`. Where this document and the code disagree, the code wins.


**Status:** Reviewed (per ADR-010, OQ-03 confirmed 2026-12-18)
**Last substantive update:** 2026-12-18
**Source of truth:** `NEXUS_AI_MASTER_BRIEF.md` (master brief, not in public repo) §11, §15; [`PRODUCT_SPEC.md`](PRODUCT_SPEC.md) §6; [`OFFICE_SYSTEM.md`](OFFICE_SYSTEM.md); [`API_CONTRACTS.md`](API_CONTRACTS.md) (states/events this UI consumes).

Related: [OFFICE_SYSTEM.md](OFFICE_SYSTEM.md) (2D/3D views), [COLLABORATION.md](COLLABORATION.md) (roles drive available actions), [SECURITY.md](SECURITY.md) (permission-filtered data; approval prompts show originating context).

> Interaction details are **Proposed** unless marked Confirmed; Confirmed sources are brief §15 requirements (UI-010..050) and the shared-data/2D-default constraints (PERF-001, OFF-020).

---

## 1. Design principles

| # | Principle | Consequence |
| --- | --- | --- |
| UX-1 | **The company, not the chat, is the mental model** | Primary navigation is Company → People / Tasks / Office / Settings; chat is a per-employee or per-task surface, never the home screen (PRODUCT_SPEC §1.1) |
| UX-2 | **Generous spacing, no clutter** | Whitespace-first layouts; one primary action per region; progressive disclosure via secondary panels and detail drawers instead of dense permanent controls |
| UX-3 | **Honesty in every state** | Local / connected / degraded / unavailable are always distinguishable (UI-025); unverified capabilities render as "Unknown", never as available (PROV-040); decorative animation is labeled (OFF-030) |
| UX-4 | **Calm observability** | Live activity is ambient (status dots, subtle motion); detailed logs are one click away and written in plain language with trace IDs (UI-045) |
| UX-5 | **2D-first performance** | Every screen must be fully usable without the 3D view; 3D adds, never replaces (PERF-001, OFF-022) |
| UX-6 | **Confirmation proportional to risk** | Destructive/external actions confirm with typed or explicit confirmation; high-frequency routine actions never nag (UI-040) |
| UX-7 | **Bilingual by design** | Arabic/RTL support is a layout constraint from day one (§8), not a later retrofit |

## 2. Information architecture & navigation

```mermaid
flowchart TD
    L[Launch / Login] --> CS[Company Switcher + Home]
    CS --> OF[Office 2D default / 3D opt-in]
    CS --> PE[People — employees list & profiles]
    CS --> TA[Tasks & Projects]
    CS --> PR[Providers & Model Catalog]
    CS --> AP[Approvals Queue badge]
    CS --> AU[Audit & Usage]
    CS --> ST[Settings<br/>company + members + budgets]
    CS --> GL[Global Settings<br/>core, connections, appearance, language]
```

- **Persistent left rail** (collapsible) with section icons + labels; company switcher at top; global search (⌘/Ctrl-K) across employees, tasks, models (UI-015).
- **Contextual detail in right-side drawers** — employee profile, task detail, model card — so list context is never lost (supports UX-2).
- **Approvals are surfaced, not buried:** a badge-counted queue item in the rail; an in-office toast when a task under the current view enters *Waiting for Approval*.
- **Breadcrumbs** for Task → Project and Employee → Department.
- Responsive web layouts collapse the rail to icons under ~1024 px (UI-030).

## 3. Screen inventory

| Screen | Purpose | Key elements |
| --- | --- | --- |
| **Login / First run** | Authenticate; onboarding wizard (owner account → provider connection → first company) | Setup guidance for the zero-data state (UI-020) |
| **Home / Dashboard** | Company pulse | Active tasks, pending approvals, budget status, host/connection health strip (UI-025, UI-035) |
| **Office (2D)** | Default spatial view | Rooms, desks, status dots, click → employee drawer (OFF-010..012) |
| **Office (3D)** | Opt-in immersive view | Same data, low-poly; quality presets; instant "back to 2D" (OFF-022) |
| **Office builder** | Layout editing | Grid snapping, collision flags, undo/redo (UC-06, OFF-040..042) |
| **People** | Employee list | Search/filter by department, status, autonomy, model; bulk pause/resume |
| **Employee profile** | Configuration + activity | Identity, model picker (catalog search, PROV-060), tool grants, memory policy, autonomy, budget; tabs: Activity / Memory / Grants / Settings |
| **Tasks & Projects** | Work management | Board and list views; filters by status (exact TASK-010 vocabulary), assignee, project; task detail drawer with live event trace (AGENT-050) |
| **Approvals** | Human-in-the-loop queue | Each item shows requested action, risk class, originating context (SEC-071), approve/reject with optional note |
| **Providers & Catalog** | Connections + unified model catalog | Connection cards (status, last discovery), catalog table with capability provenance chips, "manually registered / unverified" flags (PROV-035/040) |
| **Audit & Usage** | Logs + spend | Plain-language activity feed with trace IDs; usage with provenance (provider-reported vs estimate; unknown ≠ zero — PROV-045) |
| **Settings (company)** | Members, roles, budgets, office defaults | Membership lifecycle (COL-020..022) |
| **Settings (global)** | Core service, security (sessions, emergency stop), appearance, language (ar/en), data (backup/export) | DEP-030/040 controls |

## 4. Interaction behavior

- **Selecting an employee** (People, or office click): drawer with identity, live status, current task progress, recent activity; management actions render only for permitted users — and the *server* filters the data (SEC-062; the client hides nothing as a security measure).
- **Task creation:** guided form; assignee picker (employee or group); dependency and delegation controls; submit → status *Draft* or *Queued* per user choice.
- **Approval flow:** task pauses with status *Waiting for Approval*; approval card shows the exact tool call, parameters summary, risk class, and the external content that triggered it; approve/reject resumes or cancels (TASK-030) from any client.
- **Waiting for Input:** task detail shows the agent's question; the user's reply resumes execution (`POST /tasks/{id}/input`).
- **Emergency stop:** prominent but guarded control (Settings + Home); requires explicit confirmation; activates instantly, persists across restart, and requires an explicit *release* action (SEC-020/021). While active, a persistent banner is shown everywhere.
- **Budgets:** each employee/company shows usage vs limit; nearing threshold triggers a passive warning; exhaustion pauses new work with a clear resume path (TASK-060, UI-035).
- **Destructive actions** (delete employee with history → *archive* by default; delete department with members → blocked with reassignment guidance, ORG-011/021): confirmation dialog states consequences explicitly.
- **Optimistic updates:** only for low-risk renames/moves; everything touching execution reflects server state (event-driven, API_CONTRACTS §5).

## 5. Required states for every async surface

Every list, card, drawer, and view implements all six:

| State | Display rules |
| --- | --- |
| **Empty** | Explains why it's empty and what to do next ("No employees yet — hire your first AI employee"); never a bare table (UI-020) |
| **Loading** | Skeletons matching final layout; no spinners alone; stale data stays visible during background refresh |
| **Error** | Plain-language message + trace ID + retry action (UI-045, API_CONTRACTS §2); no raw provider text |
| **Offline / host unavailable** | Distinguished banner: "Core unreachable" (client can't reach host) vs "Host offline" (COL-030); queued local actions are disabled, not silently dropped |
| **Degraded** | Core is up but a dependency (provider connection) is down: affected items show their own degraded chip (REL-002, API event `connection.health_changed`) |
| **Reconnecting** | After WS gap, explicit "Syncing…" indicator until the REST snapshot resync completes (API-060) |

Connection-state strip (persistent, subtle): **Local** (core on this machine) / **Connected** (host reachable) / **Degraded** / **Unavailable** — always one of the four, per UI-025.

## 6. Accessibility (UI-030)

- Full keyboard navigation: all actions reachable; visible focus rings; standard tab order; drawer/modal focus trapping with Escape to close.
- Accessible names on every control; icon-only buttons carry `aria-label`s.
- Color is never the sole carrier of meaning — status dots pair with text labels/icons (also supports the honest-state principle).
- Contrast targets: WCAG 2.1 AA (4.5:1 text, 3:1 UI components) in both light and dark themes.
- Screen-reader semantics: lists as lists, status changes announced via polite live regions; office view exposes a parallel accessible list ("People", "Tasks") so the 2D/3D canvas is never the only path (OFF-012).
- Reduced-motion preference honored — decorative animation suppressed (OFF-030).
- Minimum target sizes (44 px) for primary touch/pointer targets.

## 7. Visual & layout system

- **Spacing scale:** 4 px base; section paddings at 24–32 px; content max-width for readability; dense data tables are the exception (compact mode toggle), the norm is air (UX-2).
- **Typography:** one sans family, clear hierarchy (page title / section / body / caption); numerals tabular where alignment matters (usage, budgets).
- **Dark and light themes** of equal quality; low-saturation accent palette; status colors reserved for meaning only.
- **2D office rendering:** canvas/SVG, flat colors, readable labels; performance budget: smooth pan/zoom with 50 employees on the reference machine (PERF-005 gate before claiming).
- **3D rendering:** low-poly assets, capped draw distance, quality presets (low/medium/high), and automatic fallback to 2D when frame rate drops below a threshold (OFF-022).

## 8. Arabic / RTL support (Confirmed per OQ-03, ADR-010, 2026-12-18)

Arabic is the developer's primary interface language target alongside English; RTL is therefore a core layout constraint from day one, confirmed as the primary development language.

- **Direction:** full `dir="rtl"` mirroring — navigation, drawers (open from the left), breadcrumbs, tables, and the 2D office reading order all mirror; the 3D camera default azimuth mirrors too.
- **Bidirectional text:** mixed Arabic/English content (model names, code, log excerpts) handled with proper bidi isolation so LTR tokens stay readable inside RTL sentences; log lines remain LTR by default with a per-entry direction hint.
- **Typography:** an Arabic-capable font family with matching Latin glyphs; slightly increased line-height for Arabic legibility.
- **i18n infrastructure:** all strings externalized from Phase 0; no hardcoded English in components; date/number formatting locale-aware (Arabic-Indic digit display is a user preference).
- **Not machine-translated at runtime:** shipped UI translations are curated; agent-generated *content* (tasks, chat, memory) is displayed in whatever language it was produced in, with the interface chrome staying in the chosen language.
- **Layout robustness:** RTL treated as a supported configuration in CI/visual checks — any screen that breaks under RTL is a bug, not an edge case. UI-060 requires RTL testing as part of visual regression suite.

## 9. Requirement ID index

| ID | Summary | Section |
| --- | --- | --- |
| UI-010 | Clear navigation between companies; consistent views | §2 |
| UI-015 | Search/filtering for large lists | §2 |
| UI-020 | Useful empty states + setup guidance | §5 |
| UI-025 | Loading/error/offline/reconnect; four connection states | §5 |
| UI-030 | Accessibility, keyboard nav, responsive web | §6, §8 |
| UI-035 | Visible cost/usage controls | §3, §4 |
| UI-040 | Destructive-action confirmations | §4 |
| UI-045 | Plain-language logs with trace IDs | §4, §5 |
| UI-050 | No decorative-3D polish before core workflows | §1 (UX-5), §7 |
| UX-001..007 | Design principles (Confirmed) | §1 |
| UI-060 | **Confirmed** Arabic/RTL first-class support (ADR-010, OQ-03) | §8 |
| UI-061 | i18n string externalization from Phase 0 | §8 |
