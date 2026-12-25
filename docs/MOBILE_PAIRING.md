# Mobile pairing (Android client `ai.nexus.mobile`)

The phone is a WebView shell loading the UI the backend serves from its own
origin, so it sees the same UI and data as the desktop. The client's
`AppSettings` parsing contract is unchanged. Accepted inputs:
`192.168.1.10`, `192.168.1.10:8000`, `http://host:port/`, and the QR payload

```
nexus://pair?host=HOST&port=PORT&token=TOKEN
```

## Stable address

The desktop backend honours `NEXUS_PORT`, defaults to **8000**, and falls
back to a free port only if 8000 is taken; the chosen port is printed at
startup. Restarting the app therefore does not change the phone's saved
address (unless 8000 was taken at that launch).

## Wi-Fi pairing (daily use)

1. Start with LAN enabled and the fixed port:
   `NEXUS_LAN=1 NEXUS_PORT=8000` (desktop; see `docs/DESKTOP.md` for
   per-OS launch commands) or `make dev-lan`.
   The backend then binds `0.0.0.0:8000`, a phone on the same Wi-Fi can
   open `http://PC_IP:8000/`, and `GET /health` answers over LAN.
   LAN stays opt-in per docs/SECURITY.md — never port-forward to the internet.
2. In the desktop app choose **Pair a phone** (tray menu, or the
   "ربط هاتف" page). Every reachable non-loopback IPv4 address is listed
   with the port; pick the one on the phone's Wi-Fi network.
3. Scan the QR code with the Android client. It stores host/port and
   redeems the token, landing signed-in in the same UI.

The frontend is built with `VITE_API_BASE` empty and served by the backend
from `NEXUS_FRONTEND_DIST`, exactly as in the packaged desktop app, so the
phone needs no CORS allowance, and none is granted for the `null`
origin: a blanket `null` allowance would let any sandboxed or `file://`
page call the API. If the UI is ever bundled inside the APK (WebView
origin `null`), that build must add an explicit, narrow allowance after
its own security review — it is not present in this same-origin build.

## USB pairing (development only)

```
adb reverse tcp:8000 tcp:8000
```

Then pair the phone to `127.0.0.1:8000`. Pairing tokens are accepted from
loopback connections for this case. USB pairing is for development, not
daily use — use Wi-Fi pairing day to day.

## Security model

- Pairing tokens are **single-use, expire after 5 minutes**, are stored
  hashed in server memory (no schema change), and are bound to the user
  who created them from a signed-in session. Company invite codes were not
  reused: they grant company membership, not device sign-in.
- Redeeming a token only starts an ordinary authenticated session
  (access/refresh tokens for that user); the pairing token itself grants
  no access to any private record.
- Loopback is the default bind; LAN (`NEXUS_LAN=1`) is opt-in. Even on
  the same Wi-Fi, an unpaired device can reach `GET /health` only —
  every private chat, employee and company record requires an
  authenticated session (covered by `backend/tests/test_lan_security.py`).
- Anyone who scans the QR within 5 minutes signs in as you: only show it
  on your own screen, on a network you trust. LAN mode is plain HTTP on
  your local network; do not expose the port to the public internet.
