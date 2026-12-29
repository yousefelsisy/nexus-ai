"""Regressions from the 2026-12-29 08:54 real-use backend sweep.

The earlier sweep had never actually executed ``code.execute``
(the grant was created with filesystem/web-style
``{"access": "full"}`` constraints, which are 422 by design).
Executing it for real showed two escapes from the sandbox policy
that every other tool enforces:

1. Sandboxed code could open a socket to loopback/private
   addresses -- it fetched the app's own loopback API even though
   ``web.fetch`` blocks non-public addresses even under a full
   grant. The sandbox audit hook now refuses connect/sendto to
   nonpublic hosts (same ranges as ``app.netenv``), Unix sockets,
   and non-loopback binds; public addresses stay reachable.
2. ``ctypes.CDLL("libc.so.6").fopen(...)`` read straight past the
   audit hook's ``open()`` credential-file check. Loading native
   libraries (``ctypes.dlopen`` with a name) and resolving native
   symbols (``ctypes.dlsym``, incl. ``ctypes.pythonapi``) are now
   refused. A prebuilt native extension smuggled in as bytes can
   still bypass process isolation, which is why granting
   ``code.execute`` stays instance-admin-only.
"""

from app.tools.sandbox import run_python_sandboxed


def _run(code):
    return run_python_sandboxed(code, timeout_s=10)


def test_sandbox_normal_code_and_common_imports_still_work():
    r = _run(
        "import json, sqlite3, ssl, urllib.request, uuid, hashlib\n"
        "print(40 + 2, uuid.uuid4().version)"
    )
    assert r["exit_code"] == 0, r["stderr"]
    assert "42 4" in r["stdout"]


def test_sandbox_socket_to_loopback_blocked():
    r = _run(
        "import socket\n"
        "s = socket.create_connection(('127.0.0.1', 9), 3)\n"
        "print('connected')"
    )
    assert r["exit_code"] != 0
    assert "connected" not in r["stdout"]
    assert "private/loopback" in r["stderr"]


def test_sandbox_socket_to_localhost_and_metadata_blocked():
    for host in ("localhost", "169.254.169.254", "2130706433", "10.0.0.5"):
        r = _run(
            "import socket\n"
            f"s = socket.create_connection(({host!r}, 80), 3)\n"
            "print('connected')"
        )
        assert r["exit_code"] != 0, host
        assert "connected" not in r["stdout"], host


def test_sandbox_unix_socket_and_wildcard_bind_blocked():
    r = _run(
        "import socket\n"
        "s = socket.socket(socket.AF_UNIX)\n"
        "s.connect('/tmp/whatever.sock')"
    )
    assert r["exit_code"] != 0
    assert "Unix sockets" in r["stderr"]

    r = _run("import socket\ns = socket.socket()\ns.bind(('0.0.0.0', 0))\nprint('bound')")
    assert r["exit_code"] != 0
    assert "bound" not in r["stdout"]

    # Loopback bind (local test servers) stays allowed.
    r = _run(
        "import socket\ns = socket.socket()\ns.bind(('127.0.0.1', 0))\nprint('bound')"
    )
    assert r["exit_code"] == 0, r["stderr"]
    assert "bound" in r["stdout"]


def test_sandbox_ctypes_native_calls_blocked():
    r = _run(
        "import ctypes\n"
        "libc = ctypes.CDLL('libc.so.6')\n"
        "print(libc.fopen)"
    )
    assert r["exit_code"] != 0
    assert "native" in r["stderr"]

    r = _run("import ctypes\nprint(ctypes.pythonapi.Py_GetVersion)")
    assert r["exit_code"] != 0
    assert "native" in r["stderr"]
