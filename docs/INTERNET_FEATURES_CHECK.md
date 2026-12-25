# Internet-dependent features check — 2026-12-25

Local audit only: nothing published, no real API keys, no spend. Everything
below was verified with `httpx.MockTransport`, realistic fixtures, or the
existing test suite — **not** against live third-party services, except
where explicitly said. New regression tests:
`backend/tests/test_internet_features.py` (7 tests, all mock-based).

## Summary

| Feature | Verdict | How verified |
|---|---|---|
| Provider probe / models list | ✅ Works (OpenAI-compatible) | Mock `/v1/models` for 5 base-URL shapes |
| Provider chat completion | ✅ Works, non-streaming | Mock `/v1/chat/completions` |
| `web.fetch` tool | ✅ Works + SSRF guard | Loopback/scheme blocked in tests; redirect/domain logic read |
| `web.search` tool | ⚠️ **Was broken, fixed** | Realistic DuckDuckGo HTML fixture: returned `[]` before, parses now |
| MCP stdio | ✅ Works | Existing fixture server tests (`test_phase3_mcp_agent.py`) |
| MCP HTTP | ❌ **Was completely broken, fixed** | Mock JSON + SSE servers: "Client not connected" before, discover+call pass now |
| GitHub skill import (skills + marketplace) | ⚠️ **Repo/folder URLs were broken, fixed** | URL-transform unit tests; fetch logic read |
| Push notifications / VAPID | ❌ **Not implemented** (storage + service-worker handler only) | Code read: no VAPID keys, backend never sends |
| Mobile pairing / LAN | ✅ API works; phone client is external | Existing pairing + LAN-security tests |
| Desktop auto-updater | ⚠️ Opt-in only, untested end-to-end | Code read: needs `NEXUS_UPDATE_URL` |

## Bugs found and fixed (isolated files, with tests)

1. **HTTP MCP could never work** — `backend/app/tools/mcp_client.py`.
   `HttpMcpSession.connect()` closed the HTTP client in a `finally:` block,
   and `_send_request()` did the same, so `discover_tools`/`call_mcp_tool`
   always failed with `Client not connected` after a successful initialize.
   Fixed: client lives for the session; also added the spec-required
   `notifications/initialized`, `Mcp-Session-Id` echo, `Accept:
   application/json, text/event-stream`, SSE (`text/event-stream`) reply
   parsing, incrementing request ids, and posting to the configured URL
   exactly (appending `/` turned `/mcp` into `/mcp/`, a 307 on many servers).
2. **`web.search` returned no results** — `backend/app/tools/builtins.py`.
   The parser required container `class="result"` exactly (real markup is
   `class="result results_links …"`) and used the snippet anchor for
   title+URL. On realistic DuckDuckGo HTML it returned `[]`. Fixed parser
   (`result__a` title link, `result__snippet` snippet, `uddg=` redirect
   decoding, HTML unescaping), added a browser User-Agent (DuckDuckGo
   serves a captcha/anomaly page to the default `python-httpx` UA), and a
   clear error when a captcha page comes back instead of silent `[]`.
3. **Provider network errors leaked raw httpx exceptions** —
   `backend/app/adapters/openai.py`. Only `HTTPStatusError` was wrapped in
   `ProviderError`; connect/timeout/TLS errors and invalid JSON propagated
   raw. Now all `httpx.HTTPError` + JSON errors become `ProviderError`.
4. **GitHub skill import rejected the URLs users actually paste** —
   `backend/app/skills/service.py` (+ both callers). Repo-root URLs became
   `raw.githubusercontent.com/<owner>/<repo>/SKILL.md` (no branch → 404)
   and folder URLs kept `/tree/` (→ 404). The marketplace catalog itself
   lists repo roots, so its install path could never succeed. New
   `github_raw_candidates()` handles blob/tree/raw/repo-root shapes,
   trying `main` then `master`; both import endpoints try each candidate
   and report a useful error. `skills/router.py` also now catches
   `httpx.HTTPError` instead of returning a 500.

## Per-feature notes and honest limits

### Providers / models list
- Probe = `GET {base}/v1/models` (appends `/v1` unless already present),
  Bearer key if set, keyless allowed for local gateways (Ollama-style).
  Verified for bare host, `/v1`, `/v1/`, `127.0.0.1:11434`, OpenRouter-style
  `/api/v1`. URL validation (https for public, private only for instance
  admin, no embedded credentials) is in `providers/router.py`.
- **Not actually supported despite the adapter docstring:** Azure OpenAI
  (needs `api-key` header + `api-version` + deployment paths) and native
  Anthropic API (only OpenAI-compatible endpoints work). A base URL ending
  in something like `/v1beta` gets `/v1` appended and will fail.
- Chat is **non-streaming** with fixed `temperature=0.7`, `max_tokens=4000`;
  capability inference (`vision`/`tools`) is a name heuristic — e.g.
  `gpt-3.5-turbo` claims vision, Gemini/DeepSeek claim no tools. Treat the
  flags as hints, not truth.
- No live provider was called (no keys/spend), so per-provider quirks
  (rate limits, model-list pagination, error shapes) are unverified.

### Web fetch / search tools
- `web.fetch`: GET only, SSRF guard (non-global IPs blocked, re-checked on
  each redirect hop, redirects must stay in the grant's domains), 200 KB
  cap, text/JSON/XML only, 15 s timeout. Known residual: DNS-rebinding
  TOCTOU (already documented in `docs/SECURITY.md`).
- `web.search`: DuckDuckGo HTML scraping is inherently fragile — no API
  key, but DuckDuckGo can captcha/rate-limit an IP at any time and can
  change markup without notice. The fix makes it work against today's
  markup shape (fixture), but it was **not** live-tested against
  duckduckgo.com in this audit, and it should be considered best-effort.
  A keyed search API would be the reliable option if search matters.

### MCP
- stdio: works, scrubbed environment, admin-only discovery/grants.
- HTTP: now works against mock streamable-HTTP servers (JSON and SSE
  replies, session-id echo). **Legacy SSE transport** (separate
  `GET /sse` endpoint + POST endpoint discovery) is not supported — only
  streamable HTTP POST to one URL. No live third-party MCP server tested.
- HTTP MCP URLs are not SSRF-checked the way `web.fetch` is; that is
  consistent with providers (admin-configured), but worth remembering:
  whoever can add an HTTP MCP server can make the backend POST to it.

### GitHub skill import
- Only `github.com` / `raw.githubusercontent.com`, admin-only, authorized
  before fetching, 1 MB cap, vetting gate, warning-flagged skills stay
  disabled. Redirects are not followed, so a renamed repo (301) fails with
  a clear error rather than silently following.
- Even after the URL fix, installing from a **catalog repo root** only
  works if that repo has `SKILL.md` at its root. The listed sources
  (anthropics/skills, obra/superpowers, …) keep skills in subfolders, so
  the user must paste the subfolder/`SKILL.md` URL — the error message now
  says so. Pointing catalog entries at example subfolders is a content
  decision left to the owner.
- No live GitHub fetch was made in this audit; raw URL shapes are unit-tested.

### Push notifications / VAPID — not implemented
- Backend stores push subscriptions (`stored_only: true`) and the service
  worker has a `push` handler, but **there are no VAPID keys anywhere and
  the backend never sends a push message** (stated in the endpoint
  docstring). The frontend reads `vapid_public_key` from the notifications
  list response, which the backend never returns, so `pushManager.subscribe`
  is called without `applicationServerKey` and fails in Chrome; the user
  sees "server may need a VAPID key". In-app notifications work.
- To finish this feature: generate/store a VAPID keypair, expose the public
  key, and send via a Web Push library (e.g. `pywebpush`) from
  `create_notification`, handling 404/410 subscription expiry. Note Web
  Push also requires a secure context — plain-HTTP LAN origins generally
  cannot subscribe, so this mainly helps the desktop/localhost and any
  future HTTPS deployment.

### Mobile pairing / LAN
- Pairing token API verified by existing tests: 5-minute, single-use,
  hashed at rest, bound to the creating user, loopback redemption allowed
  (USB/adb), QR payload `nexus://pair?host=…&port=…&token=…`, all
  non-loopback IPv4s offered. LAN is opt-in (`NEXUS_LAN=1`), private data
  needs an authenticated session even on the same Wi-Fi
  (`test_lan_security.py`).
- The phone client (`ai.nexus.mobile`, per `docs/MOBILE_PAIRING.md`) is
  **not in this repo**, so end-to-end pairing on a real phone was not and
  cannot be verified here. Scanning the QR with a generic camera app does
  nothing without that client. LAN address discovery uses a UDP "connect"
  to 8.8.8.8 to find the primary interface — on a fully offline LAN that
  can fail and it falls back to hostname addresses.

### Desktop auto-updater
- `electron-updater` is wired but **disabled unless `NEXUS_UPDATE_URL`
  (https) is set**, `autoDownload=false`. No update feed is configured in
  releases, so shipped builds never check for updates. Untested end-to-end.

## Tests run

- New: `tests/test_internet_features.py` — 7 passed (provider probe/chat/
  keyless/error-wrapping, web.search parsing, web.fetch SSRF, HTTP MCP
  JSON+SSE discover/call, GitHub URL candidates).
- Existing: `test_providers.py`, `test_pairing.py`, `test_lan_security.py`,
  `test_features7.py` — 26 passed. `test_phase3_mcp_agent.py`,
  `test_phase3_tools.py`, `test_skills_mcp_admin.py` (+ new file) — 46 passed.
- Full backend/frontend suites were not re-run for this audit.

## Sweep C re-check — 2026-12-25 (later the same day)

Live checks were possible this time (shared-proxy egress; no keys, no
spend, nothing published):

- **GitHub Skills Store: live scan works** — 60 skills from 15 repos
  scanned (94,553 matching repositories), second call served from cache.
  Later the same hour the shared proxy IP exhausted GitHub's
  unauthenticated limit and the API returned the clear rate-limit error
  with a reset time, as designed.
- **Update check: was silently broken on proxied networks, fixed.**
  httpx `trust_env=True` raises `InvalidURL` on `NO_PROXY` values with
  bare IPv6 entries, so `/updates/check` always returned
  `checked: false`. All outbound clients now share
  `backend/app/netenv.py` (explicit proxy/CA for public targets, direct
  for local/private, `NO_PROXY` suffixes respected). After the fix the
  check reaches GitHub (currently answering 403 rate-limit from the
  shared IP, so it stays silent by design); with a normal connection it
  reports the latest release and its `.exe`/`.deb`/`.AppImage` assets
  (mock-verified in `tests/test_internet_sweep_c.py`).
- **GitHub skill import: live fetch works** through the proxy now
  (previously `trust_env=False` with no proxy); the fetched
  anthropics/skills PDF skill was then blocked by vetting
  (`credential-access`), which is the gate working, not a fetch failure.
- **`web.search`: reaches DuckDuckGo** through the proxy and reports the
  captcha/anomaly page clearly (shared IP is rate-limited). Still
  best-effort scraping, as noted above.
- **`web.fetch`: SSRF guard intact** (loopback and alternate IP forms
  blocked). In this sandbox, DNS returns fake-IP (198.18/15) answers, so
  public fetches are blocked as non-public — an artifact of the test
  network, not a user-machine behaviour; the guard was not weakened.
- **MCP stdio**: now sends `notifications/initialized` and matches
  response ids (strict-server fixture test). HTTP MCP additionally
  honours the proxy for public servers.
- **Providers**: probe/chat mock-verified including malformed payloads
  and HTTP 401 detail; no local FreeLLMAPI was running, so no live
  provider call was made. Literal-IP provider URLs in decimal/hex/octal
  forms are now treated as private (admin-only).
- **LAN fixed port**: backend bound `0.0.0.0:8000`, `/health` answered
  `{"status":"healthy","version":"0.7.0"}` on loopback; the sandbox LAN
  address is not routable from inside, and no real phone was available,
  so phone reachability remains unverified here.
- Push/VAPID remains not implemented (see above).
