# Open Questions (`docs/OPEN_QUESTIONS.md`)

> **Historical design specification (2026-12-17).** Phases 0–8 and later
> upgrades are implemented; for current status see the root `README.md`
> and `CHANGELOG.md`. Where this document and the code disagree, the code wins.


- **Status:** Reviewed
- **Date of Last Update:** 2026-12-18
- **Document Role:** Living register of unresolved product and technical decisions. Each item records impact, who must decide, and a recommended next action. Items marked **USER** genuinely require the product owner's input; items marked **TECH** can be resolved through investigation and documentation without user preference.

---

## Summary Table

| ID | Question | Type | Impact | Status |
|---|---|---|---|---|
| OQ-01 | Desktop shell technology | USER | High | **Confirmed** (ADR-013: Electron now, Tauri path kept) |
| OQ-02 | First release scope: web-first vs desktop-first | USER | High | **Confirmed** |
| OQ-03 | UI language priority (Arabic / English) | USER | Medium | **Confirmed** |
| OQ-04 | Remote access approach | USER | High | **Confirmed** |
| OQ-05 | Pricing / licensing model | USER | Medium | Deferred |
| OQ-06 | Tech stack confirmation (FastAPI + React) | USER | High | **Confirmed** |
| OQ-07 | Local model server support priority | TECH | Medium | Open |
| OQ-08 | Secret storage mechanism | TECH | High | Open |
| OQ-09 | Sandbox execution strategy | TECH | High | Open |
| OQ-10 | Extension/plugin trust model | TECH | High | Open |

---

## OQ-01: Desktop Shell Technology

**Question:** Which shell wraps the desktop client — Electron, Tauri, pywebview, Neutralino, or no shell (local web server + browser)?

**Type:** USER (product/maintenance preference, but TECH investigation informs it)

**Impact:** High. Affects memory footprint (critical on 8 GB RAM dev machine), installation size, packaging/distribution workflow, auto-update story, and OS support (Windows 10 + Ubuntu 24.04).

**Analysis so far:**
- Electron: largest memory footprint; most mature.
- Tauri: smallest footprint; needs Rust toolchain — additional skill dependency.
- pywebview: Python-native, aligns with FastAPI backend; limited windowing features.
- No shell: lowest maintenance; less "product-like" installation experience.

**Recommendation:** Defer shell choice; build the shared React web UI and local service lifecycle manager first, shell-agnostically. Record the evaluation in ADR-008.

**Decision (2026-12-18):** Deferred per user approval. Web-first approach allows shell-agnostic UI development; desktop packaging decision will be revisited after Phase 0/Phase 1.

**Next action:** Evaluate shell options after core phases complete; document in ADR-008 update.

---

## OQ-02: First Release Scope — Web-First vs Desktop-First

**Question:** Should the first usable release target the web client (connect to a locally running core in a browser), or the full packaged desktop application?

**Type:** USER

**Impact:** High. Determines packaging investment, distribution story, and the earliest feedback loop.

**Decision (2026-12-18):** **Web-first** confirmed. Initial release targets browser-based UI connecting to local core service. Desktop packaging with Tauri/Electron deferred to later phase.

**Next action:** Update `docs/ROADMAP.md` with web-first scope; Phase 1 deliverables target browser interface to local core.

---

## OQ-03: UI Language Priority — Arabic / English

**Question:** The user context suggests possible Arabic-language support needs. Which language is the primary UI language at first release, and is Arabic RTL layout a first-class requirement?

**Type:** USER

**Impact:** Medium-high for UI architecture. Retrofitting RTL and i18n after building English-only screens is expensive (layout mirroring, date/number formats, font choices).

**Decision (2026-12-18):** **Arabic RTL first**. UI built with i18n-ready architecture; Arabic is the primary development language with RTL support from day one. English added alongside.

**Next action:** Implement RTL-aware UI primitives in Phase 0; document translation workflow in `docs/UI_UX_SPEC.md`.

---

## OQ-04: Remote Access Approach

**Question:** How should team members outside the local network access the hosted company — VPN/tunnel (Tailscale, WireGuard), managed relay service, or deferred entirely?

**Type:** USER (with security constraints from the master brief)

**Impact:** High. The master brief prohibits exposing an unauthenticated public port.

**Decision (2026-12-18):** **Local network only by default**. No services exposed to public internet without explicit user approval. VPN/Tailscale is the documented approach for remote access when needed.

**Next action:** Update `docs/COLLABORATION.md` and `docs/SECURITY.md` with local-network default and VPN/tunnel guidance.

---

## OQ-05: Pricing / Licensing Model

**Question:** Is NEXUS AI a personal/free project, open-source, paid product, or hybrid? Does it involve subscription fees, one-time licensing, or usage pass-through?

**Type:** USER

**Impact:** Medium. Influences licensing choices of dependencies, telemetry, update channels, and whether a hosted relay (OQ-04) is ever viable.

**Decision (2026-12-18):** **Deferred**. Project is personal at this stage; architecture remains license-neutral (no proprietary-only dependencies).

**Next action:** Re-evaluate when reaching distribution/production phase.

---

## OQ-06: Tech Stack Confirmation (FastAPI + React)

**Question:** Confirm the proposed stack: Python FastAPI backend, React + TypeScript frontend, Three.js for optional 3D.

**Type:** USER

**Impact:** High. All downstream documentation (database schema, API contracts, testing strategy) assumes this stack.

**Decision (2026-12-18):** **Confirmed**. FastAPI (Python) for backend, React/TypeScript for web frontend, Three.js for optional 3D office view. Desktop shell technology deferred to Phase 2+.

**Next action:** ADR-003 marked Confirmed; proceed to Phase 0 implementation planning.

---

## OQ-07: Local Model Server Support Priority

**Question:** How early must local model endpoints (e.g., Ollama-style local servers) be supported? The dev machine (i3-3220, 8 GB) cannot run useful local LLMs, but users with better hardware may want them.

**Type:** TECH

**Impact:** Medium. The provider adapter architecture (ADR-004) already supports arbitrary HTTP endpoints; supporting an OpenAI-compatible local server is mostly an adapter-config concern, not new architecture.

**Recommendation:** Design the adapter interface so any OpenAI-compatible local endpoint works from day one, but do not build a dedicated local-model UI before external providers are proven. No separate decision needed beyond adapter design.

**Next action:** Validate during provider adapter design; update `docs/PROVIDER_SYSTEM.md`.

---

## OQ-08: Secret Storage Mechanism

**Question:** Where are provider API keys and credentials stored — OS keychain (Windows Credential Manager / GNOME Keyring), encrypted file with a master password, or OS-specific keystore abstraction?

**Type:** TECH

**Impact:** High. Provider credentials are the highest-value secrets in the product. The master brief requires secure secret storage and rotation; the connection record stores only a *secret reference*, never the raw secret in ordinary data.

**Options:**
1. OS keychain via a cross-platform library.
2. Encrypted file (SQLCipher or app-level encryption) with a user-set master password.
3. Hybrid: keychain when available, encrypted file fallback.

**Recommendation:** Hybrid (3) — use OS keychain where available, fall back to an encrypted local store. Windows + Ubuntu support is required.

**Next action:** Investigate candidate libraries for Windows Credential Manager + Secret Service (Linux); document in `docs/SECURITY.md` before implementation.

---

## OQ-09: Sandboxed Tool/Code Execution Strategy

**Question:** How is untrusted agent code executed safely on modest hardware — OS containers, lightweight VMs (Firecracker is too heavy here), seccomp/namespace sandboxing, or process-level isolation with resource limits?

**Type:** TECH

**Impact:** High. Directly affects the tool architecture and how much of the master brief's "safe execution" requirements can be met on the target machine.

**Options:**
1. Docker/Podman containers per execution (isolated, but Docker is heavy on 8 GB RAM).
2. OS-level sandboxing (systemd-nspawn, bubblewrap on Linux; Job Objects on Windows).
3. Process isolation with resource limits (rlimits) + restricted filesystem/network — weaker but feasible.

**Recommendation:** Phase it: start with (3) process-level isolation with explicit filesystem allowlists and network policy, move to container-level isolation when hardware/host support allows. Record as a phased approach in `docs/CAPABILITY_SYSTEM.md` and `docs/SECURITY.md`.

**Next action:** Document the phased sandboxing approach; flag residual risk honestly in SECURITY.md.

---

## OQ-10: Extension / Plugin Trust Model

**Question:** Can users install third-party extensions (MCP servers, plugins, custom connectors), and if so, what is the consent/review process? The master brief says extensions must not automatically gain access to all files, credentials, network, or company data.

**Type:** TECH

**Impact:** High. Determines the extension API surface, permission prompt UX, and whether an extension marketplace is ever viable.

**Options:**
1. All extensions require explicit per-permission user approval at install and at use.
2. Only first-party/built-in tools in early phases; extensions deferred.
3. Signed-extension model (premature for this project size).

**Recommendation:** (1) explicit per-permission approval, with the extension system itself deferred to a later phase — early phases ship built-in tools only, so the trust model can be designed properly rather than retrofitted.

**Next action:** Record in `docs/CAPABILITY_SYSTEM.md`; revisit when the extension phase approaches.
