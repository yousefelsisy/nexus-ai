"""Sandboxed Python execution with resource limits.

Process-level isolation using rlimits and subprocess.
NOTE: This provides process-level isolation only. Network access is not
guaranteed to be blocked at the process level on all platforms.
For stronger isolation, consider container-based sandboxing (future phase).
"""

import os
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
            [sys.executable, "-I", "-c", code],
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
