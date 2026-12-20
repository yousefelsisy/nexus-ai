# NEXUS AI — Capability & Tool System

> **Historical design specification (2026-12-17).** Phases 0–8 and later
> upgrades are implemented; for current status see the root `README.md`
> and `CHANGELOG.md`. Where this document and the code disagree, the code wins.


**Status:** Draft (Mode B — awaiting Mode C consistency validation)  
**Last substantive update:** 2026-12-17  
**Source of truth:** `NEXUS_AI_MASTER_BRIEF.md` (master brief, not in public repo), [`PRODUCT_SPEC.md`](PRODUCT_SPEC.md), [`SYSTEM_ARCHITECTURE.md`](SYSTEM_ARCHITECTURE.md).

---

## 1. Tool Contracts

Every tool in NEXUS AI is defined by a formal contract ensuring deterministic validation, sandboxing, and auditing:
- **Stable ID & Version:** Unique identifier (e.g., `filesystem_read`, `git_commit`, `mcp_sql_query`) and semantic version.
- **Name & Description:** Human-readable metadata exposed to the model.
- **Input & Output Schemas:** JSON Schema definitions validated strictly by the backend before execution.
- **Execution Adapter:** The backend runner executing the tool logic.
- **Permissions & Scopes:** Required capability grants.
- **Risk Classification:** `low`, `medium`, `high` (determining approval requirements).
- **Timeouts & Rate Limits:** Execution bounds to prevent hanging processes.
- **Audit Policy:** Redaction rules ensuring secrets are never logged.

---

## 2. Extension Mechanisms

The capability system supports multiple extension channels:
1. **Built-in Native Tools:** Core filesystem, git, and database utilities shipped with the core runtime.
2. **Model Context Protocol (MCP) Servers:** Standardized tool discovery and execution via MCP transport protocols.
3. **Custom API Connectors:** User-configured HTTP/REST integrations.
4. **Plugin Packages:** Extensible Python/TypeScript tool bundles, subject to strict backend validation.
5. **User-Created Tools:** Custom scripts created by users or agents, gated by a mandatory review and permission policy (TOOL-030).

---

## 3. Permission Enforcement & Least Privilege

- **Backend Enforcement:** Tool permissions are checked and enforced by the backend on *every* invocation. Hiding UI elements is never relied upon for security (SEC-010).
- **Role Decoupling:** Job titles grant zero privileges. An employee can only invoke tools explicitly listed in their `tool_grants`.
- **Untrusted Data Handling:** External content (web pages, tool outputs, documents) is treated as untrusted data (`SEC-040`). It can never override system instructions or escalate permissions.

```mermaid
flowchart LR
    A[Agent requests tool call] --> B[Backend Validation]
    B --> C{Tool granted to employee?}
    C -- no --> D[Reject + Audit Event]
    C -- yes --> E{Risk Class / Autonomy requires approval?}
    E -- yes --> F[Pause: Waiting for Approval]
    F --> G[Human Approves]
    E -- no --> H[Execute in Sandbox]
    G --> H
    H --> I[Sanitize Output & Log Audit Event]
    I --> J[Return to Agent]
```

---

## 4. Sandboxing & Resource Isolation

- **Isolated Execution:** Untrusted code execution and shell operations run inside sandboxed environments with strict resource limits (CPU, memory, timeout).
- **Filesystem Scoping:** File operations are restricted to explicitly granted directories within the company workspace.
- **Network Restrictions:** Network access is governed by policy (whitelisted domains or disabled).
- **Secret Redaction:** Credentials and secrets are withheld from prompts and redacted from tool execution logs (SEC-005).

---

## 5. Risk Classification

| Risk Class | Characteristics | Approval Behavior | Examples |
|---|---|---|---|
| **Low** | Read-only, non-destructive, local inspection | Auto-approved in all modes | Read file, search documentation, query database read-only |
| **Medium** | Workspace modification, local code changes, scoped internal actions | Auto-approved in autonomous/semi-autonomous; approval in manual | Edit file in workspace, run unit tests |
| **High** | External communication, production deployment, destructive changes, credential handling | Requires human approval unless autonomy policy explicitly exempts | Git push to remote, sending external email, dropping tables, executing arbitrary shell commands |
