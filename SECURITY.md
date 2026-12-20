# Security Policy

## Reporting a vulnerability

Please report security vulnerabilities **privately** — do not open a public
issue, pull request, or discussion for them.

Preferred: use GitHub's private vulnerability reporting for this repository
(**Security → Report a vulnerability**). If that is unavailable, contact the
maintainers through a private channel listed on the repository profile.

Please include: affected version/commit, how you run NEXUS AI (dev mode or
desktop build, OS), steps to reproduce, and the impact you observed. Remove
any real API keys, tokens, or personal data from logs and screenshots before
sending them.

We will acknowledge reports, investigate, and coordinate a fix and disclosure
timeline with you. Please give us a reasonable window to ship a fix before
publishing details.

## Supported versions

NEXUS AI is in early development (0.x). Security fixes land on `main` and in
the latest release; older builds are not patched.

## Local-first security notes

- NEXUS AI is designed to run on your own machine. The backend binds
  `127.0.0.1` by default; company data, memory, and provider API keys stay
  local, with provider keys stored encrypted at rest.
- **LAN mode is opt-in** (`make dev-lan` / `NEXUS_LAN=1`) and exposes the app
  to your local network only. Never port-forward it to the public internet;
  use a VPN (e.g. Tailscale/WireGuard) for remote access.
- Anyone who can run code as your OS user can read the local data directory
  — protect your machine account, and back up the data folder as sensitive.
- Desktop installers are currently unsigned; download them only from this
  repository's Releases and verify checksums when provided.
- The `code.execute` sandbox is **process-level only** (same OS user,
  resource limits, timeout): it is not OS isolation. Only grant it (and
  filesystem/MCP tools) to employees you trust with host-level access.
  LAN mode is plaintext HTTP — use it only on a trusted local network.
- Treat content your AI employees read (web pages, documents, tool output)
  as untrusted: prompt injection is contained by backend-enforced tool
  permissions and approvals, not eliminated. Review approval requests before
  granting sensitive actions.

Design background: [docs/SECURITY.md](docs/SECURITY.md).
