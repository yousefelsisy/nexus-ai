"""Hourly real-use sweep 2026-12-30 20:54 (backend).

code.execute's sandbox audit hook blocked only open(), so
sandboxed code could list/stat/rename/chmod/delete inside the
secret directory and ~/.ssh (filenames and metadata leaked,
mutations succeeded). Path operations now share the open()
check.
"""

from app.tools.sandbox import run_python_sandboxed


def test_sandbox_blocks_path_ops_on_sensitive_dirs(tmp_path, monkeypatch):
    secret_dir = tmp_path / "vault"
    secret_dir.mkdir()
    (secret_dir / "secrets.json").write_text("{}")
    monkeypatch.setenv("NEXUS_SECRET_DIR", str(secret_dir))
    code = f"""
import os
from pathlib import Path
print("math", 6 * 7)
targets = [
    ("listdir", lambda: os.listdir({str(secret_dir)!r})),
    ("scandir", lambda: list(os.scandir({str(secret_dir)!r}))),
    ("stat", lambda: os.stat({str(secret_dir / 'secrets.json')!r})),
    ("access", lambda: os.access(
        {str(secret_dir / 'secrets.json')!r}, os.R_OK)),
    ("mkdir", lambda: os.mkdir({str(secret_dir / 'x')!r})),
    ("rename", lambda: os.rename(
        {str(secret_dir / 'secrets.json')!r},
        {str(secret_dir / 'y')!r})),
    ("chmod", lambda: os.chmod(
        {str(secret_dir / 'secrets.json')!r}, 0o777)),
    ("chdir", lambda: os.chdir({str(secret_dir)!r})),
    ("truncate", lambda: os.truncate(
        {str(secret_dir / 'secrets.json')!r}, 0)),
    ("remove", lambda: os.remove({str(secret_dir / 'secrets.json')!r})),
]
for label, fn in targets:
    try:
        fn()
        print(label, "ALLOWED")
    except PermissionError:
        print(label, "BLOCKED")
Path("ok.txt").write_text("hi")
print("legit", os.stat("ok.txt").st_size, sorted(os.listdir(".")))
"""
    result = run_python_sandboxed(code)
    out = result["stdout"]
    assert "math 42" in out
    assert "ALLOWED" not in out, out
    assert out.count("BLOCKED") == 10, out
    assert "legit 2" in out
    # Nothing mutated.
    assert (secret_dir / "secrets.json").read_text() == "{}"
    assert not (secret_dir / "x").exists()
