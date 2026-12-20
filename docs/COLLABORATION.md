# NEXUS AI — Collaboration, Accounts & Connectivity

> **Historical design specification (2026-12-17).** Phases 0–8 and later
> upgrades are implemented; for current status see the root `README.md`
> and `CHANGELOG.md`. Where this document and the code disagree, the code wins.


**Status:** Draft (Mode B — awaiting Mode C consistency validation)  
**Last substantive update:** 2026-12-17  
**Source of truth:** `NEXUS_AI_MASTER_BRIEF.md` (master brief, not in public repo), [`PRODUCT_SPEC.md`](PRODUCT_SPEC.md), [`SYSTEM_ARCHITECTURE.md`](SYSTEM_ARCHITECTURE.md).

---

## 1. Overview & Core Philosophy

NEXUS AI supports both individual users and collaborative teams. While the core application runs locally on a host machine, authorized team members can connect to a shared company instance to collaborate on projects, review agent work, and manage company resources.

### Key Architectural Invariants
- **Backend Authorization Enforcement:** Hiding UI elements is never considered security. All protected operations are validated at the backend API layer based on user roles and permissions (`COL-001`).
- **Provider Key Non-Sharing:** Provider API keys are held securely by the host or server admin and are **never** exposed to ordinary team members. Agents execute API calls server-side through the host connection (`COL-002`).
- **Honest Host Availability:** If the host computer is shut down, disconnected, or loses power, hosted company services are offline until the host reconnects (`COL-003`).
- **No Unauthenticated Public Exposure:** Exposing the local core directly to the public internet without authentication is strictly prohibited (`COL-004`).

---

## 2. Accounts, Invitations & Membership Lifecycle

### 2.1 User Accounts & Authentication
- Users authenticate via local credentials, secure session tokens, or configured single sign-on (SSO) adapters (`COL-010`).
- A single user account can belong to multiple companies with different roles in each company (`COL-011`).

### 2.2 Invitation Lifecycle
1. **Invite Generation:** Company Owner or Administrator generates an invitation link or token with an expiration time (`COL-020`).
2. **Acceptance:** Invited user registers or signs in and links their account to the company (`COL-021`).
3. **Revocation:** Admins can revoke pending or active memberships instantly (`COL-022`).

---

## 3. Roles & Granular Permissions

### 3.1 Standard Roles (Confirmed)
- **Owner:** Full administrative control, billing, provider connection management, company deletion, and role assignment (`COL-030`).
- **Administrator:** Company configuration, department management, user membership management, and agent creation (`COL-031`).
- **Manager:** Department oversight, task assignment, employee management, and memory review within assigned departments (`COL-032`).
- **Member:** Can view assigned tasks, interact with specific agents, submit work, and participate in projects (`COL-033`).
- **Viewer:** Read-only access to company dashboards, office views, and public task reports (`COL-034`).

> **Crucial Invariant:** Job titles (e.g. "Manager") never imply system permissions (SEC-015). Permissions are explicitly granted through access roles and capability grants.

---

## 4. Host/Client Connectivity & Network Access

### 4.1 Local Area Network (LAN) Access
- When operating on a trusted local network, team member clients connect to the host computer's local IP and port over TLS (`COL-040`).
- Mutual authentication ensures only invited company members can establish a session (`COL-041`).

### 4.2 Secure Remote Access Options & Trade-Offs
For teams collaborating across different networks, secure remote connectivity requires explicit configuration:
- **Option A: Private VPN / Tunnel (Recommended for Pro Users):** Tailscale, WireGuard, or Cloudflare Tunnels establish encrypted, authenticated tunnels without exposing raw ports to the public internet (`COL-050`).
- **Option B: Managed Relay (Deferred / Proposed):** An optional encrypted relay service forwarding traffic between remote clients and the local host without manual network configuration (`COL-051`).
- **Prohibited Approach:** Direct port forwarding (`0.0.0.0:8000`) without authentication or encryption is a critical security violation (`COL-052`).

### 4.3 Host Downtime Handling
- Because NEXUS AI is local-first, if the host machine goes offline:
  - Active background agent tasks are paused or safely aborted by the dying process heartbeat (`COL-060`).
  - Remote and LAN clients receive a clear "Host Offline / Reconnecting..." banner (`COL-061`).
  - Data remains safely persisted on the host SQLite database, ready to resume when the host restarts (`COL-062`).

---

## 5. Provider Key Non-Sharing Security Policy

- **Centralized Credentials:** Provider API keys (Anthropic, OpenAI, local gateways, etc.) are stored in encrypted host storage (`COL-070`).
- **Delegated Execution:** When an employee utilizes an LLM provider, the request is executed by the host backend using the secure credential. Team members trigger agent work without ever viewing or exporting the underlying API keys (`COL-071`).
- **Audit Logging:** Every model invocation is logged with the user ID, employee ID, and token usage count for accounting and security oversight (`COL-072`).

---

## Summary of Key Requirement IDs
- `COL-001` through `COL-004`: Core collaboration invariants.
- `COL-010` through `COL-011`: Accounts and multi-company membership.
- `COL-020` through `COL-022`: Invitation lifecycle.
- `COL-030` through `COL-034`: Roles (Owner, Admin, Manager, Member, Viewer).
- `COL-040` through `COL-041`: LAN connectivity and TLS.
- `COL-050` through `COL-052`: Secure remote access options and prohibitions.
- `COL-060` through `COL-062`: Host downtime and reconnection behavior.
- `COL-070` through `COL-072`: Provider key non-sharing and audit logging.

---

## Implementation Note (Phase 6, 2026-12-18)

Implemented: company memberships (owner/admin/member/viewer), hashed single-use
invite codes with expiry/revocation, backend role enforcement on all
company-scoped resources, membership audit events, Arabic RTL team UI (الفريق),
connection-status indicator for host downtime. LAN hosting is opt-in:
`make dev-lan` (or `LAN_MODE=true HOST=0.0.0.0`); default bind stays
`127.0.0.1`. Firewall: allow ports 8000/5173 only on the private/LAN profile,
never forward them from the router to the internet; remote access via VPN
(e.g. Tailscale) only. mDNS discovery and operational-transform layout merging
are not implemented; layout conflicts use the Phase 5 optimistic-lock version
(409 on stale write). TLS on LAN remains future work - use only on trusted
networks.
