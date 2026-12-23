# 0.4 features — meetings & growth

Seven features approved 2026-12-22, grouped in one lazy-loaded
"الاجتماعات والنمو" (Meetings & growth) section in the sidebar
(`frontend/src/components/Features7Section.tsx`, API client
`frontend/src/api/features7.ts`). Every tab is a working form/list against
the backend contract below — no decorative buttons. Errors from the
backend are shown in place; empty lists show an explicit empty state.

| Tab | Endpoints |
|---|---|
| Meetings | `POST/GET /companies/{id}/meetings`, `POST …/meetings/{mid}/run`, `…/intervene`, `…/approve-actions` |
| Workday & morning report | CRUD `/companies/{id}/schedules`, `POST …/schedules/{sid}/run-now`, `GET /companies/{id}/morning-report` |
| Marketplace | `GET /companies/{id}/marketplace`, `POST …/marketplace/install-skill {url}`, `POST …/marketplace/employee-template {template_id}` |
| Visual memory | `POST/GET /companies/{id}/visual-memories`, `GET …/visual-memories/{vid}/image` |
| Cash-on-delivery store template | `POST /companies/from-template/retail-cod` |
| Notifications | `GET /companies/{id}/notifications`, `POST …/notifications/subscribe`, `…/test`, `…/{nid}/read` |
| Simulations | `POST/GET /companies/{id}/simulations` |

## How each works

1. **Meetings.** Create a meeting with a title, agenda and at least one
   participating employee, then run it: participants discuss in turn and
   the meeting records a transcript, decisions and action items. The
   owner can intervene with a message at any point. Action items become
   real tasks **only** when the owner clicks "approve action items" —
   a meeting by itself executes nothing and spends nothing beyond the
   model calls of the discussion itself.
2. **Workday schedules + morning report.** A schedule names a responsible
   employee, a daily time (`HH:MM`) and a task template (title + prompt).
   When due, the backend creates a **draft** task for that employee (once
   per day); "run now" does the same immediately. Schedules can be
   enabled/disabled and deleted. The morning report summarises the last
   24 hours: tasks done/total, pending approvals, model cost, active
   employees.
3. **Marketplace.** Lists curated skill sources and employee templates.
   Installing a skill takes a URL and goes through the same fetch +
   vetting path as skill import (GitHub/raw URLs only, blocked content
   rejected, admin only). Adding an employee from a template creates that
   employee with no provider key attached — assign a model afterwards.
4. **Visual memory.** Upload an image with a title/description; it is
   stored server-side and shown back through the authenticated image
   endpoint (fetched as a blob with the session token, never a public
   URL). The file picker previews the image before saving.
5. **Retail cash-on-delivery store template.** One click creates a new
   company pre-set for a cash-on-delivery retail store (starter
   departments, employees and tasks for order intake, confirmation and
   shipping follow-up), then offers to open it. The current company is
   untouched. This is a generic template: it contains no real business
   names, prices or private data.
6. **PWA + notifications.** `frontend/public/manifest.webmanifest` +
   `frontend/public/sw.js` make the production build installable; the
   service worker is registered in `frontend/src/main.tsx` (production
   only, so Vite dev/HMR is never served stale). The Notifications tab
   requests browser notification permission, subscribes via
   `pushManager` when available and stores the subscription on the
   backend, sends a test notification, and lists in-app notifications
   with mark-as-read. Clicking a push notification focuses/opens the app
   at the target URL (`notificationclick` in the service worker).
7. **Simulations.** Describe a scenario and list options (one per line);
   the backend scores the options (risk/cost/impact heuristics) and
   returns a recommendation. A simulation is advisory only: it executes
   nothing, creates no tasks and spends no money.

## Limits (honest)

- **Push is stored, not sent.** The backend keeps push subscriptions but
  has no VAPID keys configured, so it never sends Web Push messages;
  notifications are in-app, plus the browser permission/subscription
  plumbing ready for when VAPID is added. Subscribing may fail in
  browsers that require an `applicationServerKey` — the UI says so
  instead of pretending it worked.
- **Schedules are daily.** The due-check understands a daily `HH:MM`
  (or equivalent daily cron); richer cron expressions are accepted by
  the API but only run via "run now". Due schedules create draft tasks;
  they do not auto-run tasks or spend budget on their own.
- **Meetings/simulations quality** depends on the assigned employees'
  models; simulation scoring is a keyword heuristic, not a forecast.
- **Visual memory** stores the image and caption; any analysis shown is
  whatever the backend recorded — the UI does not invent a description.
- **i18n:** new strings are Arabic source keys with English translations;
  the other 55 locales currently carry the English text as fallback for
  these keys (key parity enforced by `scripts/i18n-audit.py` and the
  i18n test) until `scripts/translate-locales.py` is run for them.

## Security notes

- All endpoints require the normal authenticated session and company
  role checks; the frontend sends the bearer token on every call,
  including the visual-memory image fetch.
- The service worker caches **only** the static shell/assets
  (`/assets/`, `/icons/`, `/fonts/`, manifest, navigation fallback).
  API/auth/company traffic is never cached, so private data does not sit
  in a shared browser cache.
- Skill installation is the highest-risk action here: a skill is
  instructions your employees will follow. The UI warns to review the
  source; the backend restricts URLs to GitHub/raw, requires a
  `SKILL.md`, runs vetting and rejects blocked content, and requires
  admin role.
- Meetings, schedules, simulations and the template never publish,
  message customers or spend money by themselves; consequential steps
  (approving action items, running tasks, assigning provider keys) stay
  explicit owner actions, consistent with the approval model elsewhere.
- Push subscription endpoints must be `https://` URLs (enforced
  server-side) and are stored per user/company.
