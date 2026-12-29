"""LAN server lifecycle: persisted settings + a stoppable uvicorn
listener (own thread, lifespan off; the primary server already ran
startup) serving the same FastAPI app on 0.0.0.0:<chosen port>.

Security posture:
- Off by default; only an explicit admin action starts it.
- Private-LAN URLs only in status/QR; the app's Host guard, auth and
  login rate limiting apply exactly as on loopback.
- Plain HTTP by default, with an explicit warning. The owner may
  turn on HTTPS: a self-signed certificate (SANs for the current LAN
  IPs and localhost) is generated once, stored next to the LAN
  settings with a 0600 key, and uvicorn serves TLS. Traffic is then
  encrypted on the Wi-Fi, but browsers warn because no public CA
  signed it; the status reports the SHA-256 fingerprint so the
  owner can verify the certificate on the other device. The
  loopback listener stays plain HTTP either way.
- No port forwarding, no UPnP, no firewall changes are ever made by
  this code. Guidance strings only; the owner clicks Allow.
"""
import io
import ipaddress
import json
import os
import socket
import threading
import time
from datetime import UTC, datetime
from pathlib import Path

import segno
import structlog

logger = structlog.get_logger()

DEFAULT_PORT = 8000
MIN_PORT = 1024
MAX_PORT = 65535
SETTINGS_NAME = "lan.json"

HTTP_WARNING = (
    "Traffic on the local network is plain HTTP (unencrypted): your password and "
    "data travel across your Wi-Fi without TLS. Only enable this on a network you "
    "trust (your home), never on cafe/public Wi-Fi. Turn on HTTPS in the local "
    "network settings to encrypt it."
)
HTTPS_WARNING = (
    "HTTPS is on: traffic is encrypted with a self-signed certificate. Your "
    "browser will warn that the certificate is not trusted because no public "
    "authority signed it for a home IP address. Check the certificate "
    "fingerprint matches the one shown here before you accept it."
)
SAME_NETWORK_WARNING = (
    "Anyone on the same Wi-Fi can reach the login page. Login is still required "
    "for all data, but keep a strong password and disconnect devices you do not "
    "recognise."
)
NO_FORWARDING_WARNING = (
    "This opens NEXUS AI to your local network only. Never set up router port "
    "forwarding to expose it to the internet."
)


def settings_path() -> Path:
    """Where {enabled, port} persists.

    NEXUS_LAN_SETTINGS_FILE wins (tests/ops); then the desktop data dir
    (NEXUS_DATA_DIR, else NEXUS_SECRET_DIR — the sidecar points both at
    its data directory); default ~/.nexus-ai/lan.json.
    """
    explicit = os.environ.get("NEXUS_LAN_SETTINGS_FILE")
    if explicit:
        return Path(explicit).expanduser()
    for env in ("NEXUS_DATA_DIR", "NEXUS_SECRET_DIR"):
        value = os.environ.get(env)
        if value:
            return Path(value).expanduser() / SETTINGS_NAME
    return Path.home() / ".nexus-ai" / SETTINGS_NAME


def _valid_port(port) -> int | None:
    if isinstance(port, bool) or not isinstance(port, int):
        return None
    return port if MIN_PORT <= port <= MAX_PORT else None


def load_settings() -> dict:
    """Saved {enabled, port, https}; defaults (off, 8000, http)."""
    defaults = {"enabled": False, "port": DEFAULT_PORT, "https": False}
    try:
        raw = json.loads(settings_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return defaults
    if not isinstance(raw, dict):
        return defaults
    return {
        "enabled": raw.get("enabled") is True,
        "port": _valid_port(raw.get("port")) or DEFAULT_PORT,
        "https": raw.get("https") is True,
    }


def save_settings(enabled: bool, port: int, https: bool = False) -> bool:
    """Atomically persist settings. False (logged) if the disk refuses;
    the running state is never silently rolled back over a save error."""
    path = settings_path()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".json.tmp")
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump({"enabled": bool(enabled), "port": int(port), "https": bool(https)}, fh)
            fh.write("\n")
        os.replace(tmp, path)
        return True
    except OSError:
        logger.exception("lan_settings_save_failed", path=str(path))
        return False


def lan_ipv4_addresses() -> list[str]:
    """Private LAN IPv4 addresses of this machine (never public/loopback).

    A status URL or QR must never point at a public IP even if the
    hostname/outbound interface resolves to one. (Moved here from the
    pairing router, which re-exports it.)
    """

    def _is_lan(ip: str) -> bool:
        try:
            addr = ipaddress.ip_address(ip)
        except ValueError:
            return False
        return any(
            addr in ipaddress.ip_network(net)
            for net in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")
        )

    found: list[str] = []
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ip = info[4][0]
            if _is_lan(ip) and ip not in found:
                found.append(ip)
    except OSError:
        pass
    try:  # primary outbound interface
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("8.8.8.8", 80))
            ip = s.getsockname()[0]
            if _is_lan(ip) and ip not in found:
                found.insert(0, ip)
    except OSError:
        pass
    return found


def _port_free(port: int) -> bool:
    # SO_REUSEADDR matches uvicorn/asyncio on POSIX, so a socket in
    # TIME_WAIT after a stop does not read as "occupied"; an actively
    # listening socket still blocks the bind.
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            s.bind(("0.0.0.0", port))
        except OSError:
            return False
    return True


def suggested_free_port(port: int) -> int | None:
    """First free port after `port` (wrapping inside 1024-65535)."""
    candidates = list(range(port + 1, MAX_PORT + 1)) + list(range(MIN_PORT, port))
    for candidate in candidates[:1024]:
        if _port_free(candidate):
            return candidate
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        try:
            s.bind(("0.0.0.0", 0))
        except OSError:
            return None
        ephemeral = s.getsockname()[1]
    return ephemeral if ephemeral >= MIN_PORT else None


def firewall_guidance(port: int) -> dict:
    """Strings for the UI to show verbatim. This code never opens
    firewall ports itself; the owner approves in their OS dialog."""
    return {
        "windows": (
            "Windows may pop up a firewall prompt the first time you start the LAN "
            "server. Choose 'Allow access' and tick 'Private networks' only — leave "
            "'Public networks' unticked. If you clicked Cancel, open Windows "
            "Security > Firewall & network protection > Allow an app through "
            "firewall and allow NEXUS AI on Private networks."
        ),
        "linux": (
            f"If a firewall is active, allow the port on your home network only, "
            f"e.g. 'sudo ufw allow {port}/tcp' (ufw) or "
            f"'sudo firewall-cmd --add-port={port}/tcp' (firewalld). Remove the "
            "rule when you no longer use LAN access."
        ),
        "macos": (
            "macOS may ask whether to allow incoming network connections — choose "
            "'Allow'. If you declined, fix it in System Settings > Network > "
            "Firewall > Options and allow NEXUS AI."
        ),
        "troubleshooting": (
            "Phone cannot open the address? Check both devices are on the same "
            "Wi-Fi (not mobile data, not a guest network), and that the router "
            "does not have AP/client isolation enabled, which blocks devices from "
            "seeing each other."
        ),
    }


def tls_dir() -> Path:
    """Where the self-signed LAN certificate lives (next to lan.json)."""
    return settings_path().parent / "lan-tls"


def _cert_covers(cert_path: Path, ips: list[str]) -> bool:
    try:
        from cryptography import x509

        cert = x509.load_pem_x509_certificate(cert_path.read_bytes())
        if cert.not_valid_after_utc <= datetime.now(UTC):
            return False
        san = cert.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
        covered = {str(ip) for ip in san.get_values_for_type(x509.IPAddress)}
        return set(ips) <= covered
    except Exception:
        return False


def ensure_tls_certificate(ips: list[str]) -> tuple[Path, Path, str]:
    """Return (cert_path, key_path, sha256_fingerprint).

    Reuses the stored certificate while it is unexpired and covers
    the current LAN IPs; otherwise generates a fresh RSA-2048
    self-signed certificate (825 days, SANs for the LAN IPs,
    127.0.0.1 and localhost). The key file is 0600. A new
    certificate means browsers ask again, so regeneration is kept
    to expiry or an IP change.
    """
    directory = tls_dir()
    cert_path = directory / "cert.pem"
    key_path = directory / "key.pem"
    wanted = list(dict.fromkeys([*ips, "127.0.0.1"]))
    if cert_path.exists() and key_path.exists() and _cert_covers(cert_path, wanted):
        # Fingerprint of the DER form is what browsers show.
        from cryptography import x509
        from cryptography.hazmat.primitives import hashes

        cert = x509.load_pem_x509_certificate(cert_path.read_bytes())
        return cert_path, key_path, cert.fingerprint(hashes.SHA256()).hex()

    from datetime import timedelta

    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import rsa
    from cryptography.x509.oid import NameOID

    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "NEXUS AI (local network)")])
    now = datetime.now(UTC)
    san = [x509.IPAddress(ipaddress.ip_address(ip)) for ip in wanted]
    san.append(x509.DNSName("localhost"))
    cert = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(days=1))
        .not_valid_after(now + timedelta(days=825))
        .add_extension(x509.SubjectAlternativeName(san), critical=False)
        .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
        .sign(key, hashes.SHA256())
    )
    directory.mkdir(parents=True, exist_ok=True)
    key_pem = key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    )
    # Write the key 0600 first, then the certificate, each atomically.
    for path, data, mode in (
        (key_path, key_pem, 0o600),
        (cert_path, cert.public_bytes(serialization.Encoding.PEM), 0o644),
    ):
        tmp = path.with_suffix(".pem.tmp")
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, mode)
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
        os.replace(tmp, path)
        with __import__("contextlib").suppress(OSError):
            os.chmod(path, mode)
    return cert_path, key_path, cert.fingerprint(hashes.SHA256()).hex()


class PortInUseError(Exception):
    def __init__(self, port: int):
        super().__init__(f"Port {port} is already in use")
        self.port = port
        self.suggested_free_port = suggested_free_port(port)


class AlreadyRunningError(Exception):
    def __init__(self, port: int):
        super().__init__(f"LAN server is already running on port {port}; stop it first")
        self.port = port


class LanServerManager:
    """Owns at most one extra uvicorn listener for this process.

    Explicit state machine (stopped -> starting -> running ->
    stopping -> stopped) instead of inferring state from the
    listener thread. The old inference had two failure modes:
    status() read thread/server fields with no lock while stop()
    mutated them, so a refresh racing a stop could report
    "running" after the owner pressed Stop; and stop() waited up
    to 5s+2s for graceful shutdown while long-lived connections
    (SSE sync streams, keep-alive phones) held it open, so Stop
    felt hung and the page kept showing the old state.

    Now: stop() flips state to "stopping" and persists
    enabled=false before touching the listener, so every status
    from that moment reports running=false / enabled=false /
    saved_enabled=false (state="stopping" while the socket
    closes, normally well under a second thanks to
    timeout_graceful_shutdown). status() snapshots under the lock.
    Every transition bumps state_version so a client can drop a
    stale status response that resolves after a newer one.
    start/stop are idempotent and wait out an opposite transition
    instead of racing it.
    """

    def __init__(self):
        self._cond = threading.Condition(threading.RLock())
        self._state = "stopped"  # stopped | starting | running | stopping
        self._state_version = 0
        self._server = None
        self._thread: threading.Thread | None = None
        self._port: int | None = None
        self._started_at: datetime | None = None
        self._last_error: str | None = None
        self._settings_saved = True
        self._https = False
        self._cert_fingerprint: str | None = None
        self._closing = False  # a stop() is actively closing the listener

    # -- state helpers (call with the condition held) --

    def _set_state_locked(self, state: str) -> None:
        if self._state != state:
            self._state = state
            self._state_version += 1
            self._cond.notify_all()

    def _reconcile_locked(self) -> None:
        """A listener thread that died on its own (bind lost, crash)
        must read as stopped, never as running."""
        if self._state == "running" and not (
            self._thread and self._thread.is_alive() and self._server and self._server.started
        ):
            self._clear_dead_locked()
            self._set_state_locked("stopped")

    def _clear_dead_locked(self):
        self._server = None
        self._thread = None
        self._port = None
        self._started_at = None
        self._https = False
        self._cert_fingerprint = None

    @property
    def running(self) -> bool:
        with self._cond:
            self._reconcile_locked()
            return self._state == "running"

    @property
    def state(self) -> str:
        with self._cond:
            self._reconcile_locked()
            return self._state

    @property
    def port(self) -> int | None:
        with self._cond:
            self._reconcile_locked()
            return self._port if self._state == "running" else None

    @property
    def https(self) -> bool:
        with self._cond:
            self._reconcile_locked()
            return bool(self._https and self._state == "running")

    @property
    def scheme(self) -> str:
        return "https" if self.https else "http"

    def start(self, app, port: int, https: bool = False) -> dict:
        """Start serving `app` on 0.0.0.0:port. Idempotent for the same
        port; AlreadyRunningError for a different one (explicit stop
        first, so connected devices are never silently moved);
        PortInUseError with a suggested free port when occupied.
        A start issued while a stop is still closing waits for the
        stop to finish, then starts — never races it."""
        port = _valid_port(port)
        if port is None:
            raise ValueError(f"Port must be between {MIN_PORT} and {MAX_PORT}")
        with self._cond:
            deadline = time.monotonic() + 15
            while self._state in ("starting", "stopping"):
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise RuntimeError(
                        f"LAN server is {self._state}; try again in a moment"
                    )
                self._cond.wait(timeout=remaining)
                self._reconcile_locked()
            self._reconcile_locked()
            if self._state == "running":
                if self._port == port and self._https == bool(https):
                    # Re-persist: if the settings file was deleted or
                    # corrupted while running, autostart must still
                    # resume a server the owner left enabled.
                    self._settings_saved = save_settings(True, port, self._https)
                    return self.status()
                raise AlreadyRunningError(self._port)
            self._clear_dead_locked()
            if not _port_free(port):
                self._last_error = f"Port {port} is already in use"
                raise PortInUseError(port)
            self._set_state_locked("starting")

        # Build + launch outside the lock so status() stays truthful
        # and responsive (state="starting", running=false) meanwhile.
        try:
            import uvicorn

            ssl_kwargs: dict = {}
            fingerprint = None
            if https:
                # Certificate generation is CPU work; start() already
                # runs in a thread from the router, never on the loop.
                cert_path, key_path, fingerprint = ensure_tls_certificate(
                    lan_ipv4_addresses()
                )
                ssl_kwargs = {
                    "ssl_certfile": str(cert_path),
                    "ssl_keyfile": str(key_path),
                }
            config = uvicorn.Config(
                app,
                host="0.0.0.0",
                port=port,
                log_level="warning",
                access_log=False,
                # The primary server already ran startup (DB, scheduler,
                # resume). A second lifespan would duplicate all of it.
                lifespan="off",
                # Stop must complete promptly even with SSE sync
                # streams / keep-alive phones attached: graceful
                # shutdown gets 1s, then connections are closed.
                timeout_graceful_shutdown=1,
                # Never trust X-Forwarded-For: there is no proxy in
                # front of the LAN listener, and trusting it from a
                # loopback peer let clients spoof their address for
                # rate limits / device sessions.
                proxy_headers=False,
                **ssl_kwargs,
            )
            server = uvicorn.Server(config)
            failure: list[BaseException] = []

            def _run():
                try:
                    server.run()
                except BaseException as exc:  # uvicorn raises SystemExit on bind failure
                    failure.append(exc)

            thread = threading.Thread(target=_run, name=f"nexus-lan-{port}", daemon=True)
            with self._cond:
                self._server, self._thread, self._port = server, thread, port
                self._https = bool(https)
                self._cert_fingerprint = fingerprint
            thread.start()

            deadline = time.monotonic() + 10
            while time.monotonic() < deadline:
                if server.started or not thread.is_alive():
                    break
                time.sleep(0.02)

            if not (thread.is_alive() and server.started):
                error = str(failure[0]) if failure else "server did not start"
                with self._cond:
                    self._clear_dead_locked()
                    self._set_state_locked("stopped")
                if not _port_free(port):  # lost the race for the port
                    with self._cond:
                        self._last_error = f"Port {port} is already in use"
                    raise PortInUseError(port)
                with self._cond:
                    self._last_error = error
                raise RuntimeError(f"Could not start LAN server on port {port}: {error}")

            with self._cond:
                self._started_at = datetime.now(UTC).replace(tzinfo=None)
                self._last_error = None
                self._settings_saved = save_settings(True, port, self._https)
                self._set_state_locked("running")
            logger.info("lan_server_started", port=port, https=bool(https))
            return self.status()
        except BaseException:
            with self._cond:
                if self._state == "starting":
                    self._clear_dead_locked()
                    self._set_state_locked("stopped")
            raise

    def stop(self) -> dict:
        """Stop the listener (idempotent) and persist enabled=false,
        keeping the chosen port for next time.

        State flips to "stopping" and enabled=false is persisted
        before the listener is touched, so no status/refresh from
        that moment on can report running/enabled. Completes
        promptly: graceful shutdown is capped at 1s by the server
        config, with a force-exit fallback shortly after.
        """
        with self._cond:
            deadline = time.monotonic() + 15
            while self._state == "starting":
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    break
                self._cond.wait(timeout=remaining)
            self._reconcile_locked()
            if self._state == "stopped":
                # Idempotent: clear a stale enabled=true left by a
                # crash, but never create the settings file for a
                # server that was never started.
                saved = load_settings()
                if saved["enabled"]:
                    self._settings_saved = save_settings(
                        False, saved["port"], saved["https"]
                    )
                return self.status()
            if self._state == "stopping" and self._closing:
                # Another stop is already closing the listener;
                # wait for it and report its result.
                while self._state == "stopping" and self._closing:
                    remaining = deadline - time.monotonic()
                    if remaining <= 0:
                        break
                    self._cond.wait(timeout=remaining)
                if self._state != "stopping":
                    return self.status()
                # Still stopping but nobody is closing (previous
                # stop timed out): fall through and retry the close.
            # running -> stopping (or retrying a timed-out stop)
            saved = load_settings()
            port = self._port or saved["port"]
            https = self._https
            server, thread = self._server, self._thread
            self._closing = True
            self._set_state_locked("stopping")
            self._settings_saved = save_settings(False, port, https)

        # Close outside the lock: status() reports stopping /
        # running=false meanwhile instead of blocking or lying.
        if server is not None and thread is not None and thread.is_alive():
            server.should_exit = True
            thread.join(timeout=2.5)
            if thread.is_alive():
                server.force_exit = True
                thread.join(timeout=1.5)

        with self._cond:
            self._closing = False
            if thread is not None and thread.is_alive():
                # Still closing: stay truthfully in "stopping"
                # (running=false, enabled=false already persisted);
                # a later stop() retries the force-exit.
                self._last_error = "LAN server did not stop cleanly"
                logger.warning("lan_server_stop_timeout", port=port)
                self._cond.notify_all()
                return self.status()
            self._clear_dead_locked()
            self._last_error = None
            self._set_state_locked("stopped")
        logger.info("lan_server_stopped", port=port)
        return self.status()

    def autostart(self, app) -> bool:
        """Resume on process startup when the owner left it enabled.
        A busy port at boot must never crash the primary server."""
        if os.environ.get("NEXUS_DISABLE_LAN_AUTOSTART") == "1":
            return False
        saved = load_settings()
        if not saved["enabled"]:
            return False
        if os.environ.get("NEXUS_LAN") == "1":
            # Legacy env mode: the primary listener already serves the
            # LAN on NEXUS_PORT; a second one on the same port is noise.
            try:
                primary_port = int(os.environ.get("NEXUS_PORT") or DEFAULT_PORT)
            except ValueError:
                primary_port = DEFAULT_PORT
            if saved["port"] == primary_port:
                return False
        try:
            self.start(app, saved["port"], https=saved["https"])
            return True
        except Exception as exc:
            with self._cond:
                self._last_error = str(exc)
            logger.warning("lan_server_autostart_failed", port=saved["port"], error=str(exc))
            return False

    def status(self) -> dict:
        # Snapshot under the lock: a status racing start/stop reads
        # one consistent state, never a torn mix (e.g. running=true
        # with the port already cleared, or vice versa).
        with self._cond:
            self._reconcile_locked()
            state = self._state
            state_version = self._state_version
            running = state == "running"
            port = self._port if running else None
            https_running = bool(self._https and running)
            fingerprint = self._cert_fingerprint if https_running else None
            started_at = self._started_at if running else None
            last_error = self._last_error
            settings_saved = self._settings_saved
        saved = load_settings()
        addresses = []
        ips = lan_ipv4_addresses()
        if running:
            scheme = "https" if https_running else "http"
            for ip in ips:
                url = f"{scheme}://{ip}:{port}"
                buf = io.BytesIO()
                segno.make(url, error="m").save(buf, kind="svg", scale=6, border=2)
                addresses.append({"ip": ip, "url": url, "qr_svg": buf.getvalue().decode()})
        # During stopping, enabled=false was already persisted (or
        # the save failed, flagged by settings_saved=false); never
        # report saved_enabled=true mid-stop. When fully stopped it
        # reports the persisted autostart intent truthfully.
        saved_enabled = saved["enabled"] and state != "stopping"
        warning = (
            HTTPS_WARNING
            if https_running or (not running and saved["https"])
            else HTTP_WARNING
        )
        return {
            "state": state,
            "state_version": state_version,
            "starting": state == "starting",
            "stopping": state == "stopping",
            "enabled": running,
            "running": running,
            "host": "0.0.0.0" if running else None,
            "port": port,
            "saved_enabled": saved_enabled,
            "saved_port": saved["port"],
            "https": https_running,
            "saved_https": saved["https"],
            "scheme": ("https" if https_running else "http")
            if running
            else ("https" if saved["https"] else "http"),
            "cert_fingerprint": fingerprint,
            "settings_saved": settings_saved,
            "started_at": started_at,
            "last_error": last_error,
            "env_lan_mode": os.environ.get("NEXUS_LAN") == "1",
            "lan_ips": ips,
            "addresses": addresses,
            "urls": [a["url"] for a in addresses],
            "http_warning": warning,
            "warnings": [warning, SAME_NETWORK_WARNING, NO_FORWARDING_WARNING],
            "firewall_guidance": firewall_guidance(port or saved["port"]),
        }


manager = LanServerManager()
