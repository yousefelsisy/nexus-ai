# NEXUS AI — Design Research

> **Date:** 2026-12-22
> **Scope:** External design research only. No code was changed for this document.
> **Products studied:** Gather, WorkAdventure, CrewAI / AutoGen Studio and adjacent agent dashboards, Linear, Notion.
> **NEXUS AI baseline:** React/FastAPI virtual companies with AI employees, Arabic RTL first, 57 UI languages, departments/ranks, task/memory/HR/admin boards, permission escalation, 2D office (default) and opt-in 3D office. Baseline principles are taken from `docs/UI_UX_SPEC.md` and `docs/OFFICE_SYSTEM.md`: company—not chat—is the mental model; generous spacing; honest state; calm observability; 2D-first performance; bilingual/RTL by design.
> **Caveat on "gaps":** Gaps below are *relative opportunities to verify against live screenshots*, not claims that the current UI is broken. Where NEXUS already specifies the same idea (e.g. 4px spacing base, drawers, status dots), the gap is about making it more visible, consistent, or delightful — not inventing it from zero.
> **Caveat on sources:** Linear/Notion token values in secondary analyses are illustrative, not official design tokens. Copy the *principles* (restraint, hierarchy, hairline borders), never another product's brand assets, icons, or exact palette as identity.

---

## ملخص تنفيذي (Arabic-ready summary)

الخلاصة: NEXUS AI مش محتاج يبقى نسخة من Gather ولا Linear. قوته إنه شركة افتراضية بموظفين AI حقيقيين وحالة صادقة (idle / working / waiting approval / blocked). اللي يتعلمه من بره:

1. **من Gather وWorkAdventure:** الإحساس بالحضور — مناطق واضحة (قسم/اجتماع/هدوء)، حالة توافر باينة من أول نظرة، تفاعل خفيف (wave / knock / emote) من غير ما يتحول لشات، وأثاث/ديكور يخلي المكتب "مكان" مش رسم. بس من غير كذب بصري: أي حركة لازم تعكس حالة backend حقيقية.
2. **من CrewAI/AutoGen:** رؤية تدفق الشغل — مين بيكلم مين، المهمة وصلت لفين خطوة بخطوة، وإمكانية إيقاف/توجيه أثناء التنفيذ. دي أهم فجوة محتملة: الـtrace موجود، بس تحويله لخريطة تدفق حية (flow) هيفرق.
3. **من Linear:** الانضباط — مسافات 4/8/16/24/32، حدود رفيعة بدل ظلال تقيلة، لون accent واحد، تسلسل طباعي هادي، وسرعة إحساس (keyboard-first).
4. **من Notion:** الهدوء والقراءة — hierachy بالطباعة والمسافة مش بالزخرفة، كروت نظيفة، وbreadcrumbs توضح مكانك في الشركة/القسم/المهمة.

أول 5 تحسينات مقترحة بالترتيب: (1) شريط حضور حي في المكتب 2D/3D، (2) خريطة تدفق مهام حية، (3) توحيد tokens المسافات/الحدود/الطباعة وفحصها في RTL و57 لغة، (4) مناطق مكتب مسماة بألوان أقسام + تفاعلات خفيفة صادقة، (5) polish للـ3D: إضاءة/ظلال ناعمة، nameplates مقروءة، وكاميرا موجهة للقسم.

---

## 1. Comparison table

| Product | What it is | Strengths worth learning | NEXUS gap / opportunity (verify visually) |
|---|---|---|---|
| **Gather** | Browser virtual office; 2D avatar moves on a persistent customizable map; proximity opens spatial audio/video | Always-on presence (free / focused / in meeting at a glance); walk-up interaction instead of scheduled links; persistent place with desks, meeting rooms, quiet zones, 400+ objects; wave/emotes/confetti for lightweight social signal; Simplified View + Mini Mode (presence without the full map); office-design best practices: make walkable/interactable/private areas obvious, design for the ~5-tile connection radius | Presence is status-dot based; opportunity: an ambient **presence strip / roster** (who is working, waiting on you, blocked) visible from every screen, plus **named zones** and lightweight honest emotes. No "simplified/mini" presence mode outside the office page |
| **WorkAdventure** | Open-source (AGPL+Commons Clause) 16-bit RPG-style virtual office; Tiled maps, proximity bubbles, embedded apps | Playful pixel identity lowers psychological barrier; fully customizable maps with zones that embed real tools (Jitsi, Excalidraw, web pages); bubble mode — voices fade with distance, creating loud/quiet zones; scriptable rooms/permissions; self-hostable, GDPR-friendly | Zones in NEXUS are departments, but may not yet feel like *places with tools*: opportunity — **zone-embedded panels** (click a meeting room → its board; click HR zone → HR board) and distance/zone-based emphasis in 2D/3D. Map editing exists; a template gallery / starter layouts would lower first-run effort |
| **AutoGen Studio** | Microsoft visual team composer (maintenance mode since Oct 2025 per secondary source) | Best-in-class drag-and-drop canvas: agents/tools/models/termination on a visual graph, inline config, raw-JSON toggle; Playground streams actions, shows **message flow between agents**, pause/redirect mid-execution; multiple orchestration patterns (round-robin, selector, graph flow) | NEXUS configures employees via forms/drawers; opportunity: a **read-first flow view** of a running task (who → whom → tool → result) and, later, an optional visual composer for departments/teams. Pause/redirect exists via approvals; make it visible *inside* the flow |
| **CrewAI (+ Studio v2, dashboards)** | Role-based multi-agent framework; Studio adds visual editor + AI copilot; community dashboards show agent cards/logs | Role/goal/backstory as first-class identity; agent cards with avatar + status dot + current task + success rate; live state streaming to React (AG-UI): checklist fills in step-by-step as the agent works; event-driven Flows with routing/parallel branches | NEXUS employees already have role/rank/skills; opportunity: **streamed step checklist** on task/employee cards (not only in trace drawer) and per-employee success/throughput micro-metrics on People cards — calm, not gamified |
| **Mission-Control-style agent dashboards** (adjacent) | Self-hosted fleet dashboard: 32 panels, Kanban, memory graph, cost tracking, heartbeats | One pane for many agents: heartbeat/liveness, token/cost per model, memory knowledge graph, 6-column task board with inline sub-agent spawning | NEXUS has admin/audit/usage; opportunity: consolidate into a **company pulse** with heartbeat freshness ("last active 12s ago"), cost trend sparkline, and memory graph entry point — without 32-panel clutter |
| **Linear** | Issue/project tracker; dark-first, precision-engineered UI | Disciplined spacing (4/8/12/16/24/32); restrained neutrals + single accent; hairline semi-transparent borders instead of heavy shadows; 3-tier type weights (reading / emphasis / strong), tight headings, small metadata; compact sidebar, keyboard-first, fast interactions; surface ladder (canvas → panel → elevated) carries hierarchy | NEXUS spec already says 4px base + generous spacing; opportunity: audit for **token drift** across 18+ pages (radii, border opacity, heading sizes), one-accent discipline (status colors reserved for meaning), and Cmd-K / keyboard shortcuts parity in RTL |
| **Notion** | Docs/workspace; warm neutrals, blank-canvas calm | Hierarchy from typography + spacing + whisper borders, not depth effects; 4/8px spacing scale, section spacing ≥32px; card-based organization, clean tables, breadcrumb hierarchy; single saturated accent; generous line-height (1.5–1.6 body) for reading | NEXUS is denser (ops tool) than Notion; opportunity: **breadcrumbs** Company → Department → Employee/Task everywhere, calmer empty states with one clear next action, and reading surfaces (memory, reports) set at Notion-like line-height — especially Arabic, which needs more line-height than Latin |

---

## 2. What each product teaches NEXUS (detail)

### 2.1 Gather — presence is the product
- The office persists between sessions; people develop a sense of where colleagues sit. For NEXUS, desks/departments already persist — strengthen *place identity*: department-colored rugs/floor zones, nameplates, a lobby/entry point, meeting room, quiet/focus zone.
- Availability is legible without pinging: free / focused / in meeting. NEXUS equivalent states are richer (idle, working, waiting_approval, waiting_input, blocked) — they deserve a legend + consistent icon+label (never color alone, per UI_UX_SPEC §6) in both 2D and 3D.
- Interaction is spatial and low-ceremony: walk up, wave, overhear, join. NEXUS translation (honest version): click employee → drawer (exists); add *wave/knock* = "nudge / request status" that creates a real backend event; proximity highlight = when two employees collaborate on a task, draw a subtle link/arc between desks.
- Simplified View / Mini Mode: presence without rendering the map. NEXUS translation: a collapsible presence rail / mini roster usable while on Tasks/Admin pages; also the low-end-hardware path (PERF-001).
- Office-design rules: overemphasize affordances — obvious walkable vs blocked, interactable vs decorative, private vs public. In NEXUS: hover states on desks/rooms, cursor change, zone labels always readable at default zoom.

### 2.2 WorkAdventure — maps as tools, playfulness with purpose
- Zones embed real applications (whiteboard, docs, meeting). NEXUS translation: rooms are shortcuts to real boards (meeting room → task board filtered to that department; HR office → HR board; admin office → admin board). The office becomes navigation, not decoration — matches "nothing decorative that does not actually work."
- Bubble/distance falloff creates loud/quiet zones. NEXUS translation: focus zone dims ambient activity; meeting zone groups collaborators visually during a multi-agent task.
- Tiled-editor customization + starter-kit templates. NEXUS translation: 3–4 starter office templates (small startup, departments floor, open plan) so first-run is one click, editing later.
- Pixel/RPG identity is memorable but wrong for NEXUS's "night office" professional identity — borrow the *warmth* (plants, lamps, rugs, personal desk objects per employee) without retro sprites.

### 2.3 CrewAI / AutoGen — make orchestration visible
- AutoGen Studio's canvas + Playground: composition and execution are both visual; message flow between agents is shown live; you can pause and redirect mid-run. This is the single biggest design lesson for NEXUS: **the trace should be a flow, not only a log.**
  - Nodes: employee, tool, approval gate, result. Edges: delegation/message. Live edge animation only while a real call is in flight (honest representation, OFF-004).
  - Approval nodes render in the flow with approve/reject inline — the escalation chain manager → CEO → Yousef becomes visible as a path.
- CrewAI live-state pattern (AG-UI): agent writes progress into state; React re-renders a checklist as steps complete. NEXUS translation: task card shows streamed sub-steps checklist + current step; employee card shows current task + step, updating via existing WebSocket.
- Agent-card pattern from community dashboards: avatar, status dot, current task, success rate, crew/department grouping, start/stop/configure menu. NEXUS People cards can adopt the layout discipline while keeping rank/department/skills.
- Role identity (CrewAI role/goal/backstory) ≈ NEXUS title/rank/skills — surface a one-line "mission" on the employee card/drawer header for instant comprehension.

### 2.4 Linear — discipline and speed
- Spacing scale 4/8/12/16/24/32; compact-but-readable density; headings don't dominate. NEXUS wants *generous* spacing (UX-2) — reconcile: generous between groups (24/32), compact inside components (8/12). Density toggle for tables already specified; extend to People/Tasks lists.
- Hairline borders + surface ladder instead of shadows: canvas / panel / elevated differ by one luminance step. Audit NEXUS "night office" surfaces for a strict 3–4 step ladder; reserve shadow for drawers/modals/popovers only.
- Single accent; neutrals do the work. Status colors (working/waiting/blocked) are semantic, not decoration — keep them out of headers/buttons.
- Typography: three weights, tight display tracking (Latin), small metadata. **RTL caution:** negative letter-spacing must never apply to Arabic (it breaks letter joining) — scope tracking to Latin display text only; Arabic headings rely on weight/size.
- Keyboard-first: Cmd-K palette (already specified UI-015), shortcuts for approvals (A/R), navigation (g then key). Show shortcut hints in tooltips; ensure they work with Arabic keyboard layout (use `event.code`, not `event.key`, for letter shortcuts).

### 2.5 Notion — calm hierarchy and reading
- Hierarchy from type + space + whisper borders; elevation is minimal. Applies to NEXUS reading surfaces: memory, reports, audit feed, employee profile.
- Breadcrumbs make hierarchy explicit. NEXUS: Company / Department / Employee and Project / Task breadcrumbs in drawer headers and page titles — mirrored correctly in RTL (chevron flips).
- Warm neutrals vs cold grays: NEXUS night-office can keep its identity while warming secondary text slightly for long sessions; verify AA contrast in both themes.
- Empty states as guidance: one sentence + one action. Audit all boards (task/memory/HR/admin) for bare-table empties (UI-020 already requires this — verify, don't assume).

---

## 3. Prioritized implementable improvements

Effort: S = hours, M = 1–3 days, L = week+. Impact assumes current baseline above; re-rank after screenshot review.

### P0 — do first (presence + flow + consistency)

| # | Improvement | Inspired by | Effort | Acceptance check |
|---|---|---|---|---|
| 1 | **Presence strip / mini roster** on every page (collapsible): avatar, name, state icon+label, current task, "waiting on you" pinned first; click → employee drawer. This is Gather's always-on presence + Mini Mode, adapted to honest AI states | Gather | M | Visible from Tasks/Admin; updates via WS without refresh; RTL mirrors; keyboard reachable |
| 2 | **Live task flow view** in task drawer: nodes (employee/tool/approval/result), delegation edges, streamed step checklist, inline approve/reject on approval nodes; animation only during real calls | AutoGen Studio, CrewAI AG-UI | L | A delegated task shows manager→employee edge; approval pauses flow visibly; reduced-motion disables edge animation |
| 3 | **Design-token audit & lock**: one spacing scale (4/8/12/16/24/32/48), radii set, border opacity, surface ladder, type scale (title 20/600, section 15/600, body 14, meta 12 — Latin; Arabic +1px, line-height ≥1.7 body); fix drift page by page | Linear, Notion | M | Screenshot all pages before/after; no page-specific magic numbers; Arabic headings have zero letter-spacing |
| 4 | **Named, color-coded office zones** (departments, meeting, focus/quiet, lobby) with always-readable labels, department floor tint/rug, hover affordance on desks/rooms, legend for states | Gather, WorkAdventure | M | New user can name each zone and each state without opening help; labels readable at default zoom in 2D and 3D |
| 5 | **Zone-as-navigation**: clicking meeting/HR/admin zones opens the real board (filtered); desk click opens employee drawer (exists) with mission line + current step | WorkAdventure | S–M | Every clickable office object does something real; decorative objects are visibly non-interactive |

### P1 — polish and hierarchy

| # | Improvement | Inspired by | Effort | Acceptance check |
|---|---|---|---|---|
| 6 | Breadcrumbs Company→Department→Employee, Project→Task in headers/drawers; chevron mirrors in RTL | Notion | S | Present on all detail surfaces; correct in ar/en + one LTR long-word language (e.g. German) |
| 7 | People cards v2: avatar+status, mission one-liner, current task/step, success rate + tasks done (tabular numerals), heartbeat "last active", overflow menu (pause/configure) | CrewAI dashboards, Mission-Control | M | Card scannable in 3s; metrics labeled with provenance (unknown ≠ 0) |
| 8 | Collaboration arcs in 2D office between employees on the same task; meeting-zone grouping during multi-agent runs; focus zone dims ambient motion | Gather proximity, WorkAdventure bubbles | M | Arc appears only while collaboration is real; disappears on completion; no faux activity |
| 9 | Honest micro-interactions: wave/knock = real "request status/nudge" event; emote only as employee-generated status reaction tied to task events (completed/blocked) | Gather | S | Every emote maps to a backend event in audit log |
| 10 | Keyboard layer: Cmd-K everywhere, approval shortcuts, `?` shortcut sheet; `event.code` based so Arabic layout works | Linear | M | Full approval flow possible keyboard-only in ar and en |
| 11 | Empty/loading/error state sweep: skeleton matching layout, empty = why + next action, error = plain language + trace ID + retry (UI_UX_SPEC §5) | Notion, Linear | M | Checklist per board signed off with screenshots |
| 12 | Starter office templates (3–4) + one-click apply, keeping existing layout export/import | WorkAdventure, Gather Studio | M | First-run company gets a furnished office in ≤2 clicks |

### P2 — 3D office presence and delight

| # | Improvement | Inspired by | Effort | Acceptance check |
|---|---|---|---|---|
| 13 | **3D lighting polish**: warm key light + cool fill ("night office"), soft shadows only under desks/avatars, contact-shadow discs, subtle fog/vignette; quality presets already specified — verify low preset still looks intentional | Gather warmth, Linear restraint | M | Side-by-side screenshots low/medium/high; FPS note on reference hardware; instant back-to-2D |
| 14 | **Readable 3D nameplates**: billboarded name + state icon, scale-clamped, department color chip; Arabic names render correctly (shaping in canvas texture), no letter-spacing | Gather | M | Arabic + long Latin names legible at default camera; no overlap at 20 employees (declutter by distance) |
| 15 | **Camera direction**: "go to department" presets, follow-employee toggle, double-click desk to focus; default azimuth mirrors in RTL (already specified — verify) | Gather/WorkAdventure navigation | M | Reach any department in one click; follow releases on manual pan |
| 16 | **Personal desk objects** per employee (plant/lamp/monitor color by department or rank) — identity without faux work; seated/working pose only during real execution (OFF-050) | Gather desk customization | M | Objects persist per employee; pose honesty verified against backend state |
| 17 | Ambient day/night tied to local time (optional, off by default) + reduced-motion respect | Gather seasonal decor | S | Toggle in appearance; never affects state legibility |
| 18 | Company pulse header: active tasks, waiting-on-you count, budget burn sparkline, provider health — one calm strip, not 32 panels | Mission-Control, Linear | M | Answers "does anything need me?" in one glance; numbers dated/provenanced |

### Explicitly do NOT copy
- Pixel/RPG sprites or Gather's playful branding — conflicts with NEXUS night-office identity.
- Proximity voice/video — NEXUS employees are AI; presence must reflect execution state, not simulate a call.
- Decorative typing/walking loops that imply work not happening (violates OFF-004/OFF-050).
- Notion's marketing-scale type (40–64px) inside the app; Linear's negative tracking on Arabic text.
- Dense 32-panel dashboards; calm observability (UX-4) wins.

---

## 4. RTL / 57-language design checks (apply to every improvement above)

1. Logical CSS properties only (`margin-inline-start`, `inset-inline-end`); drawers, presence strip, breadcrumbs, flow direction mirror in RTL — task flow reads right-to-left in Arabic.
2. No letter-spacing / text-transform on Arabic; line-height ≥1.7 for Arabic body; IBM Plex Sans Arabic already embedded offline — keep fallback stack metric-compatible to avoid layout shift.
3. Bidi isolation (`<bdi>`, `unicode-bidi: isolate`) for model names, IDs, file paths inside Arabic sentences; log/trace lines stay LTR with per-entry hint.
4. Expansion budget: German/Finnish strings +30–40% — buttons/cards must wrap or truncate with tooltip, never overlap (the exact failure mode Yousef flagged in other projects).
5. Numerals: tabular for metrics; Arabic-Indic digits remain a user preference; dates locale-aware.
6. Screenshot matrix per release: ar-RTL, en-LTR, one long-word LTR language, dark+light, 2D+3D — before claiming visual verification.

---

## 5. Suggested sequence

1. **Week 1:** Token audit (#3) + breadcrumbs (#6) + state legend/zone labels (#4). Screenshot before/after.
2. **Week 2:** Presence strip (#1) + zone-as-navigation (#5) + People cards v2 (#7).
3. **Week 3:** Live task flow (#2) — the flagship; ship read-only flow first, inline approvals second.
4. **Week 4:** 3D polish bundle (#13–#16) + templates (#12) + keyboard layer (#10).
5. Each step: screenshot review in ar/en, honest-state check, then report. No step starts without Yousef's go-ahead (standing NEXUS rule).

---

## 6. Sources

Gather
- https://www.gather.town/blog/roam-alternative
- https://support.gather.town/articles/3513901174-best-practices-in-office-design
- https://companyview.io/software/gather

WorkAdventure
- https://www.blog.brightcoding.dev/2025/08/02/virtual-office-spaces-with-avatars-and-real-time-chat-a-deep-dive-into-workadventure
- https://www.exploreai.directory/open-source-alternatives/workadventure
- https://selfhost.directory/project/workadventure?utm_source=rss&utm_medium=feed

CrewAI / AutoGen / agent dashboards
- https://madappgang.com/blog/ai-agent-framework-decision-guide-2026/
- https://docs.crewai.com/v1.15.48/en/guides/frontend/agentic-generative-ui
- https://deepwiki.com/maxoliverbr/crewai-dashboard/3-core-features-and-pages
- https://www.x-cmd.com/install/mission-control/

Linear (secondary design analyses; values illustrative)
- https://medium.com/@iosapps/how-to-design-a-web-app-that-looks-like-linear-step-by-step-guide-practical-examples-e79ec34b559b
- https://design-analyser.blueprintlab.io/docs/linear
- https://uidesignmd.com/design-md/linear.app

Notion (secondary design analyses; values illustrative)
- https://www.designmd.cc/benchmarks/notion
- https://lobehub.com/skills/galyarderlabs-galyarder-framework-design-md-notion
- https://github.com/leochens/museui/blob/HEAD/src/skills/styles/notion.md

NEXUS AI baseline (local)
- `docs/UI_UX_SPEC.md`, `docs/OFFICE_SYSTEM.md` in this repository.

## Round 2026-12-22 (office polish) — pattern → implemented change

| Source pattern | What they do | Implemented in NEXUS this round |
|---|---|---|
| Gather: decorated personal desks, rugs/plants define teams, obvious walkable/private areas | Decor objects + colored rugs + plants; private areas readable at a glance | Night windows, posters, plants, floor lamp, rug, mug/notebook per desk; detected-room highlight while building |
| Gather: wave to get attention, always-on presence + status | Avatar wave + status shows who is focused/available | Wave clip when waiting approval (kept), smaller nameplates, presence ring toned down, presence strip counts unified |
| WorkAdventure: inline map editor, entity/area editors, tile grid | Place furniture/areas in-browser on a grid, several editors | Build palette with active tool + hint, ghost preview following cursor, grid snap, drag walls/doors/desks, room preview while building |
| WorkAdventure/Tiled: layers floor < people < tall objects | Depth ordering keeps people readable | Labels depth-tested smaller, chair/desk layering, camera lower/closer so people read first |
| Linear: keyboard-first, undo, optimistic instant feedback | Ctrl+Z, single-key actions, toasts, speed as design | Ctrl+Z undo + R rotate + Delete, Esc cancels tool, save feedback, perf pass (pause hidden render, FPS cap, shared geometry) |
| Linear/Notion: muted palette, spacing grid, subtle depth | Grey-heavy UI, accent pops only for state | Night-office palette: dark backdrop, warm key light, cyan fill, accent only on presence/status |
| Slack Huddles / Teamflow / Spatial: presence at a glance, framed avatars | See who is around without pinging; camera frames people | Presence strip (earlier) + closer default camera/FOV framing desks+people, screen content shows working state |
| Spatial: lifelike 3D avatars in a real-feeling room | Smooth characters, lighting/shadows sell realism | Improved Blender character (proportions/face/hair/clothes), ACES tone mapping, hemisphere+warm directional shadows, wood-plank floor texture |

Sources: Gather office-design best practices (support.gather.town), WorkAdventure inline editor docs, Linear design breakdowns. Patterns were re-implemented originally; no assets copied.
