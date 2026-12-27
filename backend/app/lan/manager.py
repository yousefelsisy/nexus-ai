"""LAN server lifecycle: persisted settings + a stoppable uvicorn
listener (own thread, lifespan off — the primary server already ran
startup) serving the same FastAPI app on 0.0.0.0:<chosen port>.

Security posture (unchanged from the existing LAN mode):
- Off by default; only an explicit admin action starts it.
- Private-LAN URLs only in status/QR; the app's Host guard, auth and
  login rate limiting apply exactly as on loopback.
- Plain HTTP with an explicit warning. No port forwarding, no UPnP,
  no firewall changes are ever made by this code — guidance strings
  only, the owner clicks Allow themselves.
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
    "trust (your home), never on cafe/public Wi-Fi."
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
    """Saved {enabled, port}; defaults (off, 8000) on missing/corrupt."""
    try:
        raw = json.loads(settings_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"enabled": False, "port": DEFAULT_PORT}
    if not isinstance(raw, dict):
        return {"enabled": False, "port": DEFAULT_PORT}
    return {
        "enabled": raw.get("enabled") is True,
        "port": _valid_port(raw.get("port")) or DEFAULT_PORT,
    }


def save_settings(enabled: bool, port: int) -> bool:
    """Atomically persist settings. False (logged) if the disk refuses;
    the running state is never silently rolled back over a save error."""
    path = settings_path()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".json.tmp")
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump({"enabled": bool(enabled), "port": int(port)}, fh)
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
    """Owns at most one extra uvicorn listener for this process."""

    def __init__(self):
        self._lock = threading.Lock()
        self._server = None
        self._thread: threading.Thread | None = None
        self._port: int | None = None
        self._started_at: datetime | None = None
        self._last_error: str | None = None
        self._settings_saved = True

    @property
    def running(self) -> bool:
        return bool(
            self._thread and self._thread.is_alive() and self._server and self._server.started
        )

    @property
    def port(self) -> int | None:
        return self._port if self.running else None

    def start(self, app, port: int) -> dict:
        """Start serving `app` on 0.0.0.0:port. Idempotent for the same
        port; AlreadyRunningError for a different one (explicit stop
        first, so connected devices are never silently moved);
        PortInUseError with a suggested free port when occupied."""
        port = _valid_port(port)
        if port is None:
            raise ValueError(f"Port must be between {MIN_PORT} and {MAX_PORT}")
        with self._lock:
            if self.running:
                if self._port == port:
                    # Re-persist: if the settings file was deleted or
                    # corrupted while running, autostart must still
                    # resume a server the owner left enabled.
                    self._settings_saved = save_settings(True, port)
                    return self.status()
                raise AlreadyRunningError(self._port)
            self._clear_dead_locked()
            if not _port_free(port):
                self._last_error = f"Port {port} is already in use"
                raise PortInUseError(port)

            import uvicorn

            config = uvicorn.Config(
                app,
                host="0.0.0.0",
                port=port,
                log_level="warning",
                access_log=False,
                # The primary server already ran startup (DB, scheduler,
                # resume). A second lifespan would duplicate all of it.
                lifespan="off",
            )
            server = uvicorn.Server(config)
            failure: list[BaseException] = []

            def _run():
                try:
                    server.run()
                except BaseException as exc:  # uvicorn raises SystemExit on bind failure
                    failure.append(exc)

            thread = threading.Thread(target=_run, name=f"nexus-lan-{port}", daemon=True)
            self._server, self._thread, self._port = server, thread, port
            thread.start()

            deadline = time.monotonic() + 10
            while time.monotonic() < deadline:
                if server.started:
                    break
                if not thread.is_alive():
                    break
                time.sleep(0.02)

            if not (thread.is_alive() and server.started):
                error = str(failure[0]) if failure else "server did not start"
                self._clear_dead_locked()
                if not _port_free(port):  # lost the race for the port
                    self._last_error = f"Port {port} is already in use"
                    raise PortInUseError(port)
                self._last_error = error
                raise RuntimeError(f"Could not start LAN server on port {port}: {error}")

            self._started_at = datetime.now(UTC).replace(tzinfo=None)
            self._last_error = None
            self._settings_saved = save_settings(True, port)
            logger.info("lan_server_started", port=port)
            return self.status()

    def stop(self) -> dict:
        """Stop the listener (idempotent) and persist enabled=false,
        keeping the chosen port for next time."""
        with self._lock:
            was_running = self.running
            port = self._port or load_settings()["port"]
            if self._server is not None and self._thread is not None and self._thread.is_alive():
                self._server.should_exit = True
                self._thread.join(timeout=5)
                if self._thread.is_alive():
                    self._server.force_exit = True
                    self._thread.join(timeout=2)
            if self._thread is not None and self._thread.is_alive():
                self._last_error = "LAN server did not stop cleanly"
                logger.warning("lan_server_stop_timeout", port=port)
                return self.status()
            self._clear_dead_locked()
            # Persist only a real transition (or clearing a stale
            # enabled=true after a crash): an idempotent stop on a
            # never-started server must not create the settings file.
            if was_running or load_settings()["enabled"]:
                self._settings_saved = save_settings(False, port)
            if was_running:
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
            self.start(app, saved["port"])
            return True
        except Exception as exc:
            self._last_error = str(exc)
            logger.warning("lan_server_autostart_failed", port=saved["port"], error=str(exc))
            return False

    def _clear_dead_locked(self):
        self._server = None
        self._thread = None
        self._port = None
        self._started_at = None

    def status(self) -> dict:
        saved = load_settings()
        running = self.running
        port = self._port if running else None
        addresses = []
        ips = lan_ipv4_addresses()
        if running:
            for ip in ips:
                url = f"http://{ip}:{port}"
                buf = io.BytesIO()
                segno.make(url, error="m").save(buf, kind="svg", scale=6, border=2)
                addresses.append({"ip": ip, "url": url, "qr_svg": buf.getvalue().decode()})
        return {
            "enabled": running,
            "running": running,
            "host": "0.0.0.0" if running else None,
            "port": port,
            "saved_enabled": saved["enabled"],
            "saved_port": saved["port"],
            "settings_saved": self._settings_saved,
            "started_at": self._started_at if running else None,
            "last_error": self._last_error,
            "env_lan_mode": os.environ.get("NEXUS_LAN") == "1",
            "lan_ips": ips,
            "addresses": addresses,
            "urls": [a["url"] for a in addresses],
            "http_warning": HTTP_WARNING,
            "warnings": [HTTP_WARNING, SAME_NETWORK_WARNING, NO_FORWARDING_WARNING],
            "firewall_guidance": firewall_guidance(port or saved["port"]),
        }


manager = LanServerManager()
