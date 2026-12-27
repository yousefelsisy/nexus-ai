# LAN server (in-app start/stop)

The computer running NEXUS AI can serve itself to the home network from
inside the app — no environment variables, no restart. This is the
backend contract for the "Local network" page; the legacy
`NEXUS_LAN=1` launch mode (docs/MOBILE_PAIRING.md) still works and is
reported as `env_lan_mode` in status.

## Endpoints (instance admin only, auth required)

| Route | Body | Result |
|---|---|---|
| `GET /lan/status` | — | status object (below) |
| `POST /lan/start` | `{"port": 8000}` (optional; default = saved port, first run 8000; range 1024–65535, else 422) | status object |
| `POST /lan/stop` | — | status object (idempotent) |
| `GET /lan/devices` | `?include_inactive=true` optional | `{"devices": [...], "count": n}` |
| `POST /lan/devices/{id}/disconnect` | — | `{"ok": true, "device_id", "disconnected_at", "already_disconnected"}`; 404 for unknown id |

Start errors are `409` with a machine-readable body:
`{"detail", "error": "port_in_use", "port", "suggested_free_port"}` when
another program holds the port (offer the suggested port, never switch
silently), and `{"detail", "error": "already_running", "current_port"}`
when running on a different port (stop first, then start). Starting
again on the same port is idempotent.

## Status object

`state` (`stopped|starting|running|stopping`), `starting`/`stopping`,
`state_version` (monotonic; clients drop stale status responses with a
lower version), `running`/`enabled`, `host` (`0.0.0.0` while running), `port`,
`saved_enabled`/`saved_port`, `settings_saved`, `started_at`,
`last_error`, `env_lan_mode`, `lan_ips` (detected private IPv4s),
`addresses` (`[{ip, url, qr_svg}]`, only while running — the QR encodes
the plain `http://IP:PORT` URL for a phone camera), `urls`,
`http_warning`, `warnings[]`, and `firewall_guidance`
(`{windows, linux, macos, troubleshooting}` strings to show verbatim;
the backend never opens firewall ports itself).

Stop is prompt and truthful: the state flips to `stopping` and
`enabled=false` is persisted before the listener closes, so no
status/refresh from that moment reports `running`/`enabled`/
`saved_enabled` true; graceful shutdown is capped at 1s so SSE
streams and keep-alive phones cannot stall it. Start/stop are
idempotent; a start issued while stopping waits for the stop, then
starts.

Settings persist as `{"enabled": bool, "port": int}` in
`~/.nexus-ai/lan.json` (desktop: inside its data dir via
`NEXUS_DATA_DIR`/`NEXUS_SECRET_DIR`; `NEXUS_LAN_SETTINGS_FILE` overrides).
If left enabled, the LAN server resumes on next app startup
(`NEXUS_DISABLE_LAN_AUTOSTART=1` opts out); a busy port at boot logs a
warning and shows in `last_error` instead of crashing the app.

## Devices

A device is one refresh-token session. Login, registration, pairing
redeem and refresh rotation record `ip_address`, `user_agent` and
`last_seen_at` (rotation keeps the original `created_at`, so it reads
as device age; `last_seen_at` also refreshes, throttled, on
authenticated requests). The list shows every user's active sessions
with `user_email` — admin only.

Disconnect revokes the session immediately: the refresh token can no
longer rotate **and** the current access token stops working (access
tokens carry a `sid` claim linked to the session; an explicit
disconnect stamps `disconnected_at`, which `get_current_user` rejects.
Refresh rotation does not stamp it, so in-flight requests survive a
refresh. Legacy access tokens without `sid` expire within
`ACCESS_TOKEN_EXPIRE_MINUTES`.)

A sign-in from an `(ip, user_agent)` pair never seen for that user
(not their first ever) logs `new_device_login` and drops a
`new_device` in-app notification into each company they own.
Notifications are company-scoped in this codebase, so a user with no
company gets the log line and the devices list only.

## Security notes

- Off by default; only an explicit admin action starts it. The Host
  guard (loopback/private-LAN hosts only), login rate limiting and
  auth-for-all-data apply unchanged on the LAN listener; an unpaired
  device reaches `/health` and the login page only.
- Plain HTTP with an explicit warning in status: credentials cross the
  Wi-Fi unencrypted. Home network only, never cafe/public Wi-Fi, and
  never router port forwarding — this is local-network only by design.
- The listener is a second uvicorn in a thread serving the same app
  (lifespan off, so scheduler/startup work is not duplicated).

## HTTPS (optional)

`POST /lan/start` accepts `{"port": 8000, "https": true}`. The choice
persists in `lan.json` and resumes on autostart. Status then reports
`https`, `saved_https`, `scheme` and `cert_fingerprint`, and address
URLs and QR codes use `https://`.

On first HTTPS start the backend generates a self-signed RSA-2048
certificate with SANs for the current LAN IPs, 127.0.0.1 and
localhost. It is stored in `lan-tls/` next to `lan.json`; the key
file is mode 0600. The certificate is reused until it expires (825
days) or the LAN IP changes. Responses over TLS carry an HSTS
header. Auth uses bearer tokens, not cookies, so there is no cookie
flag to set.

Limits, plainly: traffic is encrypted on the Wi-Fi, but no public
certificate authority signs certificates for home IP addresses, so
browsers warn that the certificate is not trusted. Compare the
SHA-256 fingerprint in status with the one the browser shows before
accepting it. The loopback listener on the host computer stays plain
HTTP either way. HTTPS does not make port forwarding safe. Do not
forward the port.

## Devices list rules

The default list shows connected devices only. The host computer
itself (loopback sessions and sessions from its own LAN address) is
hidden. A session counts as connected while it has made an
authenticated request in the last 180 seconds; activity is noted in
memory on every authenticated request, with the stored
`last_seen_at` as the fallback after a restart. A disconnected phone
drops off within that window. An open page that makes no requests
also drops off and returns on its next request. App clients can
`POST /lan/heartbeat` to stay listed. `?include_inactive=true` is
the audit view and shows every session, host included.

Each device has a `name`: the `device_name` an app sent at login,
registration or pairing redeem, or the OS and browser family parsed
from the user agent, for example `Android · Chrome`. The raw user
agent stays in the `user_agent` field for the admin.

## Registration

Registration is always open on every device. The first account is
instance admin. Later accounts are non-admin: they can create their
own companies and projects, but LAN control, updates and backup,
MCP stdio servers, `code.execute` and `mcp.*` grants, private
provider URLs and global skills stay admin-only. Only failed
register and login attempts count against the rate limits, and a
success clears the counter.
