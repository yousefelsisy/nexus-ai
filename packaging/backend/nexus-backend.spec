# PyInstaller spec for the NEXUS AI backend sidecar (Phase 8).
# Build:  pyinstaller packaging/backend/nexus-backend.spec --noconfirm \
#           --distpath desktop/sidecar
# Produces a single-file executable: nexus-backend(.exe)
import os

ROOT = os.path.abspath(os.path.join(SPECPATH, "..", ".."))
BACKEND = os.path.join(ROOT, "backend")

a = Analysis(
    [os.path.join(SPECPATH, "nexus_backend.py")],
    pathex=[BACKEND],
    binaries=[],
    datas=[],
    hiddenimports=[
        "uvicorn.logging",
        "uvicorn.loops.auto",
        "uvicorn.protocols.http.auto",
        "uvicorn.protocols.websockets.auto",
        "uvicorn.lifespan.on",
        "aiosqlite",
        "sqlalchemy.dialects.sqlite.aiosqlite",
        "passlib.handlers.bcrypt",
        "jose.backends.cryptography_backend",
        "email_validator",
        "multipart",
    ],
    hookspath=[],
    runtime_hooks=[],
    excludes=["tkinter", "matplotlib", "pytest"],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="nexus-backend",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=True,
    disable_windowed_traceback=False,
)
