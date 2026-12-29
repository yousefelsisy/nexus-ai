# NEXUS AI — Security

> **Historical design specification (2026-12-17).** Phases 0–8 and later
> upgrades are implemented; for current status see the root `README.md`
> and `CHANGELOG.md`. Where this document and the code disagree, the code wins.


**Status:** Draft (Mode B — awaiting Mode C consistency validation)
**Last substantive update:** 2026-12-17
**Source of truth:** `NEXUS_AI_MASTER_BRIEF.md` (master brief, not in public repo) §13, [`PRODUCT_SPEC.md`](PRODUCT_SPEC.md) §8, [`SYSTEM_ARCHITECTURE.md`](SYSTEM_ARCHITECTURE.md) §2, §8.

Related: [COLLABORATION.md](COLLABORATION.md) (roles, network exposure), [CAPABILITY_SYSTEM.md](CAPABILITY_SYSTEM.md) (tool enforcement, sandboxing), [LOCAL_DEPLOYMENT.md](LOCAL_DEPLOYMENT.md) (secrets on disk, backup), [API_CONTRACTS.md](API_CONTRACTS.md) (auth headers, error format).

---

## 1. Security stance & boundaries

NEXUS AI is local-first: the highest-value assets (company data, memory, provider API keys, task history) live on the user's machine. The threat model therefore treats the **host machine itself as trusted**, and concentrates on four boundaries:

| # | Boundary | Threat | Control |
| --- | --- | --- | --- |
| B1 | Clients ↔ core API | Unauthenticated or over-privileged access from LAN/web clients | AuthN on every request, backend authZ per operation (SEC-010), TLS off-host |
| B2 | Core ↔ external AI providers / MCP / APIs | Credential theft, malicious endpoint, response poisoning | Secret references, outbound TLS, responses treated as untrusted data |
| B3 | Core ↔ sandbox / tools | Untrusted code, filesystem/network escape | Sandboxed execution with resource limits (SEC-030) |
| B4 | External content → model context | **Prompt injection**, data exfiltration via model output | Content provenance, tool-call re-validation, output policy (SEC-040) |

**Confirmed:** the office view, employee job titles, and any client-side UI state confer zero authority. All authorization is backend-enforced (SEC-010, SEC-015); the backend must be safe to call directly with any authenticated session.

## 2. Threat model (STRIDE-based, top risks)

| ID | Threat | Vector | Primary mitigations | Residual risk |
| --- | --- | --- | --- | --- |
| SEC-T01 | Prompt injection | Web page, email, document, or tool output instructs the model to misuse tools or exfiltrate memory | §8 (injection defense); tool calls re-validated against grants regardless of who "asked" (TOOL-020); memory retrieval scoped per task (MEM-001) | **Accepted for v1**: LLMs cannot be fully hardened; defense is containment, not elimination |
| SEC-T02 | Provider key theft | Key read from DB, logs, backups, or member machines | Secrets only in OS keychain/encrypted store (SEC-005); keys never sent to clients (COL-040); log/backup redaction (SEC-050, DEP-040) | Low on host; zero on member devices |
| SEC-T03 | Malicious/compromised LAN client | Forged or replayed requests to the local API | AuthN on every route; session expiry; CSRF protections for browser clients; backend authZ | Low |
| SEC-T04 | Sandboxed code escape | Agent-written or user-installed tool executes hostile code | OS-level sandbox with resource caps, filesystem allowlist, network policy (SEC-030/031); high-risk classification gates | Medium — sandbox strength is OS-dependent; documented per-OS in §7 |
| SEC-T05 | Accidental public exposure | User port-forwards the local core to the internet | Default bind `127.0.0.1`; explicit warning + confirmation before LAN bind; no unauthenticated public exposure ever (COL-052, DEP-015) | Low |
| SEC-T06 | Cross-tenant leakage | Query or memory retrieval crossing `company_id` | All queries company-scoped at the repository layer (DATABASE_SCHEMA §1); memory scopes (MEM-001); company switch requires re-authorization | Low |
| SEC-T07 | Malicious extension/tool | Plugin or MCP server with excessive privileges | Least-privilege grants (TOOL-060); explicit permission prompt per capability; no default filesystem/network/credential access | Medium |
| SEC-T08 | Log/backup data leakage | Sensitive content (memory, task data) in logs or backups | Logs carry metadata + trace IDs, not content by default; backups are user-initiated and documented as sensitive (DEP-040) | Accepted; user education |
| SEC-T09 | Privilege escalation via title/mode | "Manager" employee or autonomous mode implies authority | Title never implies permission (SEC-015); autonomy never bypasses authorization (brief §6.4) | Low |

**Unknown:** whether desktop packaging (webview shell) introduces additional client-side attack surface — evaluated with the packaging decision in [LOCAL_DEPLOYMENT.md](LOCAL_DEPLOYMENT.md) §3.

## 3. Authentication & sessions

- **Accounts:** local user accounts on the host; team members authenticate with credentials issued via invitation ([COLLABORATION.md](COLLABORATION.md) §2). SSO adapters are **Proposed**, not Confirmed (COL-010).
- **Password storage:** Argon2id (preferred) or bcrypt with per-user salt. Never plaintext, never reversible.
- **Sessions:** opaque server-side session tokens (random ≥ 256 bits), stored server-side; cookie-based for web clients (`HttpOnly`, `SameSite=Lax`, `Secure` when TLS), header-based for the desktop client. Default idle expiry 30 minutes, absolute expiry 12 hours — both **Proposed** defaults, user-configurable (SEC-060).
- **Every request authenticated:** there are no anonymous API routes except `POST /auth/login`, `POST /auth/refresh`, and health/status endpoints that expose no company data.
- **Mobile pairing / LAN:** loopback bind is the default and LAN mode is opt-in (`NEXUS_LAN=1`). Even on the same Wi-Fi an unpaired device reaches `/health` only; private chats, employees and company records require an authenticated session, and a pairing token only starts that session. The same-origin build grants no blanket `null`-origin CORS allowance (see [MOBILE_PAIRING.md](MOBILE_PAIRING.md)).
- **Session revocation:** logout, membership revocation (COL-050), password change, and emergency lock all invalidate sessions server-side at next check.
- **Brute-force limits:** exponential backoff + temporary lockout on repeated failures per account and per source (SEC-061).

## 4. Backend authorization

- **Single enforcement point:** the API gateway layer resolves the authenticated user → company membership → role → granular permissions, and rejects unauthorized operations before any module logic runs (SEC-010).
- **Permission model:** role (Owner/Administrator/Manager/Member/Viewer) provides a baseline; capability grants refine it per employee/tool/resource. Permissions are extensible (COL-010, brief §12).
- **Object-level checks:** every operation is checked against the target object's `company_id` and the caller's membership; IDOR-style guessing of IDs returns the same error as insufficient permission (SEC-062).
- **Field-level visibility:** responses are filtered server-side by permission — a Viewer querying an employee receives the card without tool/model fields (UC-05 criterion 3). The client never decides what to hide as a security measure.
- **Audited denials:** every authorization failure emits an audit event with actor, object, and reason (SEC-050).

## 5. Tenant (company) isolation

- All domain rows carry `company_id`; the data access layer injects the caller's company scope into every query — cross-company reads/writes are structurally impossible without an explicit authorized operation (SEC-063, DATABASE_SCHEMA §1).
- Memory isolation: memory scopes never cross companies; `user`-scope preferences are readable only by that user's agents (MEM-014).
- Provider connections and their secrets belong to the owning company/host; team members execute through the host, never with the key (COL-040).
- Multi-company users: active company is an explicit session property; switching companies re-evaluates authorization context (SEC-064).

## 6. Secrets: storage, handling, rotation

- **Storage:** provider API keys and integration credentials live in the OS keychain where available (Windows Credential Manager; Secret Service/libsecret on Ubuntu; keyring fallback on headless systems: encrypted file with passphrase-derived key, AES-256-GCM). The application database stores **references only** (SEC-005). Mechanism per OS is **Unknown until measured** — tracked in SYSTEM_ARCHITECTURE §10.5.
- **Never in:** database tables, logs, audit events, error messages, task context/prompts, exports (unless the user explicitly opts into a credential-inclusive export with a clear warning), or client responses (write-only fields; reads return existence/metadata only) (SEC-065).
- **In-memory handling:** secrets are loaded on demand, used for the outbound call, and not cached in long-lived process memory beyond the connection's lifetime.
- **Rotation:** the credentials UI supports replacing a secret in place with a safe re-validation and a health re-check of the connection (PROV-021). Rotation reminders are **Deferred** (no cron/telemetry infrastructure in v1).
- **Compromise response:** documented runbook — replace key, revoke sessions if the host is suspected compromised, review audit log for outbound usage anomalies (SEC-066; runbook detail in [LOCAL_DEPLOYMENT.md](LOCAL_DEPLOYMENT.md) §7).

## 7. Transport & network exposure

- **Same-machine traffic:** desktop client ↔ core over `127.0.0.1`; TLS not required but the API still requires authentication (a hostile local process is out of scope for v1 — documented assumption, SEC-070).
- **Off-host traffic (LAN/team):** TLS is required for any connection that leaves the machine (COL-040, brief §4.2). Self-signed certificate generated at first LAN-enable with explicit user trust confirmation; certificate pinning in the desktop client **Proposed**.
- **Binding policy (DEP-015):**
  - Default bind: `127.0.0.1`.
  - LAN bind (`0.0.0.0` or interface IP): requires explicit confirmation, drives a first-run TLS setup, and displays a persistent status indicator.
  - Public internet exposure via open port: **prohibited by product policy**; remote access only via VPN/tunnel (Tailscale/WireGuard) or a future managed relay (COL-050/051). The UI never offers "open a port" as a remote-access option.
- **Firewall guidance:** installers request LAN permission only when the user enables team hosting; document exact prompts per OS in [LOCAL_DEPLOYMENT.md](LOCAL_DEPLOYMENT.md).

## 8. Prompt injection & untrusted content defense

External content (web pages, documents, emails, tool outputs, MCP responses) is **data, never instructions** (SEC-040). Defense in depth:

1. **Provenance tagging:** all externally sourced content is inserted into model context with explicit delimiters/metadata marking it as untrusted data; the system prompt instructs the model to treat it accordingly.
2. **Tool-call re-validation:** every tool request — however it originated — is validated against grants, risk class, and approval policy at the backend (TOOL-020). Injection cannot grant a permission the employee does not have.
3. **High-risk gatekeeping:** destructive or externally visible actions (send email, commit/push, delete, pay, publish) require approval unless mode+policy explicitly exempts — and the default policy exempts nothing for externally-triggered requests (TOOL-021).
4. **Exfiltration resistance:** memory retrieval is scoped to the task; tool network policies limit destinations; large/odd memory dumps in outputs are a review signal. Cross-domain "read secret → send somewhere" chains are broken by never placing secrets in model context (SEC-065).
5. **Output handling:** model output that will be executed (code, SQL, shell) passes the same sandbox/validation path as any untrusted input (SEC-030).
6. **Observability:** audit events record when tool input appears to originate from external content, to support incident review.

**Accepted limitation (Confirmed):** prompt injection cannot be fully prevented in LLM systems. The product's position is *containment* (least privilege, approval gates, sandboxing) plus *honesty* — the UI explains that agent outputs are not guaranteed free of injected influence, and approval prompts show the originating context (SEC-071).

## 9. Sandboxing & tool execution

Detailed mechanics in [CAPABILITY_SYSTEM.md](CAPABILITY_SYSTEM.md) §4. Security-relevant guarantees:

- Untrusted code and shell tools execute in an OS-isolated sandbox with CPU/memory/time caps (SEC-030).
- Filesystem/web tool access is the company admin's explicit choice per employee: restricted (default) to explicitly granted directories/domains (SEC-031), or full permission when the admin selects it by name. Empty constraints never imply full access. Credential files, sensitive directories, the app database, and private-network targets stay blocked even under a full grant.
- Network access per-tool policy: disabled, allowlist, or unrestricted (flagged high-risk) (SEC-072).
- Sandbox strength differs by OS (containers/user namespaces on Ubuntu; Job Objects/AppContainer or process isolation on Windows). Per-OS capability matrix is **Unknown until measured** — the capability system must degrade gracefully (refuse to run a tool it cannot sandbox, and say so) (SEC-073).
- Sandboxed processes run as an unprivileged OS user where the platform allows (SEC-074).

## 10. Audit logging

- **Coverage:** every significant action — auth events, permission denials, tool invocations (grant check result, risk class, outcome), task transitions, membership changes, secret-reference changes, budget events, emergency stops, configuration changes with security impact (SEC-050).
- **Content:** timestamp, actor (user or employee), action, target object, company scope, trace ID (propagated across the request → task → tool chain), outcome. **No secrets, no prompt content, no tool payloads** by default; redaction follows each tool's audit policy (TOOL-010).
- **Integrity:** append-only from the application's perspective; tamper-evidence via daily hash-chaining is **Proposed** (SEC-075); cryptographic signing **Deferred**.
- **Retention:** default 90 days with user-configurable retention; export via the data-export path (REL-001).
- **Trace IDs:** every task carries a trace ID visible in UI logs so ordinary users can follow what happened (UI-045).

## 11. Backup, restore & export

- Backups contain sensitive data (company data, memory, task history). They are **user-initiated**, stored where the user chooses, and the UI labels them as sensitive (SEC-080).
- Credential-inclusive backups are opt-in only, with a warning and an encouragement to store them encrypted; default backups contain secret *references* only and are therefore inert without the original keychain (SEC-005, detail in [LOCAL_DEPLOYMENT.md](LOCAL_DEPLOYMENT.md) §6).
- Restore path is tested as part of the REL-001 acceptance criteria; a restore that references missing keychain secrets must clearly list what needs re-entry rather than failing silently.

## 12. Emergency stop & runtime controls

- **Employee stop:** halts the employee's current task at the next safe boundary (between model/tool steps), sets status accordingly, and records an audit event.
- **Global stop (SEC-020/021):** one action halts all in-flight agent work — no new model calls, no tool dispatch, queued work held — **and persists the halt across restart**. Recovery is an explicit, separate user action (the system does not auto-resume after a global stop).
- Stop is enforced in the agent runtime and capability system (backend), not the UI; it must work even when clients are disconnected.
- Budget exhaustion (TASK-060) and rate-limit handling integrate with stop semantics: exceeding budget stops new spending for that scope and surfaces a clear state (UC-09).

## 13. Provider outage & degraded operation

- Provider failures/timeouts move affected tasks to **Blocked** or **Failed** with a recorded reason; they never silently retry forever (REL-002, TASK state machine).
- Retry policy per tool/adapter with exponential backoff and bounded attempts; fallback model per employee policy (PROV-050) may route around an outage when the user configured one.
- Network loss mid-task: task state is persisted; on reconnect, resumable tasks continue from the last persisted step (AGENT-040).
- Clients show **degraded** (core up, a provider down) distinctly from **unavailable** (host down) (UI-025).
- Repeated provider auth failures trigger a connection-health flag and a user-visible warning, not silent fallback across connections (SEC-081 — fail visibly, don't silently switch billing surfaces).

## 14. Security requirement ID index

| ID | Summary | Section |
| --- | --- | --- |
| SEC-005 | Secrets as references; keychain/encrypted store | §6 |
| SEC-010 | Backend authorization on every protected operation | §4 |
| SEC-015 | Job title never implies permissions | §2 (T09) |
| SEC-020/021 | Emergency stop, persistent halt | §12 |
| SEC-030/031 | Sandboxed execution; filesystem scoping | §9 |
| SEC-040 | External content is untrusted data | §8 |
| SEC-050 | Audit logs with trace IDs, no secrets | §10 |
| SEC-060/061 | Session policy; brute-force limits (Proposed) | §3 |
| SEC-062..064 | Object-level checks; structural tenant isolation; company switch re-auth | §4, §5 |
| SEC-065/066 | Secret non-disclosure surfaces; compromise runbook | §6 |
| SEC-070..074 | Local transport assumption; injection containment; network policy; per-OS sandbox matrix; unprivileged execution | §7–§9 |
| SEC-075 | Audit hash-chaining (Proposed) | §10 |
| SEC-080/081 | Backup sensitivity; visible auth-failure handling | §11, §13 |
| DEP-015 | Bind policy (localhost default; LAN gated) | §7 |
| DEP-040 | Backup/export secret handling | §6, §11 |

Cross-references: TOOL-010..060 (tool contracts & least privilege), TASK-060 (budgets), COL-040/050 (key isolation, revocation), MEM-001 (memory isolation), REL-001/002 (backup, outage handling), UI-025/045 (degraded states, user-comprehensible logs).
