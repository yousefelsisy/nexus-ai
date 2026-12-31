"""Sandboxed Python execution with resource limits.

Process-level isolation using rlimits and subprocess.
NOTE: This provides process-level isolation only. The child's audit
hook blocks credential files, child processes, ctypes native calls,
and connections to loopback/private/link-local addresses (public
network stays reachable, matching the web tools' SSRF policy), but
it is not a container: a prebuilt native extension smuggled in as
bytes could still bypass it, which is why granting code.execute
stays instance-admin-only.
"""

import json
import os
import re
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path

try:
    import resource

    HAS_RESOURCE = True
except ImportError:
    HAS_RESOURCE = False


def _blocked_paths() -> dict:
    """Paths sandboxed code must never open, mirroring the
    filesystem-tool policy in app.tools.permissions: credential
    files anywhere, sensitive directories (~/.ssh, ~/.aws, the
    app's secret/data dirs), and the application database.
    Managed project folders stay usable. Computed in the parent
    because the child's HOME is the sandbox workdir."""
    home = Path.home()
    dirs = [
        home / ".ssh", home / ".nexus-ai", home / ".aws",
        home / ".gnupg", home / ".kube", home / ".docker",
        # /proc/<pid>/environ leaks the parent server environment;
        # /dev holds raw disks (sweep 2026-12-31 07:54 backend).
        Path("/proc"), Path("/sys"), Path("/dev"),
    ]
    for env in ("NEXUS_SECRET_DIR", "NEXUS_DATA_DIR"):
        if os.environ.get(env):
            dirs.append(Path(os.environ[env]).expanduser())
    files: list[Path] = []
    try:
        from urllib.parse import unquote

        from app.config import settings

        m = re.match(r"sqlite(?:\+aiosqlite)?:///(.+)", settings.DATABASE_URL or "")
        if m and m.group(1) != ":memory:":
            db = Path(unquote(m.group(1))).expanduser().resolve()
            files = [db, Path(str(db) + "-wal"), Path(str(db) + "-shm")]
    except Exception:
        pass
    projects = Path(
        os.environ.get("NEXUS_PROJECTS_DIR") or home / ".nexus-ai" / "projects"
    ).expanduser().resolve()
    return {
        "dirs": [str(d.resolve()) for d in dirs],
        "files": [str(f) for f in files],
        "projects": str(projects),
    }


# Child-side wrapper: installs an audit hook (which user code
# cannot remove) before executing the submitted code, so
# code.execute cannot simply open() the credential files and
# secret directories that every other tool keeps blocked even
# under a full grant. Child processes are refused for the same
# reason (a fresh interpreter would not carry the hook), ctypes
# native calls are refused (libc fopen read straight past the
# open() check -- verified live 2026-12-29), and socket
# connections to loopback/private/link-local addresses are refused
# (sandboxed code reached the app's own loopback API even though
# web.fetch blocks it; public addresses stay reachable, same
# policy as app.netenv). This is defence in depth on top of
# process isolation, not a container: a prebuilt native extension
# smuggled in as bytes can still bypass it, which is why granting
# code.execute stays instance-admin-only.
_WRAPPER = r"""
import ipaddress, json, os, re, socket, sys
from pathlib import Path

_cfg = json.loads(sys.argv[2])
_blocked_dirs = [Path(d) for d in _cfg["dirs"]]
_blocked_files = {Path(f) for f in _cfg["files"]}
_projects = Path(_cfg["projects"])

def _is_credential(name):
    return (
        name in ("jwt.secret", "secrets.json", "secret.key", ".env",
                 ".npmrc", ".netrc", ".pypirc", ".git-credentials",
                 ".dockercfg", "credentials")
        or name.startswith((".env.", "credentials"))
        or re.search(r"(^|[._-])secrets?([._-]|$)", name)
        or re.search(r"(^|[._-])passwords?([._-]|$)", name)
        or name.endswith((".pem", ".key", ".keystore", ".pfx", ".p12"))
        or name.startswith(("id_rsa", "id_ed25519", "id_ecdsa"))
    )

# Same nonpublic ranges as app.netenv (deliberately not
# "not ip.is_global": 198.18.0.0/15 fake-IP proxies must keep
# working for public names).
_NONPUBLIC = [ipaddress.ip_network(n) for n in (
    "0.0.0.0/8", "10.0.0.0/8", "127.0.0.0/8", "169.254.0.0/16",
    "172.16.0.0/12", "192.168.0.0/16", "::1/128", "::/128",
    "fc00::/7", "fe80::/10",
    # IPv4-mapped (all of it: the OS connects ::ffff:127.0.0.1 to
    # loopback, and plain IPv4 stays available for public targets),
    # IPv4-compatible/reserved ::/96 (covers :: unspecified and
    # ::127.0.0.1), and local-use NAT64. These matched no net above
    # (version mismatch / is_global=True), so sandboxed code
    # connected to ::ffff:127.0.0.1 and :: past the guard
    # (sweep 2026-12-31 08:44 backend).
    "::ffff:0:0/96", "::/96", "64:ff9b:1::/48")]

_NAT64_WELL_KNOWN = ipaddress.ip_network("64:ff9b::/96")

def _embedded_ipv4(ip):
    if ip.version != 6:
        return None
    if ip.ipv4_mapped is not None:
        return ip.ipv4_mapped
    if ip in _NAT64_WELL_KNOWN:
        return ipaddress.ip_address(int(ip) & 0xFFFFFFFF)
    if ip.sixtofour is not None:
        return ip.sixtofour
    if ip.teredo is not None:
        return ip.teredo[1]
    return None

def _ip_nonpublic(ip):
    if any(ip.version == net.version and ip in net for net in _NONPUBLIC):
        return True
    embedded = _embedded_ipv4(ip)
    if embedded is not None and not embedded.is_global:
        # 198.18.0.0/15 fake-IP answers stay reachable, as above.
        return embedded not in ipaddress.ip_network("198.18.0.0/15")
    return False

def _literal_ip(host):
    try:
        return ipaddress.ip_address(host)
    except ValueError:
        pass
    # inet_aton forms (2130706433, 0x7f000001, 0177.0.0.1, 127.1)
    if host and all(c in "0123456789abcdefx." for c in host.lower()):
        try:
            return ipaddress.ip_address(socket.inet_aton(host))
        except OSError:
            return None
    return None

def _host_nonpublic(host):
    host = (host or "").lower().rstrip(".")
    if not host or host == "localhost" or host.endswith((".localhost", ".local", ".internal")):
        return True
    ip = _literal_ip(host)
    if ip is not None:
        return _ip_nonpublic(ip)
    # Hostname: block if any answer is nonpublic (DNS-based SSRF).
    # Resolution failure lets the real connect fail on its own.
    try:
        infos = socket.getaddrinfo(host, None)
    except OSError:
        return False
    for info in infos:
        try:
            if _ip_nonpublic(ipaddress.ip_address(info[4][0])):
                return True
        except ValueError:
            continue
    return False

def _check_socket_address(address):
    # AF_UNIX paths (docker.sock & friends) are never legitimate here.
    if isinstance(address, (str, bytes)):
        raise PermissionError("Sandboxed code cannot use Unix sockets")
    if isinstance(address, tuple) and address:
        host = address[0]
        if isinstance(host, bytes):
            host = os.fsdecode(host)
        if isinstance(host, str) and _host_nonpublic(host):
            raise PermissionError(
                "Sandboxed code cannot connect to private/loopback addresses")

_in_check = False

def _check_path(raw):
    # Shared by the open hook, the os.* path-operation audit
    # events, and the stat/access wrappers below: listing,
    # stat-ing, renaming, chmod-ing or deleting inside a
    # sensitive directory leaked filenames/metadata and even
    # mutated the secret dir when only open() was blocked
    # (verified live 2026-12-30 20:54 sweep).
    global _in_check
    if isinstance(raw, bytes):
        raw = os.fsdecode(raw)
    if hasattr(raw, "__fspath__"):
        raw = os.fsdecode(raw)
    if not isinstance(raw, str) or not raw:
        return
    _in_check = True
    try:
        path = Path(raw).expanduser().resolve()
    except Exception:
        return
    finally:
        _in_check = False
    if _is_credential(path.name.lower()) or path in _blocked_files:
        raise PermissionError(
            f"Sandboxed code cannot access credential file: {path.name}")
    in_projects = path == _projects or _projects in path.parents
    for d in _blocked_dirs:
        if path == d or d in path.parents:
            if in_projects and d in (_projects, *_projects.parents):
                continue
            raise PermissionError(
                "Sandboxed code cannot access files in a sensitive directory")

# Audit events carrying one path (first arg) or two (src, dst).
_PATH_EVENTS_1 = frozenset((
    "os.listdir", "os.scandir", "os.mkdir", "os.remove", "os.rmdir",
    "os.chmod", "os.chown", "os.chdir", "os.truncate", "os.utime",
    "os.listxattr", "os.getxattr", "os.setxattr", "os.removexattr",
    "shutil.rmtree"))
_PATH_EVENTS_2 = frozenset(("os.rename", "os.link", "os.symlink"))

def _hook(event, args):
    if event in ("subprocess.Popen", "os.system", "os.exec", "os.posix_spawn"):
        raise PermissionError("Sandboxed code cannot start child processes")
    if event == "ctypes.dlopen" and args and args[0]:
        raise PermissionError("Sandboxed code cannot load native libraries")
    if event == "ctypes.dlsym":
        raise PermissionError("Sandboxed code cannot call native functions")
    if event in ("socket.connect", "socket.sendto", "socket.sendmsg") and len(args) > 1:
        _check_socket_address(args[1])
        return
    if event == "socket.bind" and len(args) > 1:
        # Listening is fine on loopback only; binding all interfaces
        # would expose a service on the LAN for the run's lifetime.
        address = args[1]
        if isinstance(address, (str, bytes)):
            raise PermissionError("Sandboxed code cannot use Unix sockets")
        host = address[0] if isinstance(address, tuple) and address else ""
        if isinstance(host, bytes):
            host = os.fsdecode(host)
        ip = _literal_ip(host) if isinstance(host, str) and host else None
        if not (ip is not None and ip.is_loopback):
            raise PermissionError("Sandboxed code can only bind loopback")
        return
    if event == "open" and args:
        _check_path(args[0])
        return
    if event in _PATH_EVENTS_1 and args:
        _check_path(args[0])
        return
    if event in _PATH_EVENTS_2 and len(args) > 1:
        _check_path(args[0])
        _check_path(args[1])
        return

with open(sys.argv[1], encoding="utf-8") as _f:
    _code = _f.read()

# stat/lstat/access/readlink/mknod/mkfifo raise no audit event,
# so wrap them with the same path check (defence in depth; the
# _in_check guard keeps Path.resolve() inside the check from
# recursing through the wrappers).
def _wrap_path_fn(_orig):
    def _wrapped(_path=None, *a, **kw):
        if not _in_check and _path is not None:
            _check_path(_path)
        return _orig(_path, *a, **kw) if _path is not None else _orig(*a, **kw)
    return _wrapped

for _name in ("stat", "lstat", "access", "readlink", "mknod", "mkfifo"):
    if hasattr(os, _name):
        setattr(os, _name, _wrap_path_fn(getattr(os, _name)))

sys.addaudithook(_hook)
exec(compile(_code, "<code.execute>", "exec"), {"__name__": "__main__", "__file__": sys.argv[1]})
"""


def run_python_sandboxed(
    code: str,
    timeout_s: float = 5.0,
    cpu_s: float = 5.0,
    mem_mb: int = 256,
    workdir: str | None = None,
) -> dict:
    """
    Execute Python code in a sandboxed subprocess with resource limits.

    Args:
        code: Python code to execute
        timeout_s: Wall-clock timeout in seconds
        cpu_s: CPU time limit in seconds
        mem_mb: Memory limit in megabytes
        workdir: Working directory (defaults to temp directory)

    Returns:
        Dict with: stdout, stderr, exit_code, timed_out (bool)
    """
    if workdir is None:
        workdir = tempfile.mkdtemp(prefix="nexus_sandbox_")

    workdir_path = Path(workdir)
    workdir_path.mkdir(parents=True, exist_ok=True)

    # Write code to a file
    code_file = workdir_path / "script.py"
    code_file.write_text(code, encoding="utf-8")

    # Minimal environment - no secrets, minimal PATH
    env = {
        "PATH": "/usr/bin:/bin",
        "PYTHONPATH": "",
        "HOME": str(workdir_path),
        "TMPDIR": str(workdir_path),
        "PYTHONUNBUFFERED": "1",
    }

    # Preexec function to set resource limits
    def set_limits():
        if not HAS_RESOURCE:
            return

        try:
            # CPU time limit (seconds)
            resource.setrlimit(resource.RLIMIT_CPU, (int(cpu_s), int(cpu_s) + 1))
            # Virtual memory limit (bytes)
            mem_bytes = mem_mb * 1024 * 1024
            resource.setrlimit(resource.RLIMIT_AS, (mem_bytes, mem_bytes))
            # File size limit
            resource.setrlimit(resource.RLIMIT_FSIZE, (mem_bytes, mem_bytes))
            # Open file descriptors
            resource.setrlimit(resource.RLIMIT_NOFILE, (64, 64))
            # Number of processes
            resource.setrlimit(resource.RLIMIT_NPROC, (1, 1))
        except Exception:
            # If we can't set limits, continue anyway (best effort)
            pass

    # Create a new process group to allow killing the whole tree
    start_new_session = True

    start_time = time.monotonic()
    timed_out = False

    try:
        proc = subprocess.Popen(
            [
                sys.executable, "-I", "-c", _WRAPPER,
                str(code_file), json.dumps(_blocked_paths()),
            ],
            cwd=workdir,
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            start_new_session=start_new_session,
            preexec_fn=set_limits if HAS_RESOURCE and os.name != "nt" else None,
        )

        # Stream output with a hard cap: communicate() would buffer a
        # print loop's entire output in memory before any cap applies.
        _cap = 200_000
        _bufs: dict[str, bytearray] = {"stdout": bytearray(), "stderr": bytearray()}

        def _drain(stream, key):
            try:
                while True:
                    chunk = stream.read(65536)
                    if not chunk:
                        break
                    if len(_bufs[key]) < _cap:
                        _bufs[key].extend(chunk[: _cap - len(_bufs[key])])
            except (OSError, ValueError):
                pass

        import threading as _threading

        _threads = [
            _threading.Thread(target=_drain, args=(proc.stdout, "stdout"), daemon=True),
            _threading.Thread(target=_drain, args=(proc.stderr, "stderr"), daemon=True),
        ]
        for _t in _threads:
            _t.start()
        try:
            exit_code = proc.wait(timeout=timeout_s)
        except subprocess.TimeoutExpired:
            if start_new_session and hasattr(os, "killpg"):
                try:
                    os.killpg(proc.pid, signal.SIGKILL)
                except (ProcessLookupError, PermissionError):
                    proc.kill()
            else:
                proc.kill()
            proc.wait()
            exit_code = -1
            timed_out = True
        for _t in _threads:
            _t.join(timeout=2)
        stdout = bytes(_bufs["stdout"])
        stderr = bytes(_bufs["stderr"])

    except Exception as e:
        return {
            "stdout": "",
            "stderr": f"Sandbox execution failed: {e}",
            "exit_code": -1,
            "timed_out": False,
        }

    duration_ms = int((time.monotonic() - start_time) * 1000)
    if workdir_path.name.startswith("nexus_sandbox_"):
        import shutil as _shutil

        _shutil.rmtree(workdir_path, ignore_errors=True)

    return {
        "stdout": stdout.decode("utf-8", errors="replace") if stdout else "",
        "stderr": stderr.decode("utf-8", errors="replace") if stderr else "",
        "exit_code": exit_code,
        "timed_out": timed_out,
        "duration_ms": duration_ms,
    }
