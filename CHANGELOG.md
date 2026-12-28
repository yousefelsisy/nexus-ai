# Changelog

All notable changes to NEXUS AI. Versions follow Semantic Versioning;
desktop/backend/frontend versions are kept in lockstep.

## [0.11.2] - 2026-12-28

Hourly sweep fix: the instance (global) admin can no longer be
locked out of any company. README screenshots refreshed with clean
English-default captures.

### Fixed
- The instance (global) admin — the first account — now has full
  OWNER-level permission in every company, including companies
  created by other accounts: they are listed on login, and can be
  opened, edited, managed (members, employees, tasks, office,
  budgets, tools) and permanently deleted. Ordinary non-members
  still get the IDOR-safe 404 and company roles still grant
  nothing in other companies.
- Export contract pinned by test: an export keeps bcrypt password
  hashes in the database snapshot so you can log in after importing
  on a new device, and never contains API keys or the secret store.

## [0.11.1] - 2026-12-28

Desktop and tablet fix round from a page-by-page audit: owner
permissions, truthful Local Network state, language-menu placement,
device-aware layouts, and one shared office state for 2D and 3D.
README screenshots refreshed with clean English-default captures.

### Fixed
- Sidebar: the "virtual companies" tagline is gone, the logo and
  project name are exactly centered, the logout icon is centered in
  its button, and the sidebar bottom aligns in both LTR and RTL.
- An existing company opens straight after login on any device;
  company pages no longer stay locked until a new company is made.
- Local Network stopping is fast and truthful: after stopping and
  refreshing, the page correctly reports the server as stopped.
- The language menu opens directly under its button everywhere,
  including tablet; login language/theme buttons sit in the empty
  space opposite the form instead of sticking to it.
- The app detects device dimensions and orientation and adapts;
  on tablet portrait the sidebar shows names as well as icons.
- Onboarding runs once per account: later accounts are not treated
  as first-time users or assumed to want a backup restore.
- Office edits are one shared state: decor, desks, positions and
  room size changed in 2D appear in 3D and vice versa.
- Page-by-page audit fixes for dead buttons, cramped text and older
  UI errors across desktop, tablet and phone.

### Changed
- Companies can be permanently deleted (with confirmation) as well
  as archived/restored; owners have full control of their company
  and admins can manage and delete.
- Admin page uses its space with wide cards and generous spacing.
- UI strings grew to 1,187 across 57 languages.

## [0.11.0] - 2026-12-27

Fix round from a full page-by-page review on desktop, tablet and
phone: data that vanished after page load, registration that froze
the server, unlimited accounts, HTTPS for the local network, a
full-page Getting Started, an office build palette with chairs,
and UI polish everywhere. README screenshots refreshed with clean
English-default captures.

### Fixed
- Companies/employees/tasks cards no longer turn transparent after
  the entrance animation (the "empty page" bug); data stays visible.
- Password hashing moved off the server event loop, so registering
  on a tablet no longer freezes every request on every device.
- Language settings page position in Arabic/RTL and English;
  create-employee/department now open a proper centered dialog
  instead of a tiny strip at the top (same pattern everywhere).
- Local Network device list: disconnected devices are removed, the
  host computer is not listed, and devices show their name or
  OS/browser.

### Added
- Unlimited accounts: registration stays open on desktop, tablet
  and phone; each device can use its own account.
- `data/nexus-data.json` project data file (no secrets) alongside
  the database.
- HTTPS with a self-signed certificate and a fingerprint to verify,
  so local-network traffic is encrypted.
- Office build palette: a Build button under the 2D/3D office opens
  a tray of 14 items with 3D previews and names, placeable anywhere;
  desks restyled with a chair at every desk.
- Notifications open/close with animation and can be deleted one by
  one or all at once.

### Changed
- Getting Started is a full page whose first question is whether
  you have used the app before: restore a backup or start fresh,
  then guided steps; the duplicated export/backup choice is gone.
- Sidebar collapse arrow lives inside the sidebar (pointing in/out),
  category headers get a normal-sized hover area, the useless
  company-card chevron and Live button are removed, and the logout
  icon is centered.
- The app bar slides away on scroll down and back on scroll up;
  title bar and every scrollbar follow the theme.
- Hover-pop and click-pop animation on buttons, fields and cards
  instead of a thin white outline; wider spacing in task creation,
  Skills and Tools; rounded Projects search; Settings uses its
  empty space; login language/theme buttons sit neatly top-right.
- Local Network button is now simply "Create QR code".
- Tablet landscape and portrait layouts are fully responsive; the
  same fixes apply on phone, tablet and desktop.
- UI strings grew to 1,183 across 57 languages.

## [0.10.0] - 2026-12-27

Redesign release: warm clean design language across the whole app,
Elastic Rise page transitions, password visibility toggles, and a
full UI/backend sweep. README screenshots refreshed with clean
English-default captures of the new design.

### Changed
- New warm light design (white cards, amber accent, generous
  spacing, soft borders) with a grouped sidebar (WORK / TEAM /
  OFFICE / SYSTEM) carrying real counts, a top presence/search bar,
  and a matching warm dark mode; responsive on phone, tablet and
  desktop with natural whole-page scrolling.
- Office 2D is now isometric in the same visual language as the 3D
  office (diamond floor, walls, modelled desks, name labels) while
  keeping drag editing and user-placed decor; Office 3D gained
  Camera and "In the room" panels in the same style.
- Page transitions now use Elastic Rise: content-only spring overshoot
  with a subtle squash (340ms, staggered cards), sidebar/topbar stay
  still, and reduced-motion disables it.

### Added
- Show/hide password eye toggle on login, registration, provider-key
  and MCP secret fields; stored secrets are never returned by the
  server to reveal.

### Fixed
- Full sweep fixes across backup/secrets handling, task
  delete/edit and running-task guards, cross-company approvals and
  permissions, field clearing, org chart, LAN and cron paths.

## [0.9.2] - 2026-12-27

### Changed
- The whole sidebar now scrolls as one piece on desktop/tablet; the
  fixed brand/tools chunk with a tiny inner nav scroller is gone.
- The language selector moved from the sidebar into a new Settings
  page (with theme and interface tools).
- On phones the whole page scrolls naturally: the header is part of
  the document flow instead of a sticky full-height block, and
  content sections no longer trap scrolling in inner containers.
- Sidebar tools that now live in Settings (theme, Getting Started,
  guided tour, customize, shortcuts) no longer duplicate in the
  sidebar, keeping it shorter on desktop and phones.

## [0.9.1] - 2026-12-27

### Removed
- The desktop app's default File/Edit/View menu bar: the application
  menu is now removed entirely (`Menu.setApplicationMenu(null)` plus
  `autoHideMenuBar`), since the app UI carries every action. The tray
  context menu and renderer keyboard shortcuts keep working.

## [0.9.0] - 2026-12-26

User-experience bundle: actionable notifications, live work status,
undo, autosave drafts, an interactive tour, keyboard shortcuts,
simple/advanced modes, a daily report prompt on open, plan preview
with token accounting, device sync, and UI customization. README
screenshots refreshed with clean English-default captures.

### Added
- Actionable notifications: what happened, what is needed, and a
  direct action button opening the relevant screen highlighted.
- Live work-status strip: waiting-on-you first, working employees,
  active tasks, unread notifications, Live/Periodic/Offline state.
- Undo for board cards, memory, projects, budget and project-status
  edits where a safe restore path exists.
- Autosave drafts for task creation, chat composer and company
  creation, restored after reopening.
- Six-step interactive tour through the real app, reopenable from
  the sidebar; keyboard shortcuts with a `?` help overlay.
- Simple/advanced modes; simple hides advanced navigation while
  pages stay reachable through search and shortcuts.
- Daily report on open: once per local day the app asks whether to
  view last day's report, with completed/failed/pending counts.
- Plan preview before creating/running tasks: steps, estimated
  input/output/total tokens, estimated cost when pricing is known,
  blockers and approval reasons. Usage panel totals by AI model and
  employee; provider remaining quota shows Unknown where the
  provider does not expose it — no figures are invented.
- Device sync over SSE with polling fallback for work status,
  notifications and approvals across LAN devices.
- UI customization: sidebar and dashboard-card order/visibility,
  accent color, font size and mode, persisted per user on device.

### Fixed
- Pre-release sweep of the new UX features and backend: draft
  leakage/loss across users, companies and threads; undo no longer
  clobbers newer work; shortcuts guarded while typing or behind
  modals; stale company data cleared on switch; notifications
  localized and task failures now notify; sync delivers deletions
  (tombstones) and SSE revalidates its token; usage/token math
  hardened against stale, negative or absurd values; membership
  checked before validation so non-members always get 404.

## [0.8.0] - 2026-12-26

In-app LAN server so any device on the local network can open and
control NEXUS AI at `http://PC_IP:PORT`, with responsive layouts per
device. README screenshots refreshed with clean English-default
captures, including the new Local Network page. Also a first-open
Getting Started wizard and a Remember me login choice.

### Added
- Getting Started wizard on first open: language, theme, company,
  optional AI provider, CEO, LAN on/off + port, and backup reminder.
  Every step is skippable, progress resumes where you left it, and it
  can be reopened from the sidebar.
- Remember me on login/register: checked keeps a 30-day session,
  unchecked is a 12-hour session-only login that ends when the browser
  closes; durations are enforced by the server as an absolute cap.
- In-app LAN server (Local Network page): an instance admin can start
  local-network access on a chosen port (1024-65535, default 8000,
  persisted and resumed on restart) without environment variables or
  a restart of the main app. The page shows the LAN address and a
  phone pairing QR for that port, plain-HTTP and same-network
  warnings, firewall guidance (private networks only; the app never
  changes firewall rules, port forwarding or UPnP), and the signed-in
  devices with address, connected-since and last-seen. Disconnecting
  a device revokes its refresh token and kills its access token
  immediately; a disconnected device's next refresh no longer
  triggers the token-theft response against the owner's other
  devices. Login is still required for all data on the LAN listener,
  and starting on a busy port reports a suggested free port.

## [0.7.3] - 2026-12-26

UI fixes reported from the installed app, a verified
backup → fresh install → import round trip, and a full backend
endpoint sweep. README screenshots refreshed with clean
English-default captures.

### Fixed
- Backend endpoint sweep: deleting referenced providers/departments/
  tasks no longer 500s on foreign keys (employee with history gets a
  clean 409); NaN/Infinity money values are rejected; validation
  errors use one envelope and never echo the submitted password;
  unknown routes return the same error shape; non-members cannot
  probe company ownership through member endpoints; memory links are
  normalized to their scope; over-long company names are rejected.
- Registration/login no longer lock out a fresh install with "too many
  attempts": only failed attempts count (a successful registration and
  validation errors never did deserve to), a successful login clears
  earlier failures, register failures have their own generous cap, and
  the lockout message says how many minutes to wait (with
  `Retry-After`). Login/register errors from the server are now shown
  instead of a generic "failed".
- Backup restore actually restores everything: local backups (with the
  encrypted secret store) can be restored from the local backups list
  in Updates & Backup — upload Import still refuses secret-carrying
  files; secrets are stored canonically under `secrets/` (desktop
  layout previously lost them on restore); visual memories in the
  legacy dev location are included; restore replaces stale data/project
  files instead of merging; managed project paths are rewritten to the
  new install's root; external user project folders are listed in the
  manifest instead of silently skipped; sessions are cleared on
  restore; partial backups without a database are refused.
- Login/register pages follow the theme across the whole page (not
  just the small card); the create-account / sign-in switch links no
  longer sit in a fixed grey box.
- Language menu opens anchored to its button (flipping up when there
  is no room below), its close X is centered and works, and opening /
  closing is animated (respecting reduced-motion).

## [0.7.2] - 2026-12-25

Second full-program sweep (security, bugs, UI, user journey, internet
features, CI, docs), verified with 80 screenshots across light/dark,
mobile and collapsed sidebar. README screenshots refreshed again with
clean English-default captures.

### Security
- Installed-app secrets can no longer be read through filesystem tool
  grants: `jwt.secret`, `secrets.json` and the database in the desktop
  data directory are blocked (a company admin could previously forge
  primary-admin access), and grants on a drive root are refused.
- HTTP MCP SSRF closed: local/private MCP endpoints are primary-admin
  only, public endpoints must be HTTPS, and targets are re-checked at
  execution time.
- Electron navigation bypass with a local-looking external link closed.
- `.env.example` is safe by default (no open registration, no known
  placeholder secret).

### Fixed
- Backup no longer drops the database when its path contains a space
  (e.g. Windows user folders).
- Release workflow secret-file scan narrowed and tested so it cannot
  match legitimate source files and block every release.
- All modals were trapped/clipped — the create-employee form lost its
  top and bottom; modals now fit the viewport with internal scrolling.
- Mobile: members table, badge, presence chips and sign-out fixed;
  the Updates page no longer shows a red error to non-admins.

## [0.7.1] - 2026-12-25

Full-program sweep fixes (security, bugs, UI, user journey, internet
features), verified with 99 screenshots and a fresh-user journey.

### Security
- Company admins can no longer grant themselves MCP / `code.execute`
  tools; device-level tools are primary-admin only.
- Backup export no longer follows symlinks inside projects (could leak
  files from outside the data dir); import rejects secret files.
- Task approval gate can no longer be bypassed by changing task status.
- Registration race that could create two admins is closed.
- Skill vetting covers description edits; expired memories no longer
  surface; model pricing errors (up to 200x) fixed.
- Update check works on proxied networks; MCP stdio initialization
  completed; alternate IP forms no longer pass as public addresses.

### Fixed
- Mobile navigation clipping, black text on dark surfaces, blank page
  from shortcuts, ignored deep links, stale errors not clearing,
  silent forms, and misleading English translations.
- Desktop tests now run in CI; the frontend build artifact path and the
  release workflow's secret-file scan were fixed (the scan's broad
  `*secret*` pattern matched `backend/app/secret_store.py` and would
  have blocked every release), and `.env.example` no longer ships an
  open-registration flag or a known placeholder secret key.
- Every release now attaches a visible `nexus-ai-vX.Y.Z-source.zip`
  (tracked files only) next to the installers and SHA256SUMS.
- README screenshots replaced with fresh clean English-default captures
  (overview, 2D/3D office, projects, skills store, updates & backup).

## [0.7.0] - 2026-12-25

### Added
- Update system: the app checks GitHub releases once on open and stays
  silent when up to date or offline; a newer release shows a notification
  with guided steps. Download buttons stay locked until an automatic
  local backup (database, projects, files, settings) succeeds, for both
  Windows and Linux installers. New **Updates & Backup** page with
  Export/Import buttons: exported backups never contain API keys or
  passwords; import validates the file, snapshots current data first and
  applies on restart. See `docs/UPDATES.md`.
- GitHub Skills Store inside the Marketplace: scans public GitHub
  repositories tagged as Agent/Claude skills for `SKILL.md` files, with
  search and ranking by stars (or recently updated / forks), showing
  stars, repository, license, description and a security-scan preview.
  No GitHub token is needed; results are cached (stale copy served on
  GitHub rate limits), and nothing installs until an admin explicitly
  clicks install, which re-fetches and re-vets the skill.

### Fixed
- Proxied networks: every outbound client (update check, GitHub Skills
  Store/import, providers, MCP HTTP, `web.search`/`web.fetch`) now honours
  an operator-configured `https_proxy`/`http_proxy` + CA bundle explicitly
  (`backend/app/netenv.py`), while local gateways (Ollama/FreeLLMAPI/LAN)
  always connect directly. Previously the update check used httpx
  `trust_env`, which dies on some `NO_PROXY` values and silently never
  checked, and the other clients ignored proxies entirely.
- MCP stdio: the client now sends `notifications/initialized` after the
  handshake (strict servers rejected `tools/list` without it) and skips
  interleaved server notifications when matching responses.
- Provider URLs: literal IPs in resolver forms (`2130706433`,
  `0x7f000001`, `0177.0.0.1`, `127.1`) count as private targets, so
  non-admins cannot point a provider at loopback through them; malformed
  provider payloads and HTTP errors now surface as clean provider errors
  with the status code instead of raw exceptions.
- Desktop/LAN: backend port is pinned to `NEXUS_PORT` (default 8000),
  falling back to a free port only when taken, so a phone on the same
  Wi-Fi can save `http://PC_IP:8000/`. Invalid port values fall back to
  8000 instead of breaking startup, and the desktop shell follows the
  backend's actual port if it had to fall back. See `docs/DESKTOP.md`
  and `docs/MOBILE_PAIRING.md`.

## [0.6.0] - 2026-12-25 (bundles 0.5.2)

### Added
- Projects page: your past and current projects in one place — in
  progress / unfinished / completed / archived, each project with its own
  folder (created automatically under `~/.nexus-ai/projects/` or a folder
  you choose), optional link to a company, search and status filters.

### Changed
- Typography: Inter (Latin) + IBM Plex Sans Arabic, bundled offline
  under the SIL OFL 1.1 (licenses in `frontend/public/fonts/`); no font
  CDN request, so the UI looks the same on Windows, Linux and phone.
- Spacing pass across every page: buttons, forms, cards and toolbars no
  longer sit stuck together (meetings, providers/API, office included).
- Sidebar now follows the site theme (light sidebar in light mode), and
  the collapsed rail is a clean centered icon rail with badges, search,
  notifications, theme and language still reachable.
- Memory page redesigned to match the rest of the app.
- Office editing: walls snap and join at endpoints/corners (no gaps or
  overlaps), placement/size limits relaxed, office page follows the theme
  instead of staying white.

### Fixed
- Notifications panel no longer clips inside the sidebar; the
  admin-board message shows in full.
- Team members table and other hard-coded white surfaces follow dark mode.
- Internet features audit: HTTP MCP sessions, `web.search` parsing,
  GitHub skill-import URLs (repo/folder links) and provider network-error
  handling were broken and are fixed; see
  `docs/INTERNET_FEATURES_CHECK.md`. Push sending still needs VAPID setup.

## [0.5.2] - 2026-12-24

### Changed
- Fresh installs now start in English everywhere (UI, page title, tray,
  starter office/skill/template names, backend-generated labels and
  notifications), ignoring browser/OS language. The 57-language switcher
  remains; an explicit choice persists across restarts and wins over
  `?lang=` links.
- 3D office graphics are fixed at the highest preset automatically
  (antialiasing, shadows, pixel ratio up to 2): the quality selector,
  per-quality FPS caps (which made FPS rise with quality) and
  auto-degrade are removed; the FPS meter now shows the true frame rate.

### Fixed
- Backend-served PWA: `/sw.js` and the web manifest are now served as
  real files instead of falling through to the SPA index.
- English UI no longer leaks Arabic rank/section labels evaluated before
  translations load, and two mistranslated labels were corrected.

## [0.5.1] - 2026-12-23

### Security
- Registration now closes after the first (instance-admin) account unless
  the owner explicitly sets `OPEN_REGISTRATION=true`. Previously anyone
  who could reach a LAN-exposed port could register, found a company and
  reach host-level tools (stdio MCP / code execution).
- Instance-admin gate for stdio MCP create/discover/change and for
  `code.execute` grants; filesystem grants reject overly broad paths.
- Provider base URLs validated: https required for public hosts, no
  embedded credentials, private/local targets instance-admin only;
  provider secret refs are now UUIDs.
- SSRF guard uses `is_global` (blocks CGNAT etc.); redirects must stay
  inside the grant's domains; all outbound fetches stream with byte caps.
- Skill import authorizes before fetching; zip import caps entries and
  uncompressed size; warning-flagged skills install disabled pending
  admin review; vetting covers name/description and Arabic patterns.
- Task runs discover only granted MCP servers (cached first), tool calls
  capped per iteration, `max_retries` capped; audit log redacts
  recursively and no longer stores result bodies.
- Meetings (provider spend) require admin+; visual-memory quota and
  nosniff/CSP-sandbox image serving; push endpoints reject private hosts.
- Refresh-token reuse revokes the whole token family; emails are
  case-insensitive; login timing equalized; auth rate-limit state pruned.
- Sandbox output capped, temp dirs cleaned, Windows kill path fixed;
  secret store writes are atomic 0600 in a 0700 directory.
- `bcrypt` declared directly (was transitive via unused passlib, removed).
- Electron: sandboxed renderer, navigation/window-open locked to the
  local backend, auto-update feed must be https.
- Agent actions require ADMIN+ (no member impersonation of privileged
  employees); hiring requests are company-scoped with validated refs;
  task PATCH requires MEMBER+; client cost estimates cannot undercut the
  server estimate; providers attach only to the company owner's company;
  only the owner can demote an admin.
- Host-header guard against DNS rebinding (loopback/private-LAN hosts
  only) and a Content-Security-Policy; frontend defaults to same-origin
  API base; service worker caches only OK responses and push URLs are
  same-origin only; desktop sidecar inherits an allowlisted env only.

## [0.5.0] - 2026-12-22

### Changed (clean spacious office — user-added decor, resizable floor)
- Removed all built-in decor that made the office look crowded: zone
  furniture, row/department carpets, corner plants, posters/clock, floor
  and desk lamps, mugs/papers. Desks are clean (monitor/keyboard/mouse)
  and the starter office is bigger (32x20) with desks well separated,
  no zones/walls/doors by default.
- Decor/furniture is now opt-in: a build-mode catalog (plant, sofa,
  meeting table, rug, floor lamp, bookshelf, whiteboard, chair) the user
  places, drags, rotates, resizes and deletes; pieces persist in the
  layout (schema v3 `decor`) and render in both 2D and 3D.
- The office itself is resizable: size presets (24x16 / 32x20 / 44x28 /
  56x36) plus custom width/depth, persisted as `office_size`; the 2D
  canvas, 3D floor/walls and camera framing follow it, and shrinking
  clamps to the placed content so nothing is clipped or lost.

### Changed (bright office visual redesign — look only, no new features)
- Daylight office inspired by a reference video (original implementation, no
  copied assets/code): large windows with sky, light walls and wood floor,
  department-colored floor zones and monitors showing content.
- Employees stand and walk between desks, meeting room, lounge, cafeteria
  and playground on a calm cycle (working employees stay seated typing);
  name + role labels in 2D and 3D; richer character variety/animation
  (hair/skin/shirt palettes, walk swing, typing arms), reduced-motion safe.
- Top-down 2D floorplan with labeled zones and legend when the user adds
  them; bright theme. Fit-to-canvas zoom fixed so the office is never clipped.
- Visual fixes after screenshot review: 2D walls/doors render as thin
  bands (no white frame over the side room), zone/department names moved
  to the legend under the canvas, employee name pills clamped inside the
  canvas, fewer simultaneous walkers; 3D camera fits the whole office to
  the container aspect, smaller lounge sofa, lighter quality presets
  (pixel-ratio/FPS caps, no antialias below high, 512px shadows,
  hardware-aware default quality, faster auto-degrade).

## [0.4.0] - 2026-12-22

### Added (meetings & growth — 7 features)
- Meetings: create a meeting with agenda and participating employees, run a
  turn-based discussion with transcript/decisions/action items, owner
  intervention, and owner-approved conversion of action items into real tasks
  (a meeting alone executes nothing).
- Workday schedules + morning report: daily `HH:MM` schedules create draft
  tasks for a responsible employee (once per day, or immediately via
  "run now"); the morning report summarises the last 24 hours (tasks,
  pending approvals, model cost, active employees).
- Marketplace: curated skill sources and employee templates; skill install
  from GitHub/raw URLs through the existing fetch + vetting path (admin
  only), employee templates create employees with no provider key attached.
- Visual memory: upload an image with title/description, stored server-side
  and served back only through the authenticated image endpoint.
- Generic retail cash-on-delivery (COD) store template: one click creates a
  new company preset for a COD retail store (starter departments, employees
  and order-intake/confirmation/shipping follow-up tasks). Generic only —
  no real business names, prices or private data.
- PWA + notifications: installable manifest/service worker (static shell
  only, API traffic never cached), browser notification permission and push
  subscription storage, test notification, in-app notification list with
  mark-as-read. Honest limit: push subscriptions are stored but not sent
  until VAPID keys are configured.
- Simulations: describe a scenario and options; advisory risk/cost/impact
  scoring with a recommendation. Executes nothing, creates no tasks and
  spends no money.
- All seven live in one lazy-loaded "Meetings & growth" section; see
  `docs/FEATURES_0_4.md` for endpoints, limits and security notes.

## [0.3.1] - 2026-12-22

### Fixed (user-journey problem hunt)
- Boards Memory/HR/Proposals tabs crashed (React hooks violation).
- Browser Back left the app on a blank page; sections are now history entries.
- Double-clicking Create could create duplicate companies; submit guards added
  to company/provider/task forms, with visible validation messages instead of
  silent no-ops (register, company, provider, task, employee model, skill,
  board card, hiring request).
- Provider secret is optional for local providers (e.g. Ollama).
- Chat list now includes a newly started conversation immediately.
- Task form can require owner approval before running (approval gate was
  unreachable from the UI); presence strip refreshes faster after decisions.
- Mobile: compact horizontal nav, office build tools and layout no longer
  overflow the viewport; inactive nav items are readable.
- i18n leaks/mistranslations fixed (Departments, Senior, Pin, retention,
  MCP command/arguments, org-chart empty state, login error).
- Budget percent bar hidden when no monthly budget is set; empty skills are
  rejected by the API.

## [0.3.0] - 2026-12-22

### Improved (office polish round)
- Night-office 3D: warm key + cyan fill lighting, ACES tone mapping,
  shadows, wood-plank floor texture, night windows, posters, plants,
  rug, floor lamp, monitor screen content, nicer chairs, smaller
  nameplates; closer default camera.
- Character model rebuilt with adult proportions, shaped face/hair,
  lofted limbs, fingers and natural idle/typing/wave/walk animation
  (12,168 tris, 543 KB GLB).
- Build mode: tools palette with hints, ghost preview with grid snap,
  drag walls/doors/desks, undo (Ctrl+Z), R rotate, Delete, Esc,
  room preview while building, save feedback, touch-friendly toolbar.
- Performance: initial JS 281.8→211.4 kB (lazy sections, three.js
  vendor chunk), truly shared geometries/materials (355→41 / 317→46),
  render loop pauses when hidden/off-screen, FPS caps by quality,
  presence N+1 fixed, gzip + immutable asset caching.

### Added
- Cozy office redesign: compact scale (0.42 m/grid unit, 1.26x0.84 m desks
  each with monitor, keyboard, mouse and mug), office customization editor
  (floor/wall/desk colors, build/move/rotate/delete walls and doors,
  persisted in layout schema v2 and reflected in both 2D and 3D), and
  auto-detected enclosed rooms (flood-fill over wall cells; doors bound a
  room) with naming, occupants, working-now and responsible/head panel.
  Starter layout is a compact 22x14 office with a partition wall + door
  forming a detected department room. Improved Blender character
  (16,972 tris): hair cap with open face, eyes/brows/smile, collar,
  buttons, pocket, belt, fingers, shoe soles; same rig/clips/materials.
- Always-on team presence strip (real office-presence state on every
  page except the office itself): working / waiting-approval / blocked
  counts, per-employee chips with current task, collapsible, and the
  waiting count links straight to Approvals.
- Blender-made 3D employee characters (`frontend/public/models/employee.glb`,
  generated by `tools/blender/make_character.py`; editable
  `tools/blender/employee.blend` included): skinned clones tinted per
  employee (shirt/skin/hair/pants), seated `idle` / `typing` / `wave`
  clips driven by real presence status plus a standing `walk` clip,
  ~17k triangles so many clones stay cheap on modest GPUs. The
  procedural avatar remains the fallback while the model loads or if
  loading fails, and the backend serves `/models` from the built
  frontend dist.
- `docs/DESIGN_RESEARCH.md`: design research (Gather, WorkAdventure,
  CrewAI/AutoGen, Linear, Notion) with prioritized, honest-state
  improvements for NEXUS AI.

### Changed
- Design-token/type-hierarchy pass: locked spacing scale
  (4/8/12/16/24/32/40/48), hairline borders, radius/text/leading
  tokens, Arabic-safe headings (no letter-spacing/uppercase that would
  break letter joining), calmer empty states, RTL-safe money/percent
  rendering, department-colored zones with name pills in the 2D
  office, and readable room/zone labels that characters no longer hide.
- UI strings now total 676 keys in each of the 57 locales (full key
  parity, no empty values).

### Fixed
- Presence/dashboard numbers now share one backend summary: pending
  approvals counted once server-side, and a stale waiting-for-approval
  task with no pending approval record no longer claims "waiting on you"
  in the presence strip while the dashboard card shows zero.
- Six audit fixes: (1) the real app version is reported everywhere
  (`/health`, OpenAPI, MCP clientInfo) from the single source of truth
  `backend/app/version.py` instead of a hardcoded 0.1.0; (2) keyless
  local providers (e.g. Ollama) can be probed without an API secret;
  (3) keyless local providers can be used in employee chat, matching
  the task runner; (4) the office presence SSE connection no longer
  closes/reopens on every snapshot (endless reconnect loop);
  (5) the occupied-desk label no longer overlaps the character's head
  in the 2D office; (6) raw English enum/status labels and undefined
  CSS tokens (`--color-primary`, `--radius`, `--shadow-sm`) are fixed.

## [0.2.1] - 2026-12-22

### Security
- Removed the blanket `null`-origin CORS allowance added in 0.2.0: the
  same-origin build needs no CORS for the phone, and a future
  APK-bundled UI must add an explicit narrow allowance after review.
- LAN security tests: an unpaired device can reach `/health` only;
  private chats/employees/companies reject unauthenticated reads and
  writes, and a pairing token grants nothing until redeemed into a
  session. Loopback stays the default; LAN remains opt-in.

## [0.2.0] - 2026-12-21

### Added
- Mobile pairing for the Android client: stable backend port (NEXUS_PORT,
  default 8000), LAN health/frontend serving, "Pair a phone" QR page with
  5-minute single-use tokens (`nexus://pair?host=…&port=…&token=…`),
  USB/adb-reverse pairing for development, and docs/MOBILE_PAIRING.md.
  New pairing strings added to all 57 locales (English fallback outside
  Arabic, pending native review).

## [0.1.2] — 2026-12-21

### Security
- Desktop dependency overrides clear the remaining Dependabot alerts
  from the electron-builder tree: `tar` 7.5.24 → 8.1.12 (17 high
  advisories, build-time only), `minimatch` 9.0.9/10.2.6 → 11.0.20
  (build-time only), and `semver` 7.7.4 → 7.8.6 (also the copy shipped
  inside `electron-updater`). Electron 45.8.1 → 45.8.2.
- One alert remains open by necessity: `glob` 7.2.3 (moderate,
  build-time only, pulled by `@electron/asar` 3.4.1 and `rimraf` 2.6.3).
  The only fixed release is glob 14, whose API breaks both callers
  (callback removal), so packaging would hang/throw. It runs only while
  packaging, over the app's own folders; revisit when electron-builder
  ships an asar that accepts a fixed glob.
- Backend: declared the `cryptography` dependency the secret store
  already used (pinned 51.0.1 in requirements) and removed the stale
  `jose` hidden import from the PyInstaller spec. `pip-audit` clean.

## [0.1.1] — 2026-12-21

### Fixed
- CI Lint job: backend now has an explicit Ruff configuration and the
  codebase passes it; frontend lint no longer silently skips on failure.
- Frontend tests under Vitest 5 (constructor mocks) and jest-dom v8
  type entry (`@testing-library/jest-dom/vitest`).

### Security
- Replaced unmaintained `python-jose` (known CVEs, pulls vulnerable
  `ecdsa`) with PyJWT for token signing/verification.
- Upgraded FastAPI/Starlette (multiple Starlette CVEs in 0.37.x),
  python-multipart, and pytest (CVE fixed in 9.0.3).

### Changed
- Dependency updates from Dependabot PRs #1–#17 applied and verified
  together: uvicorn, alembic, structlog, httpx, Electron 45,
  electron-builder 26, ESLint 10, Vite 8 / Vitest 5, testing-library,
  and GitHub Actions (checkout/setup-*/artifact actions).
- TypeScript moved to 6.0.3 instead of 7.0.2 (PR #12): typescript-eslint
  does not support TS 7 yet, so 7 would break lint; revisit when it does.

## [0.1.0] — 2026-12-20 (first public release)

### Added
- Virtual companies with departments, ranks, managers and an org chart;
  employees are fully user-defined (role, model, tools, permissions).
- Bring-your-own OpenAI-compatible providers; per-employee model choice;
  provider keys encrypted locally, never shared with team members.
- Tasks with a persistent queue, human approval gates, budgets and cost
  tracking per company/employee; interrupted tasks resume after restart.
- Per-employee tool grants enforced by the backend, sandboxed code
  execution, per-employee skills (vetted import) and private MCP servers
  (backend-isolated per employee).
- Scoped memory (company/employee/task/user) with full-text search,
  injection into tasks, and strict cross-company isolation.
- Interactive 2D and 3D office sharing one layout, live presence from real
  task state, animated seated characters, auto desk assignment.
- Collaboration: owner/admin/member/viewer memberships, single-use invite
  codes, opt-in LAN hosting (localhost by default, never internet-exposed).
- Management workspace: overview dashboard, activity log, notifications
  center, onboarding wizard, command palette (Ctrl+K), dark/light themes,
  task/memory/HR/proposal boards, admin board, private per-employee chat.
- Permission-based employee actions with manager → CEO → owner escalation;
  HR hiring always requires owner approval.
- Desktop app (Electron + bundled backend sidecar): Linux AppImage/.deb,
  Windows NSIS installer via GitHub Actions, close-to-tray background
  running, start-on-login. Installers are unsigned for now.
- UI in 57 languages (638 strings, full key parity, automatic RTL/LTR;
  Arabic is the original). Translations are machine-assisted — native
  speaker review welcome.

### Known limitations
- Sandbox is process-level (rlimits, minimal env, timeout kill); no
  network namespace yet — treat `code.execute` as trusted-code only.
- Free/local models without native tool-calling use a fenced-JSON fallback.
- Windows installer builds only in CI; unsigned (SmartScreen warning).
- Auto-update needs a configured update server.
- mDNS discovery, LAN TLS and operational-transform layout merging are not
  implemented.
