"""Regressions from the 2026-12-30 12:54 real-use backend sweep.

- A password registered in composed (NFC) form refused the same visible
  password sent decomposed (NFD, as some devices/keyboards produce):
  login returned 401. Passwords are now NFC-normalized at hash and
  verify time, with a raw-form fallback for pre-fix hashes.
- HEAD on any GET endpoint (incl. /health) returned 405, breaking
  uptime/LAN health probes and `curl -I`. HEAD now answers like GET
  with an empty body.
- Visual-memory images ignored Range/If-None-Match and carried no
  ETag/Cache-Control, so the phone gallery re-downloaded the whole
  image every view; a double-extension upload name ("photo.png.exe")
  was stored as "photo.png.png".
"""

import base64
import unicodedata
import uuid

import bcrypt

from app.auth import get_password_hash, verify_password

def _make_png() -> bytes:
    # Structurally valid PNG (IHDR + tEXt padding + IEND): visual
    # memory now refuses magic-only/truncated images (sweep
    # 2026-12-31 07:54), so the old magic+zeros fixture is invalid.
    import struct
    import zlib

    def chunk(kind: bytes, data: bytes) -> bytes:
        return (
            struct.pack(">I", len(data))
            + kind
            + data
            + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)
        )

    ihdr = struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0)
    idat = zlib.compress(b"\x00\x00\x00\x00")
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", ihdr)
        + chunk(b"tEXt", b"pad\x00" + b"x" * 500)
        + chunk(b"IDAT", idat)
        + chunk(b"IEND", b"")
    )


PNG = _make_png()


def _register(client, password="password123"):
    email = f"s1254-{uuid.uuid4().hex[:10]}@example.com"
    r = client.post("/auth/register", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    return email, {"Authorization": f"Bearer {r.json()['access_token']}"}


def test_password_nfc_nfd_equivalent(client):
    composed = "pässwörd-üñïçødé-123"
    decomposed = unicodedata.normalize("NFD", composed)
    assert composed != decomposed
    email, _ = _register(client, composed)
    r = client.post("/auth/login", data={"username": email, "password": decomposed})
    assert r.status_code == 200, r.text
    # And the reverse: register decomposed, log in composed.
    email2, _ = _register(client, decomposed)
    r = client.post("/auth/login", data={"username": email2, "password": composed})
    assert r.status_code == 200, r.text


def test_verify_password_legacy_nfd_hash_still_works():
    decomposed = unicodedata.normalize("NFD", "pässwörd-12345")
    legacy = bcrypt.hashpw(decomposed.encode(), bcrypt.gensalt(rounds=4)).decode()
    assert verify_password(decomposed, legacy)
    # New hashes are over the NFC form and verify from either form.
    new = get_password_hash(decomposed)
    assert verify_password(decomposed, new)
    assert verify_password(unicodedata.normalize("NFC", decomposed), new)
    assert not verify_password("wrong-password", new)


def test_head_behaves_like_get_without_body(client):
    _, headers = _register(client)
    for path, hdrs in [("/health", {}), ("/companies", headers), ("/auth/me", headers)]:
        get = client.get(path, headers=hdrs)
        head = client.head(path, headers=hdrs)
        assert get.status_code == 200, path
        assert head.status_code == 200, (path, head.status_code)
        assert head.content == b"", path
    # HEAD on an unknown route stays 404, unauthenticated stays 401.
    assert client.head("/no-such-route-1254").status_code == 404
    assert client.head("/companies").status_code == 401


def test_visual_memory_etag_range_and_filename(client, monkeypatch, tmp_path):
    monkeypatch.setenv("NEXUS_DATA_DIR", str(tmp_path))
    _, headers = _register(client)
    cid = client.post("/companies", json={"name": "VM1254"}, headers=headers).json()["id"]
    r = client.post(
        f"/companies/{cid}/visual-memories",
        json={
            "caption": "probe",
            "file_name": "résumé.photo.png.exe",
            "content_base64": base64.b64encode(PNG).decode(),
        },
        headers=headers,
    )
    assert r.status_code == 201, r.text
    vm = r.json()
    assert vm["file_name"].endswith(".png") and ".png.png" not in vm["file_name"]
    assert ".exe" not in vm["file_name"]

    img = client.get(vm["image_url"], headers=headers)
    assert img.status_code == 200 and img.content == PNG
    etag = img.headers["etag"]
    assert "private" in img.headers["cache-control"]

    cond = client.get(vm["image_url"], headers={**headers, "If-None-Match": etag})
    assert cond.status_code == 304 and cond.content == b""

    part = client.get(vm["image_url"], headers={**headers, "Range": "bytes=0-99"})
    assert part.status_code == 206 and part.content == PNG[:100]
    assert part.headers["content-range"] == f"bytes 0-99/{len(PNG)}"

    suffix = client.get(vm["image_url"], headers={**headers, "Range": "bytes=-10"})
    assert suffix.status_code == 206 and suffix.content == PNG[-10:]

    beyond = client.get(
        vm["image_url"], headers={**headers, "Range": f"bytes={len(PNG) + 5}-"}
    )
    assert beyond.status_code == 416
    assert beyond.headers["content-range"] == f"bytes */{len(PNG)}"

    # Auth still applies to conditional/range requests.
    assert client.get(vm["image_url"], headers={"Range": "bytes=0-9"}).status_code == 401
