# Changelog

All notable changes to NEXUS AI. Versions follow Semantic Versioning;
desktop/backend/frontend versions are kept in lockstep.

## [Unreleased]

## [0.11.8] - 2026-12-31

### Fixed
- Manual board cards could only move between columns via footer
  buttons; dragging a card with the mouse did nothing. Manual
  cards are now draggable onto another column (with a drop
  highlight), while task-generated cards stay put. Getting
  Started validation (company/provider/CEO/LAN port) showed its
  error without focusing the offending field; renaming a company
  to whitespace silently did nothing; employee duplicate-name
  and missing-model errors left focus on Save; and clearing a
  board card's edit title silently disabled Save. All now focus
  or explain the field (real-use sweep 2026-12-31 08:36,
  frontend cycle 3).
- Validation errors in the department, provider (create and
  edit), board add-card/hiring, and task create/plan-preview
  forms left keyboard focus on the submit button instead of the
  first empty or invalid field (duplicate-name and bad-URL
  errors included); they now focus the offending field like the
  company/employee forms already did. With no employees in the
  company, Skills assign/link buttons sat silently disabled
  beside an empty employee picker; a hint now says to add an
  employee first (real-use sweep 2026-12-31 08:36, frontend
  cycle 2).
- NAT64 URLs embedding a private address
  (https://[64:ff9b::127.0.0.1]/v1, dotted spelling) were
  accepted for plain users as provider, MCP-server and push
  endpoints because the address reads as "global"; every NAT64
  (well-known and local-use) and transition form embedding a
  loopback/LAN/metadata IPv4 now counts as local in all outbound
  URL checks, including web.fetch. MCP servers answering with a
  deeply nested, empty or result-less reply (or stdio
  notifications with no initialize answer) read as a silent
  success: discovery returned no tools and no error, wiped the
  previously discovered tools and marked the server healthy;
  those replies are now clear errors and a failed discovery
  keeps the previous tools. Sandboxed code could connect to
  ::ffff:127.0.0.1 and :: past the private-address guard;
  IPv4-mapped, unspecified and every loopback/private spelling
  are blocked (real-use sweep 2026-12-31 08:44, backend cycle).
- A whitespace-only project name silently disabled "Add project"
  with nothing saying why; a hint now explains the field cannot be
  blank. The expected-tokens and office resize width/depth number
  fields snapped a cleared value to 0, so typing produced "05"
  (and an empty office resize blur shrank the item to one cell);
  they can be cleared while typing and an empty blur keeps the
  size. A whitespace schedule title/prompt round-tripped to a
  generic server error with focus on the page heading; it is
  rejected locally and focuses the first blank field (the
  marketplace skill-URL form likewise). Grant/MCP validation
  errors left focus on the submit button instead of the first
  empty field, and a whitespace MCP name/command/URL passed the
  empty check; both dialogs now focus the offending field
  (real-use sweep 2026-12-31 08:36, frontend cycle 1).
- A short Arabic company name in the LTR sidebar hugged the far
  edge, leaving a gap after the avatar (dir="auto" made the name's
  start the right side); it now aligns to the UI's inline start
  while long names still truncate at their logical end. Avatar
  initials were a single raw character: an emoji-first employee
  rendered a broken half-glyph, "(Paren) Person" showed "(", and a
  lone Arabic initial read like a Latin "i"; initials now take the
  first letter/number of the first two words (Arabic initials
  separated so they do not ligature) across presence, chat,
  employees, dashboard, and the sidebar. The invite, tool-grant,
  MCP-server, and new-chat dialogs opened without moving focus,
  invite/new-chat ignored Escape, and closing dropped focus to the
  page body; they now take focus on open, close on Escape, and
  return focus to their trigger (MCP form labels are associated
  with their inputs too). Creating a memory or meeting with an
  empty/whitespace title showed a generic error and left focus on
  the Add button or page heading; it now focuses the first empty
  field (simulations likewise). The invite expiry/max-uses number
  fields snapped a cleared value to 0, so typing produced "05";
  they can be cleared while typing and out-of-range values focus
  the offending field (real-use sweep 2026-12-31 07:54, frontend
  cycle).
- A restricted filesystem grant on /proc/self (or any full grant)
  could read /proc/<pid>/environ, leaking the server process
  environment, and /sys and /dev (raw disks) were equally open;
  all three are now always blocked for filesystem tools, grant
  creation, and sandboxed code. MCP PATCH could switch a server
  http->stdio without a command (or blank a stdio command),
  storing a server that only failed at discover time; the merged
  state is validated like create. Visual memory accepted
  truncated images on magic bytes alone (8-byte PNG header,
  3-byte JPEG), storing broken images; each format's structure
  and terminator are now required. Intervening in a meeting then
  running it overwrote the transcript and lost the owner's
  turns; user turns now carry over. Provider status
  inactive/disabled was accepted but never checked, so tasks,
  chat, and meetings kept spending through a "disabled"
  provider; execution now refuses it (real-use sweep
  2026-12-31 07:54, backend cycle).
- Future IP-literal hosts (https://[v7.a]/v1) were accepted and
  stored as public provider/MCP URLs (push endpoints too); no HTTP
  stack can connect to them and provider probe answered 503
  "Invalid IPv6 address" — bracketed hosts must now be real IP
  literals. Office layout item ids accepted empty/NUL/bidi-override
  values while the names/labels beside them were guarded. Board
  cards accepted a link that does not match their board (a
  memory-board card carrying task_id, a tasks-board card carrying
  memory_id), storing a link no board renders (real-use sweep
  2026-12-31 06:54, backend cycle).
- An expanded presence strip on a phone stretched one chip to
  1225px for a very long unbroken employee name (the chip's
  max-width was relative to an unconstrained list item), clipping
  the name with no ellipsis; the item is capped too. The dashboard
  "Export report" button with a download arrow only opened the
  last-day report modal and never downloaded anything; it now says
  "View report". Archiving a company was one click with no confirm
  and its toast had no Undo, unlike every other reversible action;
  the toast now offers Undo, which restores and reselects the
  company. Visual-memory Save sat silently disabled until an image
  was picked; a hint now says to choose an image first. A denied
  browser-notification permission read "Rejected" and the Enable
  button stayed clickable even though browsers never re-prompt
  after a denial; it now reads "Blocked", explains where to
  unblock, and disables Enable (real-use sweep 2026-12-31 06:54,
  frontend cycle).
- A wrong-password login dropped keyboard focus to the page body
  (the inputs disable while loading) and the error was not
  announced; focus now returns to the password field, selected,
  and the error is a live alert (register server errors refocus
  the email field the same way). "Explore models" on a provider
  disabled its own button while probing and never gave focus
  back; it now refocuses after the probe. The Budgets usage
  tables were squeezed into 61-76px columns on phones (rows up
  to 180px tall, one word per line); they keep natural column
  widths and scroll sideways inside their wrap instead. Small
  touch targets on phones (presence toggle 30px, office canvas
  tools 33px, presence pills 28-38px, small buttons 32-36px)
  grow to at least 40px on coarse pointers. Creating a skill
  with an empty name/instructions showed the banner but left
  focus on the Create button; it now focuses the first empty
  field (real-use sweep 2026-12-31 05:54, frontend cycle).
- Percent-encoded hosts were still accepted and stored on
  provider create/PATCH and push-subscribe endpoints
  (`%31%32%37.0.0.1` is 127.0.0.1) while plain loopback is
  refused for non-admins; they now refuse `%` in the host like
  MCP URLs already did. Register `remember_me` silently coerced
  `"yes"`/`1`/`0`, choosing a session lifetime instead of
  refusing like every other JSON toggle; it is now strict.
  Memory secret detection stored sshpass inline passwords and
  htpasswd/crypt password hashes verbatim; both shapes are now
  refused (prose about the tools still passes). Decision
  note/reason fields (approval reason/reviewer note,
  proposal-decide note, admin-board note) stored NUL and
  bidi-override characters; they now reject them. Executing an
  approved agent-action proposal bypassed the multiline text
  guard, storing a NUL department description, task prompt and
  hire role verbatim; execution now validates like the direct
  APIs (real-use sweep 2026-12-31 05:54, backend cycle).
- A memory card whose title is one long unbroken string
  (auto-captured task titles) stretched the card past the viewport:
  page-level horizontal scroll on tablets, clipped title and body
  on phones and in Arabic RTL; titles now wrap inside the card.
  The Budgets by-employee table was ~1339px wide inside its scroll
  wrap on a 390px phone, so only the first column showed; it now
  fits with wrapping cells. A long project name pushed the status
  badge half outside its card edge on phone/tablet; the card head
  wraps and the badge stays whole. Closing Ctrl+K with Escape
  after opening it while focus sat on the page body dropped focus
  back to the body; it now lands on the search trigger. When the
  backend died mid-use, a lazy section's failed CSS preload showed
  the raw internal asset URL ("Unable to preload CSS for …"); it
  now shows the friendly retry line and reloads on Retry
  (real-use sweep 2026-12-31 04:54, frontend cycle).
- Chat messages and meeting interventions accepted and stored NUL,
  ESC and bidi-override characters verbatim while other text
  fields reject them; multiline text now rejects control/bidi
  characters (Arabic, emoji, tabs and newlines still pass).
  Intervening in a meeting after its action items were approved
  appended turns and spent provider calls after the final state;
  it now conflicts (draft/completed intervene still works).
  Onboarding silently coerced `used_before: "yes"` and
  `step: "2"` instead of refusing them; both are now strict.
  Office room/zone names and desk labels accepted blank and
  control/bidi names; they now follow the same name rules as
  everywhere else. A detected room's head employee was not
  validated, so a nonexistent or other-company employee could be
  stored as head; it is now checked like desk assignments
  (real-use sweep 2026-12-31 03:54, backend cycle).
- A task drawer with a long unbroken title clipped the title and
  blanked the drawer body; titles and details now wrap. Escape
  did not close the board add-card modal (every other modal
  closes) and Cancel dropped focus to the body; Escape closes
  and focus returns to the column's + Card button. The Overview
  Recent runs table stretched to ~3000px on one long task title,
  pushing employee/duration/status off-screen; it now fits with
  wrapping titles. Office 2D width/depth steppers had no
  accessible names and the depth row was labeled "Height"; they
  are now named Decrease/Increase width/depth and labeled Depth.
  An invalid provider URL claimed the name/URL were missing even
  when both were filled; it now says the URL is not valid
  (real-use sweep 2026-12-31 03:54, frontend cycle).
- The chat control/bidi guard had not reached the other multiline
  fields: task prompts, company/project/department descriptions,
  employee system prompts, meeting agendas, simulation scenarios
  and options, memory, skill instructions/descriptions (including
  markdown import), board card text, hiring justifications,
  schedule task templates, plan-preview goals and visual-memory
  captions all stored NUL/ESC/bidi-override characters verbatim;
  they now reject them (Arabic, emoji, tabs, newlines still pass).
  Toggle fields silently coerced `enabled`/`pinned`/`archived`/
  `requires_approval`/`include_system_prompt`/LAN `https` values
  like `"yes"`/`"no"`/`1`/`0`; they are now strict booleans like
  `can_hire` already was. Office layout coordinates accepted
  `x: true` (stored as 1) and `x: "3"` (stored as 3); coordinates,
  sizes and the layout version are now strict integers (unknown
  layout keys stay lenient and are stripped before storing, so a
  newer client's extra keys cannot break saving). A
  percent-encoded outbound host (`%31%32%37.0.0.1`, `127.0.0.1%09`)
  was accepted for MCP/provider URLs while plain loopback is
  refused for non-admins; percent-encoded hosts are now refused.
  Integer request fields (board position, task priority/retries,
  invite expiry/uses, LAN port, plan token counts) silently
  coerced numeric strings; they are now strict integers
  (real-use sweep 2026-12-31 04:54, backend cycle).
- Skill size limits depended on the door: manual create/patch
  capped instructions at 200,000 characters, but markdown, GitHub,
  ZIP and marketplace imports stored up to ~1M (and descriptions
  past the manual 2,000 cap); one stored cap now applies to every
  path, with a clear error naming the limit. Visual memories could
  never be deleted (DELETE returned 404), so a mistaken upload
  stayed until the company was deleted; the creator or a company
  admin/owner can now delete one (row and file), viewers and
  strangers cannot, and archived companies stay frozen.
  `provider_model_id` stored zero-width/NBSP invisibles inside the
  id and sent them to the provider, which failed opaquely; they
  are rejected at the boundary. Display names stored BOM and soft
  hyphen, making invisible twins of existing entries; both are
  rejected while Arabic, emoji-ZWJ and Persian-ZWNJ names still
  pass. A provider in "error" state still executed tasks, chat and
  meetings, and probing never recorded the result (status stayed
  "untested" forever unless edited by hand); the probe now records
  active/error (a manually disabled provider stays off), "error"
  blocks execution with a message naming the recovery, and
  "untested" still runs so a new provider can prove itself on
  first use (real-use sweep 2026-12-31 08:36, backend cycle).

## [0.11.7] - 2026-12-31

### Fixed
- Sending a chat message dropped keyboard focus to the page body
  (the composer disables while sending); focus returns to the
  composer. Customize-interface Hide/Show buttons were all named
  just "Hide" for screen readers; they now name their item, and
  the font-size slider announces percent instead of "1". Choosing
  a Ctrl+K result navigated but left focus on the body; it now
  lands on the new section heading. Closing the notifications
  panel with Escape from inside it dropped focus to the body; it
  returns to the bell (mega hunt 2026-12-31, frontend cycle 8).
- Office zoom-out read "Minimize" (and minimize/maximize/call-code
  variants in a dozen locales; the invite placeholder read "Enter
  call code"); zoom and invite labels now say what they do. An
  invalid Local Network port and an invalid budget showed their
  error banner at the section top, off-screen on phones; the field
  is now scrolled into view and focused. Downloading a backup and
  restoring a bad backup file dropped keyboard focus to the page
  body (busy-disabled buttons); focus returns to the button.
  Light-theme muted text was 4.26:1 on the app background, below
  WCAG AA for small text; it is now 5.17:1. Joining by invite code
  with an empty/whitespace code silently did nothing; it now shows
  an error and focuses the field
  (mega hunt 2026-12-31, frontend cycle 7).
- Importing a corrupt backup zip while any company was archived
  returned 409 "Company is archived and frozen", blaming the
  archive for a bad file, because the freeze guard ran before
  backup validation; a missing local restore had the same
  misleading answer. The file is now validated first (corrupt
  upload / missing local backup report their own 422), and only a
  valid backup is refused 409 while a company stays archived
  (mega sweep 2026-12-31, backend final fix).
- Memory Pin/Unpin was translated as Install/Uninstall in 54 of 57
  locales (German "Installieren/Deinstallieren", French
  "Installer/Désinstaller", …), so unpinning a memory read like
  uninstalling software; every locale now says pin/unpin. API
  modules that used raw fetch (companies, tasks, employees, memory,
  office, providers, tools, …) never refreshed an expired
  30-minute access token, so mid-session actions failed with raw
  "Not authenticated" and logged the user out despite a valid
  refresh token; they now share apiFetch's silent refresh + retry.
  Opening the mobile nav drawer left keyboard focus on the Menu
  button tabbing through the page behind the backdrop; focus now
  moves into the drawer and returns to Menu on close. Collapsed
  sidebar nav buttons and the company switcher had only a title,
  no accessible name; they now carry aria-labels. An unknown or
  wrong-case hash (#nonexistent, #OFFICE2D, #tasks/123) left the
  URL naming a section not on screen and Back kept landing on the
  dead hash; hashes are now normalised to the shown section.
  Register validation reported one problem at a time (bad email,
  then short password, then mismatch — three round-trips); all
  problems now show together with focus on the first invalid field
  (mega hunt 2026-12-31, frontend cycle 6).
- A whitespace-only meeting intervention appended an empty user
  turn and still triggered a responder reply (provider spend for
  "Got your note: ."); blank interventions are now refused. A
  visual-memory file_name containing a labeled secret was stored
  sanitized but still readable ("password__Hunter2.png"); file
  names now get the same secret scan as captions. A schedule
  task_template with a whitespace-only title/prompt created a
  blank task on run-now, bypassing the task blank checks; blank
  templates are now refused and legacy ones fall back to the
  schedule name. An inactive/archived employee could be assigned
  an office desk, occupying it while unable to work; seating
  them now conflicts (unassigning still works). And a company
  viewer (read-only) could trigger the project data-file write,
  which writes files to disk; it now requires member+
  (mega sweep 2026-12-31, backend cycle F).
- A visual-memory caption containing a labeled secret was stored
  and shown to every company viewer; captions now get the same
  secret scan as company memory. Decision simulations accepted a
  single option (it "won" by default) and blank/whitespace option
  names (unnamed ranked rows); at least two named options are now
  required. An office desk could point at a room that is not in
  the layout, an orphan that renders nowhere; saving such a
  layout is now refused (legacy layouts still load). Company
  memory stored labeled identity/bank secrets (ssn, passport,
  national id including the Arabic label, tax id, bank account,
  signing key), Docker Hub tokens (dckr_pat_...) and leetspeak
  password labels ("p@ssw0rd: ..."); all are now refused while
  benign prose still passes. And a schedule task_template with a
  non-string title/prompt (123, true, a list) was silently
  coerced to text, so the schedule ran a task titled "123";
  non-string template fields are now refused
  (mega sweep 2026-12-31, backend cycle E).
- Keyboard focus dropped to the page body after archiving a
  memory, saving a board-card edit, creating a task, saving a
  company edit, completing/archiving a project and saving a
  department edit; focus now lands on the memory search field,
  the card, the create-task button, the company's Edit button,
  the project card and the add-department button. The English
  label for unpinning a memory read "Uninstall"; it now reads
  "Unpin" (mega hunt 2026-12-31, frontend cycle 5).
- Keyboard focus dropped to the page body after hiding the
  dashboard "Start here" card, saving an employee edit, creating
  a meeting / schedule / simulation (busy-disabled submit
  buttons), and saving a provider edit; focus now lands on the
  page heading, the create-employee button, the section heading
  and the provider's Edit button respectively
  (mega hunt 2026-12-31, frontend cycle 4).
- A board card with board="hr" was created (201) but no board or
  column set renders hr cards (the HR tab shows hiring requests),
  so it was silently lost; hr cards are now refused and legacy
  ones can only be deleted. Company memory stored short labeled
  license/activation/recovery/product/serial/redemption/gift-card
  keys (including Arabic labels); all are now refused while benign
  prose and coupon codes still pass. Logging out with a
  rotated-out refresh token left the session alive — the
  successor access and refresh tokens kept working; logout now
  revokes the whole session family. Opening a chat thread or the
  office layout in an archived company created rows through a
  GET, bypassing the freeze (a viewer could do it); archived
  reads no longer write. And concurrent skill creates with the
  same name in one company mostly all succeeded, leaving twin
  rows that later 500'd lookups; a (company, name) unique index
  plus race-tolerant create paths now keep exactly one
  (mega sweep 2026-12-31, backend cycle D).
- Keyboard focus dropped to the page body after marking all
  notifications read or clearing them, creating a project (the
  reset disabled the focused submit button), creating a
  department, and archiving a company; focus now lands on the
  panel close button, the project name field, the add-department
  button and the create-company toggle respectively. Empty skill
  import / MCP link submitted to the server and its message
  banner rendered far above the form; both now validate locally,
  focus the empty field, and the banner scrolls into view
  (mega hunt 2026-12-31, frontend cycle 3).
- Adding a board card and closing Getting Started (Escape/Skip)
  both dropped keyboard focus to the page body; focus now lands on
  the new card / the page heading. Whitespace-only meeting and
  schedule titles and out-of-range invite numbers showed raw
  backend validation text ("title: Value error, Title cannot be
  empty"); they now show a plain localized message. Saving an
  employee with an empty name/role showed its error at the modal
  top, far from the Save button; the first empty field is now
  scrolled into view and focused. A failed update re-check kept
  claiming "You are on the latest version" from the previous
  check; it now reports the check could not run
  (mega hunt 2026-12-31, frontend cycle 2).
- Company memory stored entry/access codes ("passcode: 1234",
  "door code: 1234", «الرقم السري: 1234»), markdown-bold labels
  ("**password:** …"), short bearer tokens and labeled bank
  account/routing/sort-code numbers; all are now refused while
  benign prose still passes. The company monthly budget only
  gated tasks: with the cap reached, chat still replied and
  meetings still ran on provider quota, and their spend was
  never counted toward the budget; chat/meeting/intervene now
  stop at the cap (409) and their provider costs are recorded.
  A filesystem grant folder with a wildcard ("/tmp/*") was
  accepted and stored but never matched any real path, silently
  doing nothing; wildcard patterns are now refused with a clear
  message. Decision simulations accepted duplicate option names,
  making the ranked result ambiguous; option names must now be
  unique. And a provider returning HTTP 200 with an error body
  (quota, unknown model) failed tasks with the misleading
  "Provider returned no choices"; the provider's real error
  message is now surfaced (mega sweep 2026-12-31, backend
  cycle C).
- Ctrl+K search found nothing for Arabic queries in an English UI
  ("المهام") or multi-word queries ("alpha dashboard"); it now
  matches both languages and token by token. Closing the guided
  tour (Escape/Skip) dropped keyboard focus to the page body; it
  now returns to the opener or the page heading. Memory search
  with no match claimed "No memories yet" and clearing the query
  left the stale empty list; it now says "No results" and clearing
  restores the list. Task search with no match showed a blank
  list; it now shows "No results". The empty company-name error
  rendered off-screen above the form on phones; the name field is
  now scrolled into view and focused. The topbar notifications
  bell shrank to 22px wide on phones; it is now at least 40px.
  Budget figures printed unformatted ("$1000000000"); they now use
  thousands separators and two decimals
  (mega hunt 2026-12-31, frontend cycle 1).
- Company memory's secret scan missed short labeled passwords
  ("password: Hunter2"), many other-language labels, lowercase
  IBANs, totp/cvv/session/wifi labels, fullwidth/zero-width/spaced
  labels, arrow separators and Arabic-Indic digits; then quoted
  JSON-style labels ("'password': 'hunter2'"), short
  pass:/secret:/token: values, client_secret:, and Arabic labels
  with no separator («كلمة السرHunter2») slipped through too. All
  are now refused while benign prose still passes. Loopback
  wildcard-DNS domains (sslip/nip/xip/traefik.me/vcap.me/fuf.me),
  home.arpa/.lan/.home and octal embedded quads counted as public
  hosts; then the bare-hex quad 7f.0.0.1.nip.io, single-label
  hostnames (db, intranet, metadata) and Kubernetes .svc names
  did too — all are now treated as local everywhere, so only the
  instance admin can point a provider or MCP server at them.
  Approving an agent-action proposal silently ignored an edited
  action_payload and executed the original; it now executes the
  edited payload (and refuses one on reject, or a malformed one,
  leaving the proposal pending). Running memory retention without
  a company_id deleted expired memories inside archived
  companies, breaking the archived freeze; archived companies are
  now skipped. An MCP server returning a non-object JSON-RPC
  result crashed with a 500; it is now a clean connection error
  on both transports. The same user racing an invite with
  max_uses=1 got one 200 and seven 410s instead of the idempotent
  membership; all racers now get the one membership (and an
  existing member re-joining a revoked/expired/exhausted invite
  gets it back too). Board cards accepted a negative position on
  create and edit; position must now be >= 0. And chat accepted
  role="system"/"employee" from clients while silently storing
  the message as a user message; client messages must now have
  role "user" (mega sweep 2026-12-31, backend cycles A+B).
- Global shortcuts still acted behind the language dropdown and the
  notifications panel (Alt+T navigated away with either open); both
  now count as overlays. Language search only matched native names
  verbatim, so "Arabic", "Spanish" or " ar " found nothing; it now
  matches the English name too and ignores surrounding spaces. A
  long unbroken skill name/description stretched Skills & MCP to
  1781px on a 390px phone; skill and MCP cards now wrap. Deleting a
  skill, MCP server or schedule dropped keyboard focus to the page
  body; focus now lands on the next delete button (or the
  create/name field) (cycle hunt 2026-12-31 00:21, frontend).
- Company memory still stored secrets written with symbols or dots
  ("password: Abc!def#12345", "api_key: abc.def.ghi.jkl"), PIN/OTP
  and verification/recovery codes, French/Spanish/German and
  transliterated-Arabic labels ("mot de passe: …", "kalemat el ser
  hiya …"), Arabic labels with diacritics/tatweel, and "باسورد
  الحساب: …"; all are now refused while benign prose still passes.
  Loopback-alias wildcard DNS (lvh.me, localtest.me) and the
  decimal form 2130706433.nip.io counted as public hosts, so a
  non-admin could point a provider or MCP server at loopback; they
  are now treated as local everywhere. Agent-action payloads with
  flat or mistyped keys were silently ignored while defaults took
  their place ({"name": "DeptX"} created a department literally
  named "New Department"); unknown payload keys are now refused.
  The same user joining via invite concurrently got 409 conflicts
  instead of the documented idempotent membership. And HTTP MCP
  accepted a JSON-RPC response carrying the wrong id and silently
  turned a batch-array reply into "no tools"; it now matches ids
  like the stdio transport (cycle hunt 2026-12-31 00:21, backend).
- Company memory's secret scan only knew English labels, so Arabic
  phrasings ("كلمة السر هي …", "كلمة المرور: …", "الباسورد …") and a
  bare "pass: …" were stored while the English forms were refused;
  both are now detected, while benign Arabic prose ("كلمة السر
  مطلوبة للدخول") still passes. Login with a decomposed (NFD) email
  failed although registration stored the composed form; emails are
  now normalized consistently. Unknown keys nested inside a
  simulation option, grant constraints, push-subscription keys and
  employee action_permissions were silently stored/ignored (a
  "cost_usdd" typo left the estimated cost null, a "create_taskk"
  permission granted nothing); they are now refused. And
  *.localhost was classified as a public host, so a non-admin could
  point an https provider at sub.localhost and the server connected
  to the loopback service; it is now treated as local everywhere
  (cycle hunt 2026-12-30 23:54, backend).
- Global shortcuts (Alt+letter navigation, "?", Ctrl+K) acted on the
  page behind the employee/department modals, because those dialogs
  use a different overlay class the shortcut guard did not know —
  Alt+T while creating an employee navigated away and lost the form.
  A long unbroken project name stretched its card to 843px on a
  390px phone (1083px on a tablet) and a long meeting title widened
  Meetings & growth to 985px; both now wrap inside their cards.
  Deleting an employee, provider or department dropped keyboard
  focus to the page body; focus now lands on the next delete button
  (or the create button). The employee/task drawer never took focus
  when opened (it stayed on the covered card) and Escape dropped it
  to the body; it now focuses its close button and returns focus to
  the opener. The Boards tabs had no tab semantics and ignored
  arrow keys; they now expose role/aria-selected and arrows
  (RTL-aware), Home and End move and select
  (cycle hunt 2026-12-30 23:54, frontend).
- A mistyped field name in an API request was silently ignored
  while a default took its place: a company budget cap typo left
  the company uncapped, a task approval-gate typo created a task
  that ran without approval, a provider URL typo paired the new
  secret with the old endpoint, and a schedule "enable: false"
  typo created an enabled schedule. Unknown fields are now refused
  on mutating endpoints (including schedule task-template keys);
  the employee form's flat can_* permission checkboxes, which were
  among the silently ignored fields, now actually save and show.
  Company memory also accepted "credentials are user / password"
  and "login details: user / password" phrasings, and a memory
  created with an expiry date in the past was accepted but
  immediately invisible in every list; both are now rejected
  (cycle hunt 2026-12-30 23:33, backend).
- A long unbroken company name stretched its card past every small
  viewport (761px wide on a 390px phone); card text now wraps
  inside the grid. Re-selecting the same skill ZIP a second time
  silently did nothing because the file input kept its value; it
  now resets after each pick. An Undo toast was dimmed and
  unclickable behind create/edit modals and the wizard (z-index
  300 under 400/1200); toasts now sit above them. The Enter that
  confirms an IME composition navigated away in the Ctrl+K palette
  and fired memory search / office rename-resize with half-composed
  text; all are composition-guarded like chat. Deciding an approval
  and deleting a notification, memory or project dropped keyboard
  focus to the page body; focus now lands on the next item (or the
  heading/search box). Copying the LAN address always failed on the
  plain-http LAN origin, where navigator.clipboard does not exist;
  copy now falls back like the invite-code copy. The Meetings &
  growth tabs ignored arrow keys despite their tablist role; arrows
  (RTL-aware), Home and End now move and select
  (cycle hunt 2026-12-30 23:33, frontend).
- Company memory accepted a secret written with a spaced label
  ("api key is …", "secret key is …", "private key is …") because
  the secret scan only knew the joined forms (api_key/apikey);
  spaced labels are now detected too, while benign prose ("the api
  key is required …") still passes. Assigning an employee to a desk
  with a mistyped field name (seat_id for desk_id) silently
  unassigned them instead of rejecting the request; unknown fields
  are now refused. Registration accepted passwords containing
  control characters (e.g. a pasted NUL byte) that cannot be typed
  back at login, and emails with a local part over the 64-character
  mail limit; both are now rejected up front
  (cycle hunt 2026-12-30 22:56, backend).
- Pressing Enter on an employee/task card's inner Edit/Execute
  button also opened the card's profile/detail drawer behind the
  form (the keydown bubbled to the card), and Space did nothing on
  the focused card; cards now react only to keys pressed on the
  card itself, Enter or Space. Task search was case-sensitive
  ("approveme" found nothing), unlike every other search; it now
  ignores case. In chat, the Enter that confirms an IME
  composition (Arabic/CJK input) sent the half-composed message;
  it no longer sends. The language menu ignored ArrowUp/ArrowDown
  and Enter in its search box, forcing Tab through 57 languages;
  arrows now move between search and options and Enter picks the
  first match. Scrolling the page while a number field (budget,
  port, tokens) still had focus silently stepped its value; the
  field now blurs on wheel so a scroll cannot change a number
  unnoticed (cycle hunt 2026-12-30 22:56, frontend).

## [0.11.6] - 2026-12-30

### Fixed
- Moving a board card with the keyboard (Enter on its move button)
  unmounted the focused button and dropped focus to the page body,
  losing the keyboard user's place; focus now lands on the moved
  card, and deleting a card returns focus to its column's
  "+ Card" button (hourly real-use sweep 2026-12-30 20:54,
  frontend).
- Sandboxed `code.execute` code could list, stat, rename, chmod,
  truncate and delete inside the secret directory and `~/.ssh`
  because the sandbox audit hook blocked only `open()` —
  filenames and metadata leaked and mutations succeeded. Path
  operations (listdir/scandir/mkdir/remove/rename/chmod/chdir/
  truncate/xattrs/rmtree, plus stat/lstat/access/readlink/
  mknod/mkfifo which raise no audit event) now share the same
  credential/sensitive-directory check as `open()`
  (hourly real-use sweep 2026-12-30 20:54, backend).
- The Customize interface and Keyboard shortcuts panels never took
  keyboard focus when opened (focus stayed on the covered button
  behind them) and dropped focus to the page body when closed with
  Escape, losing the keyboard user's place; both now move focus
  into the panel on open and return it to the opening button on
  close (hourly real-use sweep 2026-12-30 19:54, frontend).
- API responses (login, backup export, company data) carried no
  `Cache-Control` header, so a browser or LAN proxy could
  heuristically cache token-bearing and backup responses; they now
  default to `no-store`, while routes with their own policy (hashed
  static assets, visual-memory images) keep it. A short
  OpenAI-style key (`sk-` + 26 chars) was also accepted into company
  memory because the secret scan required 32+ chars after the
  prefix; it now requires 20+ with a word boundary
  (hourly real-use sweep 2026-12-30 19:54, backend).
- Opening a section while offline (or from a stale tab after an
  update) showed the raw internal asset URL and its Retry button
  could never recover, because the failed lazy import stays cached;
  it now shows a friendly message and Retry reloads the app
  (hourly real-use sweep 2026-12-30 18:54, frontend).
- The mobile navigation drawer now closes with Escape and when
  navigating by hash/history (it stayed open over the new section),
  and its menu button reports `aria-expanded`. Avatar initials for
  names starting with an emoji no longer split the character and
  render a broken glyph (hourly real-use sweep 2026-12-30 17:54,
  frontend).
- A permitted agent action that failed validation (e.g. creating a
  department with a non-hex color) returned a 500 instead of the
  validation error, because the rollback expired the actor row
  before the audit log read it; it now returns the proper 422
  (hourly real-use sweep 2026-12-30 16:54, backend).
- MCP tool input schemas are now stripped of terminal-escape and
  bidi-override characters like tool names and descriptions
  already were, so a hostile server cannot smuggle them into
  stored rows or employee prompts through schema fields
  (hourly real-use sweep 2026-12-30 16:54, backend).
- Meetings & growth validation/action errors (e.g. creating a
  meeting with no participant) no longer offer a misleading Retry
  button that only reloads the tab and leaves the form untouched;
  Retry now appears only when loading a tab actually failed
  (hourly real-use sweep 2026-12-30 16:54, frontend).
- The Ctrl+K search palette now keeps its arrow-key selection
  scrolled into view (the highlight used to move below the visible
  list), opens visibly above create/edit modals and the wizard
  instead of hidden underneath them, and one Escape closes only
  the palette, not the modal below it too
  (hourly real-use sweep 2026-12-30 15:54, frontend).
- An approved agent action creating a department stored its color and
  description unvalidated, so a non-hex color (or over-long
  description) poisoned the row and every department list, detail and
  org-chart response failed with a 500 from then on. The action now
  applies the same limits as the departments API, and department
  responses sanitize any already-poisoned row instead of failing
  (hourly real-use sweep 2026-12-30 15:54, backend).
- The Ctrl+K search palette now closes with Escape even after Tab
  has moved focus from the search field to a result button
  (hourly real-use sweep 2026-12-30 14:54, frontend).
- Board card action buttons now wrap inside the card instead of
  spilling past its border (Delete overflowed by ~42px)
  (hourly real-use sweep 2026-12-30 14:54, frontend).
- MCP tool discovery is now bounded: a server returning hundreds of
  tools with huge descriptions (or a 100k-char tool name with
  terminal escape codes) no longer bloats the database, every MCP
  list response and employee prompts — discovered lists are capped
  (256 tools, name/description/schema/total size limits) and
  control characters are stripped, including for previously cached
  lists (hourly real-use sweep 2026-12-30 14:54, backend).
- The browser tab title now names the current section (e.g.
  "Tasks · NEXUS AI", in the chosen language) instead of plain
  "NEXUS AI" on every screen, so open tabs and history entries are
  distinguishable (hourly real-use sweep 2026-12-30 13:54, frontend).
- A malformed IPv6 literal in a provider base URL, HTTP MCP-server
  URL or push-subscription endpoint (e.g. `http://[::1/v1`) now gets
  the normal "must be an http(s) URL with a host" validation error
  instead of a 500: urllib's urlparse raises on such input itself,
  and that exception escaped unhandled (hourly real-use sweep
  2026-12-30 13:54, backend).

## [0.11.5] - 2026-12-30

Hourly real-use sweep fixes after v0.11.4: server-side session
revocation on sign-out, wizard resume across reloads and devices,
concurrent-delete claims, provider/MCP secret leak hardening, memory
secret-detection coverage, board-card and focus/keyboard fixes, and
tap-target/sidebar polish. README screenshots refreshed with clean
English-default captures.

### Fixed
- Browser Back/Forward (or a hash edit) with the Ctrl+K palette or
  another overlay open now closes the overlay instead of changing
  the page behind it and leaving it floating over the new section,
  and the server-unreachable screen now carries the NEXUS AI name
  instead of an anonymous card (hourly real-use sweep 2026-12-30
  12:54, frontend).
- Passwords are NFC-normalized: the same visible password sent in
  decomposed (NFD) form by another device/keyboard now signs in
  instead of being refused; HEAD requests answer like GET without a
  body instead of 405 (uptime/LAN health probes, `curl -I`); and
  visual-memory images send an ETag with private caching and honor
  If-None-Match (304) and Range (206/416) instead of re-downloading
  whole on every phone view, while a double-extension upload name
  (`photo.png.exe`) is no longer stored as `photo.png.png` (hourly
  real-use sweep 2026-12-30 12:54, backend).
- A client that hangs up mid-request-body (phone dropping off Wi-Fi
  during an upload or sign-in) no longer logs an unhandled-exception
  500 traceback: the JSON body guard and the global error handler now
  treat a disconnect while reading the body as a quiet 400 (hourly
  real-use sweep 2026-12-30 11:54, backend).
- Memory secret detection no longer freezes the server on very
  large text: the URL-password pattern rescanned its scheme at
  every offset of a long word-character run (a 2 MB provider reply
  blocked the whole server, health checks included, for ~63 s in
  the task auto-capture scan), and the Set-Cookie pattern rescanned
  to end-of-line per mention. Both patterns are now bounded and
  linear; what they detect is unchanged (hourly real-use sweep
  2026-12-30 10:54, backend).
- Text link buttons (e.g. "View all" on the dashboard) are now at
  least 32px tall tap targets instead of ~18px, and a long Arabic
  company name in the sidebar now truncates from its start with the
  ellipsis at the correct end instead of showing only its tail
  (hourly real-use sweep 2026-12-30 08:54, frontend).
- Memory secret detection also refuses GitLab runner/deploy/SCIM/
  CI-job/agent tokens (`glrt-…`, `gldt-…`, `glsoat-…`, `glcbt-…`,
  `glagent-…`, beside the existing `glpat-…`) and a labeled crypto
  recovery phrase (`seed phrase: <12 words>`); prose about a seed
  phrase without an assignment still passes (hourly real-use sweep
  2026-12-30 08:54, backend).
- Closing the Ctrl+K search palette (Escape, backdrop, or choosing
  a result) now returns keyboard focus to the element that had it
  before the palette opened, instead of dropping it to the page
  body (hourly real-use sweep 2026-12-30 07:54, frontend).
- Closing the create-company, create-provider or create-task form
  with Escape, or the employee create/edit modal, now returns
  keyboard focus to the button that opened it (focus used to drop
  to the page body, losing a keyboard user's place), and those
  create-form toggle buttons report `aria-expanded` (hourly
  real-use sweep 2026-12-30 06:54, frontend).
- Memory secret detection now refuses `private_key` /
  `private_key_id` assignments (e.g. a GCP service-account JSON
  fragment): the bare 40-hex value used to pass as a git-SHA-shaped
  reference. A hex digest explicitly labeled as a checksum
  (`sha256 …`, `md5 …`, `checksum=…`, release SHA256SUMS style) is
  now accepted instead of being rejected as a generic long token;
  the same digest unlabeled is still refused (hourly real-use
  sweep 2026-12-30 06:54, backend).
- Opening the create-company, create-provider or create-task form
  now focuses its first field (like employees/departments already
  did): focus used to stay on the toggle button outside the form,
  so typing went nowhere and Escape did nothing in real use. The
  provider and task create forms also close with Escape now,
  matching the company form (hourly real-use sweep 2026-12-30
  05:54, frontend).
- Deleting a skill that is assigned to an employee works again: the
  concurrent-delete claim ran before the assignment/usage rows were
  flushed, so every delete of a skill in use failed with a conflict
  (hourly real-use sweep 2026-12-30 05:54, backend).
- Provider and MCP secrets containing line breaks or other control
  characters are refused instead of being stored: such a secret made
  the HTTP client raise an error quoting the whole Authorization
  header, leaking the secret into stored task errors, MCP discover
  results and database exports. Transport error messages are also
  redacted as defense in depth (hourly real-use sweep 2026-12-30
  05:54, backend).
- Memory secret detection also refuses Square access tokens
  (`sq0atp-…`) and OAuth secrets (hourly real-use sweep 2026-12-30
  05:54, backend).
- Concurrent deletes of the same row no longer all report success:
  employee, task, company, board card, skill (and skill unassign),
  MCP server, tool grant, notification, hiring request and member
  removal/leave now claim the row, so exactly one parallel DELETE
  succeeds and the rest get 404 instead of every caller being told
  it deleted the row (with per-caller side effects such as secret
  purges and duplicate audit rows) (hourly real-use sweep
  2026-12-30 04:54, backend).
- Memory secret detection also refuses empty-user URL passwords
  (`redis://:password@host`) and Sentry DSNs, and no longer rejects
  a benign git commit SHA (40-char hex) as a generic long token
  (hourly real-use sweep 2026-12-30 04:54, backend).
- Getting Started wizard cross-device resume: resuming past the
  company step on a device without local wizard progress no longer
  strands the CEO step on "create a company first" when the company
  created earlier exists on the server; the wizard adopts the
  existing active company so setup can continue (hourly real-use
  sweep 2026-12-30 03:54, frontend).
- Skill ZIP import no longer mistakes the macOS `__MACOSX/._SKILL.md`
  AppleDouble sidecar (or names like `notskill.md`) for the skill
  file: only an exact `SKILL.md` basename qualifies and a root copy
  wins over nested ones, so a Mac-created zip imports the real skill
  instead of a blank one named "skill" (hourly real-use sweep
  2026-12-30 03:54, backend).
- Memory secret detection also refuses PyPI tokens, mod-97-valid
  IBANs, AWS-secret-shaped tokens, Azure `AccountKey=` connection
  strings, Slack webhook URLs, JDBC `?password=` parameters and
  `Set-Cookie` session values (hourly real-use sweep 2026-12-30
  03:54, backend).
- Board card footer buttons (move/edit/delete) wrap inside the card
  instead of spilling past its border in narrow columns
  (hourly real-use sweep 2026-12-30 01:54, frontend).
- Memory secret detection covers more shapes and stops false alarms:
  OPENSSH/PGP/ENCRYPTED private-key headers, passwords embedded in
  URLs (`postgres://user:pass@host`), HTTP Basic headers, GitLab
  PATs, Stripe-style keys, `pwd`/`passwd`/`passphrase` and dotted
  `api.key` assignments, and Luhn-valid payment-card numbers are now
  refused on memory write; benign UUIDs and long hyphenated filename
  slugs are no longer rejected as secrets (hourly real-use sweep
  2026-12-30 01:54, backend).
- Sign-out now revokes the session on the server (`POST
  /auth/logout`): a copied refresh/access token stops working after
  logout instead of staying valid until expiry; other devices stay
  signed in, and the UI clears local tokens immediately even offline
  (extra real-use sweep 2026-12-29 late).
- A manual board card linked to a task can be edited and deleted
  again (it was refused as "task-generated" even though generated
  entries are synthetic); deleting the card never touches the task
  (extra real-use sweep 2026-12-29 late, backend).
- The Getting Started wizard resumes after a reload mid-setup:
  creating the company before the step synced used to auto-complete
  onboarding on the server, so the wizard vanished. The step is now
  recorded before company creation and an explicit progress update
  past the company step no longer auto-completes (extra real-use
  sweep 2026-12-29 late).
- `POST /auth/logout` with an empty JSON body or a null refresh
  token answers `{"ok": true}` again instead of 422, matching its
  always-ok contract for clients that already cleared their tokens
  (hourly real-use sweep 2026-12-30 00:54, backend).
- Board cards can be edited from the UI (new Edit button with an
  inline title/description form), and a manual card that links a
  task now shows its move/edit/delete buttons again: they were
  keyed on `task_id`, so linked manual cards looked task-generated
  and were stuck even after the backend allowed editing/deleting
  them. Only synthetic `task_<id>` entries hide the buttons now
  (hourly real-use sweep 2026-12-30 00:54, frontend).

## [0.11.4] - 2026-12-29

Archived companies are now truly frozen, plus hourly real-use sweep
fixes after v0.11.3 (backup restore from the UI, office furniture
placement, tablet widths, session expiry, destructive-action
confirmations, and backend validation hardening). README screenshots
refreshed with clean English-default captures.

### Fixed
- Ctrl+K search results with a very long label (e.g. a company named
  with a repeated phrase) no longer render as one giant blank row
  thousands of pixels tall hiding every other result: labels and
  hints are clamped to a single ellipsized line (hourly real-use
  sweep 2026-12-29 23:54, frontend).
- Memory secret detection no longer misses common secret shapes:
  quoted assignments (`api_key = '...'`), the prose form ("my
  password is ..."), a split keyword ("pass word: ..."), AWS access
  key ids (AKIA/ASIA), Google API keys, GitHub fine-grained PATs and
  JWTs are now refused on memory write like other secrets, instead of
  being stored and later injected into prompts; ordinary notes and
  documentation phrasing ("password is required") stay allowed
  (real-use sweep 2026-12-29 23:54, backend).
- Importing a skill ZIP that is not a zip file (or any other failed
  skill import) no longer banners the raw API error JSON — including
  the correlation id — which also pushed the Skills page wider than
  a phone screen: the clean server message ("File is not a zip
  file") is shown instead, and the message card wraps long words
  (real-use sweep 2026-12-29 22:54, frontend).
- Probing an archived (frozen) company without signing in, or as a
  signed-in outsider, no longer reveals that the company exists and
  is archived: the freeze guard used to answer 409 before any
  authentication or membership check (the same applied to backup
  import/restore, where non-admins got the freeze message instead
  of an auth error). Unauthenticated callers now get 401, outsiders
  the normal 403/404, and only members, instance admins and
  signed-in invite holders see the frozen response; authorized
  frozen writes are still refused with 409 (real-use sweep
  2026-12-29 22:54, backend).
- Importing an empty skill no longer creates a blank skill literally
  named "skill" with zero instructions: an empty or whitespace-only
  SKILL.md, frontmatter with no body (zip, markdown paste, GitHub and
  marketplace installs), whitespace-only manual instructions, and
  editing a skill's instructions down to empty are all refused with a
  clear message, matching what manual creation already required
  (real-use sweep 2026-12-29 21:54, backend).
- The new-meeting participant picker is now searchable when a company
  has more than eight employees (before it was one long checkbox list
  with no way to find a person); already-selected participants stay
  visible while filtering so a choice is never hidden (real-use sweep
  2026-12-29 20:54, frontend).
- Rotating the `X-Forwarded-For` header no longer bypasses the
  login, registration and pairing rate limits (uvicorn trusted the
  header from a loopback peer and rewrote the client address, so
  each guess got a fresh bucket): every launch point now disables
  proxy-header trust, forwarded-header requests share one
  rate-limit bucket in the app as a backstop, and device-session
  IPs are never recorded from an asserted address (real-use sweep
  2026-12-29 20:54, backend).
- Meeting cards no longer leak the raw backend status
  (`actions_approved` now reads "Action items approved", localized),
  and the "Approve action items" button is disabled on draft/running
  meetings, when there are no action items, and after approval —
  before it stayed clickable in all three states and clicking it
  before running the meeting gave no visible feedback (real-use
  sweep 2026-12-29 19:54, frontend).
- Archived companies are now truly frozen: reads, unarchiving and
  hard delete stay available, but every other write or
  provider-spending action scoped to the company (tasks, meetings,
  chat, invites, employees, boards, office, budgets, tools,
  notifications, schedules and more) is refused with 409, including
  entity-id-only API routes and invite join by code. The background
  scheduler and queued-task resume skip archived companies, running
  tasks/meetings are parked on archive, and in-flight runs stop
  before any further provider spend. Whole-instance import/restore
  is refused while an archived company exists so it cannot rewrite
  a frozen company.
- Deeply nested JSON request bodies no longer 500 or drop the
  connection (recursion in the request guard), nesting past 100
  levels is a clean 422, and the invalid-Unicode guard now covers
  `+json` content types and any casing; provider completions with
  empty/malformed content now fail tasks cleanly instead of
  "completing" with an empty result or leaking a Python internal
  error, content-parts replies are extracted in tasks and chat, and
  chat shows its failure message instead of a blank reply
  (real-use sweep 2026-12-29 19:54, backend).
- A request body containing a lone-surrogate Unicode escape (such as
  `\ud800`) no longer crashes the server with a 500 or poisons a
  record so every later list containing it fails: chat messages and
  schedule templates that used to 500 on save, and employee
  permission/scope fields and simulation options that were stored
  unreadable, are now rejected up front with a clear 422, while
  Arabic text, emoji, and a literal `\ud800` typed as text keep
  working. Employees already carrying such a value list normally
  again (real-use sweep 2026-12-29 18:54, backend).
- Destructive actions that fired on a single click now ask first,
  naming what will go: deleting a library skill, deleting a
  per-employee MCP server, and revoking a team invite (whose button
  also said "Cancel" — it now says "Revoke invite"). The tool-grant
  revoke confirmation already existed but named neither tool nor
  employee; it now does. The grant, MCP and discovered-tools modals
  and the invite modal are real `aria-modal` dialogs, so keyboard
  Tab stays inside them instead of escaping into the page behind.
  If the session expires mid-use (refresh token gone or rejected),
  the app returns to the sign-in screen instead of staying in a
  logged-in-looking shell banner-ing raw "Not authenticated" with a
  useless Retry; autosaved form drafts survive for after re-login.
  The chat empty state no longer tells users to pick an employee
  "from the sidebar" (there is no such list — it points at the
  employee buttons below), and the login/register email fields
  declare `autocomplete="email"` for password managers (real-use
  sweep 2026-12-29 17:54, frontend).
- Creating an employee-scoped memory while naming a different company
  than the employee's no longer returns success and silently files it
  under the employee's company; like other cross-company references
  it now returns 404 (task-scoped memories likewise). Budget and
  invite requests with a misspelled field name (for example
  `monthly_cap_usd` or `expires_in_hours`) no longer silently do
  nothing or fall back to defaults behind a success response — they
  are rejected with 422, while the real fields keep their existing
  validation. A JSON boolean is no longer accepted as the onboarding
  step, and push subscriptions with malformed keys are rejected
  instead of stored unusable (real-use sweep 2026-12-29 17:54,
  backend).
- A non-admin opening Local Network no longer sees a red raw-English
  "Instance admin only" banner with "Checking status..." forever and
  an enabled Start button that only failed after clicking. The page
  now shows a calm admin-only note in the UI language and disables
  Start/Stop, port, HTTPS, QR and device controls upfront, like the
  Updates page (real-use sweep 2026-12-29 16:54, frontend).
- Placing office furniture works again when you confirm the piece:
  "+ Add furniture" pre-arms Plant, and clicking Plant in the palette
  silently disarmed it, so floor clicks placed nothing and Save
  stayed disabled with no explanation. Re-clicking the armed build
  or decor item now keeps it armed (Esc / Cancel disarms), and Esc
  closes the inline company create/edit forms like every modal
  (real-use sweep 2026-12-29 15:54, frontend).
- A company or employee can no longer be named with characters that
  render as an empty row (Braille blank, Hangul fillers, a lone
  variation selector or combining mark) — the blank-name guard now
  covers blank glyphs, not just invisible format characters, while
  ZWJ emoji and Arabic names with harakat stay valid. A skill ZIP
  listing the same entry twice is rejected instead of silently
  importing the second copy, matching backup import. Schedule cron
  expressions for impossible dates ("0 0 31 4 *", "0 0 30 2 *") are
  rejected instead of storing a schedule that can never fire; leap
  day and day-of-week schedules stay valid (real-use sweep
  2026-12-29 15:54, backend).
- An inactive or archived employee no longer replies in chat or
  speaks in meetings: their tasks already failed at the gate, but
  chat and meetings kept spending provider quota on them. Chat now
  conflicts before storing the message, meetings skip inactive
  participants (and conflict when everyone is inactive). A JSON
  boolean is no longer accepted as a number — `true` silently became
  a $1 budget, a 1-hour invite, a card position of 1 — money,
  priority, retries, card position and invite expiry/max-uses now
  reject booleans with 422 while ordinary numbers keep working.
  Display names reject deprecated tag characters (U+E0000–U+E007F),
  which only made invisible twins of existing entries (real-use
  sweep 2026-12-29 16:54, backend).
- On the Updates & Backup page a successful-import banner no longer
  survives a later failed import/export/backup (success and error
  showed at once), and a non-admin now sees the admin-only update
  check, backup download and restore buttons disabled upfront
  instead of failing only after clicking. The presence strip
  refreshes every 5s even while sync is live, so it stops saying
  "no employees yet" right after the first employee is created.
  At 901–1100px the sidebar group chevron is back at the trailing
  edge (it sat tight against the label), the topbar search shrinks
  instead of pushing the bell/avatar off-screen at large zoom, and
  the office furniture palette fades at its scroll edge instead of
  hard-clipping a card (real-use sweep 2026-12-29 14:54, frontend).
- Two concurrent employee edits that would form a manager cycle
  (A's manager set to B while B's manager is set to A) no longer both
  succeed: the manager change is applied with a single guarded
  update that re-checks the cycle rule atomically, so exactly one
  edit wins and the other is rejected instead of persisting a cycle
  the sequential check correctly blocks. A skill ZIP whose SKILL.md
  starts with a UTF-8 BOM (common from Windows editors) now keeps its
  name and description instead of importing as a generic "skill",
  and provider model probing drops duplicate model ids and ids too
  long to ever assign to an employee (real-use sweep 2026-12-29
  14:54, backend).
- Restoring a backup from the Updates & Backup page works again:
  the API helper forced a JSON `Content-Type` on the multipart
  upload, so the server never received the file and every restore
  failed with "file: Field required" — including valid backups.
  FormData bodies now keep the browser's multipart content type,
  an invalid file reports "Not a valid zip backup", and a stale
  error banner no longer survives a later successful
  import/export/backup on that page (real-use sweep 2026-12-29
  13:54, frontend).
- At 1025–1100px the full labelled sidebar shows its nav labels
  and badges again (the 12:54 restore covered 901–1024px only,
  leaving a wide icon-only rail above that), and the tablet
  sidebar's active item is no longer faded at its trailing edge
  by a leftover horizontal-scroll mask from the old top-bar nav
  (real-use sweep 2026-12-29 13:54, frontend).
- Office layout saves now store the validated layout model instead of
  the raw request JSON, so unknown keys smuggled into the layout
  (e.g. decor `rotation`/`scale` or arbitrary nested JSON) no longer
  persist and get echoed back to every viewer. Layout colors (theme,
  room, zone, decor) must now be hex values as the UI produces;
  strings like `expression(alert(1))` are rejected at save time
  instead of being interpolated into CSS/SVG fills (real-use sweep
  2026-12-29 13:54, backend).
- Provider base URLs (and HTTP MCP / push endpoint URLs) with an
  out-of-range port such as `:0` or `:99999` are now rejected when
  saved with a clear message, instead of being stored and failing
  later at probe/call time with a confusing connection error
  (real-use sweep 2026-12-29 12:54, backend).
- At tablet-landscape widths (901–1100px) the page no longer
  overflows horizontally and the topbar avatar is back on screen:
  an old icon-rail rule made the topbar bell wrap 416px wide. The
  full 224px sidebar in that range also shows its labels again
  instead of a wide empty icon rail (real-use sweep 2026-12-29
  12:54, frontend).
- The chat empty-state employee picker button no longer sizes to a
  very long employee name (it reached 1798px and spilled past both
  sides of the chat card); the name wraps inside the card
  (real-use sweep 2026-12-29 12:54, frontend).
- The Employees page no longer shows "No employees yet" beside a
  load error (for example offline), which implied the team was
  empty; the error state now stands alone with its Retry button
  (real-use sweep 2026-12-29 18:54, frontend).
- The Companies list no longer stays stale in a second tab: a
  company created in another tab updated the sidebar badge but not
  the open list until reload. The list now quietly refetches when
  the tab regains focus, on sync events, and on the same 15s
  cadence as the sidebar badges (real-use sweep 2026-12-29 18:54,
  frontend, two-tab check).


## [0.11.3] - 2026-12-28

Real-use sweep fixes: same-tab navigation, unclipped modals,
keyboard dismissal, and board move buttons that no longer error.
README screenshots refreshed with clean English-default captures.

### Added
- Filesystem and web tool permissions are now the admin's explicit
  choice per employee: restricted (the default) to the folders or
  domains the admin lists, or full permission when the admin selects
  it. The grant form shows both options in plain language instead of
  raw JSON, restricted grants must list at least one folder/domain,
  and empty constraints never silently mean full access. Credential
  files, sensitive directories, the app database, and
  private-network addresses stay blocked even with full permission.
- Existing tool grants can now be edited in place (Edit button on
  each grant, same restricted/full access form prefilled, saved via
  `PATCH /tools/grants/{id}` with the same validation and admin
  checks as creating a grant) instead of revoke-and-re-grant to
  change a folder, domain, or access level. The employee and tool
  of a grant stay fixed.

### Fixed
- Sidebar badge counts (companies/projects/tasks/employees) now
  refresh immediately after a create/delete in the same page, on
  sync events, and on a slow interval; creating an employee left
  the Employees badge stale until navigation (real-use sweep
  2026-12-29 10:54, frontend).
- A failed employee delete's error banner no longer survives a
  later successful delete on the same page (real-use sweep
  2026-12-29 10:54, frontend).
- Known backend errors (duplicate company name, employee with
  history cannot be deleted, private provider URL needs the
  instance admin, over-long text) now show in the UI language
  instead of raw English/pydantic text, and the company name and
  description fields cap input at the API limits (255/5,000)
  (real-use sweep 2026-12-29 10:54, frontend).
- The tool-grant/MCP modal form labels no longer sit tight
  against the field above; modal form groups keep their spacing
  inside the tools section (real-use sweep 2026-12-29 10:54,
  frontend).
- Editing the URL hash (or Back/Forward) after a failed sign-in no
  longer lands a signed-out visitor in the app shell with
  "Not authenticated" sections: signed out always shows the login
  page, whatever the hash or history entry says (real-use sweep
  2026-12-29 09:54, frontend).
- Board column count badges (and HR/proposal status badges) now use
  light text on their dark backgrounds; the inherited ink made the
  numbers unreadable (real-use sweep 2026-12-29 09:54, frontend).
- Printing a page no longer prints the whole app chrome (sidebar,
  search, presence strip, buttons, toasts): a print stylesheet
  prints only the page content, full width on white (real-use
  sweep 2026-12-29 09:54, frontend).
- Visual memory rejects a non-image file when it is picked, with a
  message in the UI language, instead of showing a broken preview
  and failing only at save with a raw backend message (real-use
  sweep 2026-12-29 09:54, frontend).
- Unbounded create fields now carry the same caps as the rest of
  the API: a company description is at most 5,000 characters on
  create too (a 200,000-character description was stored, then
  rejected by the update endpoint), provider name/base URL/secret
  are capped at 255/2,000/8,192 characters (10,000/10,000/100,000
  were accepted), and a task's estimated cost is bounded at
  $1,000,000,000 like every budget and cap field (1e308 was
  accepted) (real-use sweep 2026-12-29 09:54).
- More unbounded fields capped the same way (real-use sweep
  2026-12-29 10:54): MCP server command/args/url/secret (a
  200,000-character command and 5,000 args were stored), schedule
  task templates (a 200,000-character template prompt was stored and
  would become a task bypassing the prompt cap), simulation options,
  push-subscription keys, tool-grant constraint lists (5,000 folders
  stored), agent-action payloads and decision notes, office-layout
  item names/colors and the layout string itself, tool-execute
  arguments, and the memory search query (the
  GET form accepted 8,000 characters; POST already capped it at 500).
- Concurrent identical deletes are exactly-once: deleting the same
  provider, department, project, memory, or schedule from eight
  simultaneous requests returned eight successes; now one succeeds
  and the rest get "not found", like a sequential second delete
  (real-use sweep 2026-12-29 10:54).
- Reloading while the server is briefly unreachable (offline, 429,
  5xx) no longer destroys a remembered login: only an actual
  session rejection (400/401/403) clears tokens now, and the app
  shows a "could not reach the server" retry card that recovers the
  same session instead of the login form (real-use sweep
  2026-12-29 08:54).
- Keyboard focus now stays inside open modal dialogs: Tab and
  Shift+Tab cycle within the topmost `aria-modal` dialog instead of
  escaping into the page behind it (real-use sweep 2026-12-29
  08:54).
- The tool-grant form no longer shows a raw "Constraints (JSON)"
  field before a tool is chosen; it appears only for tools that
  actually use it, while filesystem/web tools keep the plain
  restricted/full choice (real-use sweep 2026-12-29 08:54).
- Long unbreakable employee/department names no longer widen whole
  pages on phones: dashboard, tasks, departments and Meetings &
  growth overflowed a 390px viewport (up to 1170px wide) because the
  single-column section grid sized to the widest child's min-content
  and activity/assignee/org-chart/meeting-participant text had no
  wrap rule. Sections now pin to the container and long names wrap
  in place (real-use sweep 2026-12-29 07:54).
- The office side panel now uses singular count wording for one
  furniture piece / one desk ("1 furniture piece in the room",
  "1 desk") instead of the plural forms (real-use sweep
  2026-12-29 06:54).
- Employee model ids are now validated like other names: at most 255
  characters and no control/bidi-override characters (a 10,000-char
  or NUL-containing model id was previously accepted and stored).
  Action-permission maps are capped at 32 entries and duplicate
  memory scopes are de-duplicated (real-use sweep 2026-12-29 06:54).
- The restricted tool-grant badge now joins its folders/domains with
  the current language's comma; it previously used a hardcoded Arabic
  comma, so the English UI showed "Restricted: /tmp، /tmp/other"
  (real-use sweep 2026-12-29 04:54).
- The dashboard no longer overflows horizontally on very narrow
  screens (320px): the overview grid's single column now shrinks
  below its panels' min-content instead of widening the page by 3px
  (real-use sweep 2026-12-29 01:54).
- Archiving or renaming a company at the same moment another
  request permanently deletes it now returns a clean "no longer
  exists" 404 instead of a 500 (real-use sweep 2026-12-29 02:54).
- Sandboxed `code.execute` code can no longer open credential
  files (`.env`, SSH keys, …), the app's secret/data directories,
  or the application database — the same always-blocked policy
  the filesystem tools enforce — and cannot start child processes
  to escape that check. (Still process isolation, not a
  container; granting `code.execute` remains instance-admin-only.)
- Sandboxed `code.execute` code can no longer reach the internal
  network or load native code: it previously fetched the app's own
  loopback API over a raw socket (which `web.fetch` blocks even
  with full permission) and read credential files through
  `ctypes` libc calls, past the file check above. Connections to
  loopback/private/link-local addresses, Unix sockets,
  non-loopback binds, and `ctypes` library/symbol loading are now
  refused; public network and ordinary Python (including local
  loopback test servers) keep working (real-use sweep
  2026-12-29 08:54).
- Provider base URLs and MCP server URLs containing control
  characters (null byte, tab, newline) are now rejected instead of
  being stored; URL parsers silently strip some of those
  characters, so the stored URL could be read as a different
  address downstream. An MCP stdio command/argument containing a
  null byte is likewise rejected instead of stored un-runnable.
- The employee form's provider dropdown now lists only providers
  that can actually be saved in the selected company (owned by the
  company owner, via `GET /providers?company_id=…`, admin+ only).
  In a company owned by someone else it previously offered the
  caller's own providers, which then failed save with 403, while
  the company owner's usable providers never appeared.
- The Skills section form labels (new skill, import, and the
  per-employee MCP link form) are now associated with their fields
  (`htmlFor`/`id`), so screen readers announce them and clicking a
  label focuses its field; previously they were unassociated
  siblings (real-use sweep 2026-12-29 00:54).
- Label/value pairs that rendered stuck together ("Created:Dec 28",
  "Role:…", "Status:…", grant/MCP limits, command, args and URL)
  now have a space after the colon.
- Moving a board card at the same moment another request deletes it
  (or any update racing a delete of the same row) now returns a
  clean "no longer exists" 404 instead of a 500.
- A filesystem tool-grant folder containing an embedded null byte is
  now rejected with a clear validation error on create and edit,
  instead of returning a 500.
- The update-vs-delete race fix above now also covers the variant
  where the delete lands after the update commits but before the
  response is built (post-commit refresh of a deleted row), which
  still returned a 500 for board cards and any other resource.
- The tool-grant revoke button now says "Revoke grant" instead of
  "Cancel" (the same word as the grant form's close button), so it
  is clear the button deletes the grant after confirmation.
- A Web Push subscribe endpoint with embedded credentials
  (`https://user:pass@host/…`) is now rejected instead of being
  stored and echoed back in API responses.
- The Tools dialogs (grant tool, add MCP server, discovered MCP
  tools) now close with the Escape key, like the other sections'
  dialogs, instead of staying open.
- The English department-delete confirmation reads as a proper
  sentence ("Are you sure you want to delete the department …?
  This action cannot be undone.").
- Deleting an employee whose only links were configuration (a tool
  grant, a skill assignment, a board-card assignment, or being
  someone's manager) no longer fails with a misleading "has tasks,
  chats or other history" conflict; those references are cleared
  with the deletion, while real history still blocks it.
- Editing the URL hash in the same tab now switches to that section
  (previously only a reload or sidebar click changed sections).
- Removed `will-change: transform` from the page-transition wrapper:
  it permanently made the wrapper a containing block, so
  `position: fixed` modal overlays inside sections were clipped to
  the section box instead of covering the viewport.
- The task plan-preview dialog now closes with the Escape key, like
  the other modals.
- Board move buttons now appear only on manual cards; task-generated
  cards no longer offer moves that returned a 404.
- Sidebar company name updates immediately after a rename, without a
  reload.
- The notifications panel closes when navigating to another section.
- Meeting participant checkbox labels render inline again instead of
  stacking.
- Wizard completion toasts now name what was created (company /
  provider) instead of a generic "Implemented".
- Skills-store search no longer hangs on "Scanning GitHub…": it times
  out after 60s with a localized error and a Retry button.
- Provider/MCP `has_secret` is now true only when the secret is
  actually retrievable, so an imported provider (secrets are never
  exported) correctly reports no secret.
- Approving a task no longer blocks the request while the resumed
  task runs; it resumes in the background and returns immediately.
- Approvals keyboard hints (A/R) are no longer clipped by the global
  `.kbd` margin rule.
- Approval cards now show the related task title.
- Admin-board approval approve/reject actions work end to end.
- Skills-store search survives GitHub rate limits: cached results are
  served stale instead of erroring, and a cold rate limit returns a
  friendly error.
- Concurrent office-layout saves are now atomic: exactly one save wins
  per layout version and the rest get a clean conflict instead of
  silently overwriting each other; simultaneous desk assignments no
  longer lose employees.
- The presence strip refreshes after employees are created in the same
  session instead of staying on "No employees yet" until reload.
- Validation messages say what is actually wrong: a negative budget
  and an invalid registration email no longer claim required fields
  are missing.
- The admin-board approve button reads "Approve" in English (was
  "Adopt"), and modal headers/footers can no longer squeeze or clip
  the modal body.
- Concurrent approve/reject decisions now have exactly one winner:
  approval, proposal, and hiring decisions claim the pending row
  atomically, so a rejected task can no longer run anyway and an
  approved action can no longer execute twice.

- Duplicate names are blocked with a clear message instead of silently
  creating indistinguishable twins: companies, departments, employees
  and providers (create and rename).
- Specific backend error details (e.g. "Invalid invite code") are
  shown instead of a vague fallback; only generic "Failed to …"
  strings are hidden.
- Back after a manual hash edit lands on the previous section (no
  duplicate history entry), sidebar badges clear when the selected
  company is deleted, and a dismissed daily-report prompt cannot
  resurrect from an in-flight fetch.

- Chat no longer overflows phone screens when a thread preview is a
  long unbreakable string.
- Concurrent meeting runs now have exactly one winner: the run is
  claimed atomically, so a double-click or second tab can no longer
  call every participant's provider twice and overwrite the
  transcript. Intervening or approving actions mid-run conflicts
  cleanly instead of racing the run.
- Company, department, employee and provider names reject control
  and bidirectional-override characters (which rendered spoofed in
  lists and exports); Arabic and emoji names remain valid.
- A completed task's result (and error) text now wraps inside its
  card; previously the unwrapped `<pre>` widened the whole Tasks page
  past every viewport once a real result existed.
- Labels scrolled to the edge of the tall employee modal are no
  longer half-clipped under its sticky header/footer
  (scroll-padding on the modal body).
- The control/bidi-character name guard now covers every entry
  point, not just companies/departments/employees/providers: the
  retail-COD template could create a company with a spoofed name,
  hiring approval turned a bidi proposed name into an employee, and
  project/MCP/schedule/skill names plus task, meeting, memory,
  hiring, simulation, board-card and directive titles accepted
  control characters. Internal creation paths (approved actions,
  skill imports) get the same guard; Arabic and emoji stay valid.
- The Getting Started wizard now asks for the model ID next to the
  provider and attaches it to the CEO it creates; previously the CEO
  had a provider but no model, so chat and tasks answered "no
  provider is connected" until the employee was edited by hand.
- The add-card dialog no longer reuses one element id for its heading
  and title input (the label pointed at the heading), and the English
  placeholder reads "Card title" instead of "Card address".
- A negative-budget validation error no longer offers a Retry button
  that only reloads the page data.
- The dashboard subtitle uses singular/plural correctly ("1 AI
  employee across 0 departments", not "1 AI employees").
- Refresh-token rotation is now claimed atomically: concurrent
  refreshes with the same token previously all succeeded, each
  minting a fresh session and defeating reuse/theft detection.
  Exactly one wins now; a loser within a short grace window gets a
  plain 401 without killing the winner's session, and reuse after
  the grace window still revokes every session.
- Provider URLs for non-admins now reject public hostnames that
  resolve to loopback/LAN addresses (e.g. 127.0.0.1.nip.io), at
  create, edit and probe time; previously only literal IPs were
  checked, so the server could be pointed at a local service with
  the stored API key. The instance admin keeps local providers.
- Employee drawer memory scopes and the senior rank no longer show
  Arabic in the English UI ("الشركة, Employee, المهمة"): their labels
  were missing from every locale catalog. The i18n audit now checks
  backend-label mappings too.
- A toast naming something with a long unbreakable name (e.g. a
  company) no longer spills its text outside the toast box.
- Provider and memory validation errors no longer offer a Retry
  button that only reloads the list and leaves the invalid form
  untouched (same fix the budget form got).

- Schedule "Run now" is claimed atomically with a short dedupe
  window: concurrent calls (double-click, retry storm) previously
  created one draft task each; now exactly one wins and the rest
  get a clean conflict, while a deliberate repeat after the window
  still works.
- Pairing-token redemption is rate-limited per source IP after
  repeated wrong codes; it previously accepted unlimited guesses
  against an endpoint that issues auth tokens.
- Budget and per-task cap fields reject absurd values (over
  1,000,000,000 USD) instead of accepting e.g. 1e15.
- Backup/export zips no longer contain SQLite `-wal`/`-shm`
  sidecar files next to the database snapshot (they were recreated
  in the staging area when the snapshot was read back for the
  manifest, and a stale `-wal` could resurrect rows on restore).
- A temporary instance launched from a source checkout with its
  database elsewhere no longer overwrites the checkout's
  `data/nexus-data.json` snapshot with throwaway data.
- Task, chat and meeting provider calls re-check the provider URL
  at call time for non-admin owners: a legacy provider row (or DNS
  that changed since creation) pointing at a loopback/LAN address
  is no longer called with the stored API key. The instance admin
  keeps local providers.
- Clearing the provider in the employee form now clears its model
  too: previously the hidden model field still submitted, creating
  an orphan model the drawer showed as connected while plan preview
  said "Model: Unknown" and the task could not run. The drawer also
  no longer shows a model for employees with no provider.
- Explore models now updates the provider card's status: a
  successful probe marks it Active (persisted), a failed one Error,
  instead of the card saying "Not tested yet" directly above the
  model list it just fetched.
- When every company is archived, the Companies page now says there
  are no active companies and points at the Show archived button,
  instead of claiming there are no companies at all.
- Concurrent meeting "approve actions" calls now create exactly one
  set of tasks: the approval is claimed atomically, so a
  double-click or second tab no longer duplicates every action
  item as a task; losers return the winner's task ids.
- Names made only of invisible characters (zero-width space,
  word joiner, BOM…) are rejected instead of creating blank,
  indistinguishable rows; Arabic and emoji names stay valid.
- Provider responses are size-capped: a broken or hostile endpoint
  returning megabytes of completion text no longer has it stored
  verbatim as a task result or chat message and re-served on
  every list call.
- An invalid onboarding status is rejected consistently, including
  for accounts that already finished Getting Started.
- The Updates page no longer claims "You are on the latest version"
  when the update check itself failed (offline, GitHub rate-limited,
  or disabled): it now says the check could not be done. Non-admin
  accounts, for whom the check is unavailable, see the same honest
  wording instead of "Current version: …" forever.
- The office employee-detail panel's icon-only close button now has
  an accessible name, and the MCP server form's arguments field is
  labeled "Arguments" in English (was "Transactions").
- Double-clicking Add in the board add-card dialog no longer creates
  two identical cards: the button disables while the request is in
  flight (the dialog stays open until it lands).
- Presence-strip avatar initials are no longer squeezed/clipped by
  the avatar-stack overlap.
- Full filesystem tool permission no longer reads credential files
  the blocklist missed (`credentials.json`, `.npmrc`, `.netrc`,
  `.pypirc`, `.git-credentials`, `app-secret.txt`, `passwords.json`);
  `~/.kube` and `~/.docker` joined the sensitive directories.
  Innocent lookalikes (`secretary-notes.txt`) stay readable.
- Concurrent duplicate tool-grant creates no longer insert twin
  rows and 500 every later create/execute for that employee+tool:
  a unique index (created at startup on old databases too, alembic
  20261228_0018) makes the race loser a clean 422, and pre-existing
  duplicates are tolerated (earliest grant wins) instead of
  crashing tool execution.
- Restricted web grant domains pasted as URLs
  (`https://example.com/x`, `*.example.com`, `example.com:443`) are
  normalized to the bare domain instead of being stored raw and
  silently never matching; garbage domains are rejected.
- Restricted filesystem grant folders must be absolute paths; a
  relative folder no longer silently resolves against the server's
  working directory.

- The sidebar Projects badge now counts unlinked projects too: it
  previously fetched only the selected company's projects, so an
  active project with no company showed a badge of 0.
- The Updates page no longer says "You are on the latest version"
  when the installed build is actually newer than the latest
  published release; it now says so plainly.
- Meeting cards get a wide column, so minutes and action items are
  no longer squeezed into the shared 280px card grid.
- Tall create/edit modals (employee form) fade at the bottom edge
  of their scroll area instead of hard-clipping the next field's
  label in half at the initial scroll position.

- Tool-grant cards no longer overflow a phone screen: a long
  restricted folders/domains badge wraps instead of forcing the
  whole Tools page 512px wide on a 390px phone.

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
