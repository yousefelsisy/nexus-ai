"""Sweep 2026-12-31 08:36 backend regressions (continuation).

1. Skill size cap depended on the door: manual create/patch capped
   instructions at 200k characters, markdown/GitHub/ZIP/marketplace
   imports stored up to ~1M. One stored cap everywhere now.
2. Visual memories could never be deleted (DELETE 404'd).
3. provider_model_id stored zero-width/NBSP invisibles inside the
   id and sent them to the provider.
4. Company (display) names stored BOM and soft hyphen, making
   invisible twins; legit Arabic/emoji-ZWJ/Persian-ZWNJ names pass.
5. Provider status "error" still executed, and the probe never
   recorded active/error. Error now blocks with a recovery message,
   untested still runs (first use), probe maintains the flag.
"""

import base64
import io
import uuid
import zipfile

PNG_1X1 = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8Xw8AAwMCAO+ip1sAAAAASUVORK5CYII="
)


def _auth(client, tag="sweep0836"):
    email = f"{tag}-{uuid.uuid4().hex[:8]}@example.com"
    client.post("/auth/register", json={"email": email, "password": "password123"})
    login = client.post(
        "/auth/login", data={"username": email, "password": "password123"}
    )
    return {"Authorization": f"Bearer {login.json()['access_token']}"}


def _company(client, headers, name="Sweep Co"):
    return client.post(
        "/companies", json={"name": name}, headers=headers
    ).json()["id"]


# --- 1. unified skill cap -------------------------------------------------


def test_skill_import_cap_matches_manual_cap(client):
    headers = _auth(client)
    company_id = _company(client, headers)
    big = "y" * 200_001
    r = client.post(
        "/skills/import",
        json={
            "company_id": company_id,
            "kind": "markdown",
            "content": f"---\nname: BigMd\n---\n{big}",
        },
        headers=headers,
    )
    assert r.status_code == 422, r.text
    assert "200000" in r.text
    # Exactly at the cap imports and stores in full.
    r = client.post(
        "/skills/import",
        json={
            "company_id": company_id,
            "kind": "markdown",
            "content": "---\nname: ExactMd\n---\n" + "y" * 200_000,
        },
        headers=headers,
    )
    assert r.status_code == 201, r.text
    assert len(r.json()["instructions"]) == 200_000
    # ZIP door, same cap.
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("SKILL.md", "# BigZip\n" + "z" * 300_000)
    r = client.post(
        f"/skills/import-zip?company_id={company_id}",
        files={"file": ("s.zip", buf.getvalue(), "application/zip")},
        headers=headers,
    )
    assert r.status_code == 422, r.text
    # Description cap unified too (manual: 2000).
    r = client.post(
        "/skills/import",
        json={
            "company_id": company_id,
            "kind": "markdown",
            "content": "---\nname: DescBig\ndescription: "
            + "d" * 2001
            + "\n---\ndo things",
        },
        headers=headers,
    )
    assert r.status_code == 422, r.text


# --- 2. visual memory delete ----------------------------------------------


def test_visual_memory_delete_permissions_and_freeze(client, monkeypatch, tmp_path):
    monkeypatch.setenv("NEXUS_DATA_DIR", str(tmp_path))
    headers = _auth(client)
    company_id = _company(client, headers)
    payload = {
        "caption": "pic",
        "content_base64": base64.b64encode(PNG_1X1).decode(),
        "file_name": "a.png",
    }
    created = client.post(
        f"/companies/{company_id}/visual-memories", json=payload, headers=headers
    )
    assert created.status_code == 201, created.text
    memory_id = created.json()["id"]
    # Stranger: IDOR-safe 404. Wrong company: 404.
    stranger = _auth(client, "stranger0836")
    assert (
        client.delete(
            f"/companies/{company_id}/visual-memories/{memory_id}",
            headers=stranger,
        ).status_code
        == 404
    )
    assert (
        client.delete(
            f"/companies/{company_id}x/visual-memories/{memory_id}",
            headers=headers,
        ).status_code
        == 404
    )
    # Owner deletes; row and image are gone; second delete 404s.
    r = client.delete(
        f"/companies/{company_id}/visual-memories/{memory_id}", headers=headers
    )
    assert r.status_code == 200, r.text
    assert (
        client.get(
            f"/companies/{company_id}/visual-memories", headers=headers
        ).json()
        == []
    )
    assert (
        client.get(
            f"/companies/{company_id}/visual-memories/{memory_id}/image",
            headers=headers,
        ).status_code
        == 404
    )
    assert (
        client.delete(
            f"/companies/{company_id}/visual-memories/{memory_id}",
            headers=headers,
        ).status_code
        == 404
    )
    # Archived company: frozen (409), unarchive restores delete.
    created = client.post(
        f"/companies/{company_id}/visual-memories", json=payload, headers=headers
    )
    memory_id = created.json()["id"]
    client.patch(
        f"/companies/{company_id}", json={"status": "archived"}, headers=headers
    )
    assert (
        client.delete(
            f"/companies/{company_id}/visual-memories/{memory_id}",
            headers=headers,
        ).status_code
        == 409
    )
    client.patch(
        f"/companies/{company_id}", json={"status": "active"}, headers=headers
    )
    assert (
        client.delete(
            f"/companies/{company_id}/visual-memories/{memory_id}",
            headers=headers,
        ).status_code
        == 200
    )


# --- 3. model id invisibles ------------------------------------------------


def test_provider_model_id_rejects_invisibles(client):
    headers = _auth(client)
    company_id = _company(client, headers)
    for bad in ("mock\u200b-1", "mock\u00a0-1", "\ufeffmock-1", "mock\u00ad-1", "mock\u200d-1"):
        r = client.post(
            f"/employees?company_id={company_id}",
            json={"name": "E", "role": "dev", "provider_model_id": bad},
            headers=headers,
        )
        assert r.status_code == 422, (repr(bad), r.text)
    r = client.post(
        f"/employees?company_id={company_id}",
        json={"name": "E", "role": "dev", "provider_model_id": "mock-1"},
        headers=headers,
    )
    assert r.status_code == 201, r.text


# --- 4. display-name BOM / soft hyphen -------------------------------------


def test_display_name_rejects_bom_and_soft_hyphen_keeps_legit(client):
    headers = _auth(client)
    for bad in ("\ufeffAcme", "Ac\u00adme"):
        r = client.post("/companies", json={"name": bad}, headers=headers)
        assert r.status_code == 422, (repr(bad), r.text)
    for good in ("شركة النور", "Team 👨\u200d👩\u200d👧", "می\u200cخواهم", "Café"):
        r = client.post("/companies", json={"name": good}, headers=headers)
        assert r.status_code == 201, (good, r.text)
        assert r.json()["name"] == good


# --- 5. provider error gate + probe status ---------------------------------


def test_provider_error_blocks_and_probe_records_status(client, monkeypatch):
    headers = _auth(client)
    company_id = _company(client, headers)
    provider_id = client.post(
        "/providers",
        json={"name": "Mock", "base_url": "https://api.example.com/v1"},
        headers=headers,
    ).json()["id"]
    employee_id = client.post(
        f"/employees?company_id={company_id}",
        json={
            "name": "Alice",
            "role": "dev",
            "provider_connection_id": provider_id,
            "provider_model_id": "mock-1",
        },
        headers=headers,
    ).json()["id"]

    def run_task():
        task_id = client.post(
            f"/tasks?company_id={company_id}",
            json={"title": "T", "prompt": "hi", "employee_id": employee_id},
            headers=headers,
        ).json()["id"]
        return client.post(
            f"/tasks/{task_id}/run?company_id={company_id}", headers=headers
        ).json()

    # Error state: gate fails the task before any provider call,
    # with the recovery named.
    client.patch(
        f"/providers/{provider_id}", json={"status": "error"}, headers=headers
    )
    result = run_task()
    assert result["status"] == "failed"
    assert "error state" in (result.get("error") or "")

    # Probe success records "active" (was: untested forever).
    from app.adapters.openai import OpenAIAdapter

    class _Model:
        id = "mock-1"
        display_name = "Mock"
        provider_model_id = "mock-1"
        capabilities = {}

    async def fake_probe(self, secret_value):
        return [_Model()]

    monkeypatch.setattr(OpenAIAdapter, "probe_models", fake_probe)
    r = client.post(f"/providers/{provider_id}/probe", headers=headers)
    assert r.status_code == 200, r.text
    status = client.get(f"/providers/{provider_id}", headers=headers).json()[
        "status"
    ]
    assert status == "active"

    # Probe failure records "error"; a manually disabled provider
    # stays disabled through a probe.
    async def failing_probe(self, secret_value):
        raise RuntimeError("boom")

    monkeypatch.setattr(OpenAIAdapter, "probe_models", failing_probe)
    r = client.post(f"/providers/{provider_id}/probe", headers=headers)
    assert r.status_code >= 400
    status = client.get(f"/providers/{provider_id}", headers=headers).json()[
        "status"
    ]
    assert status == "error"
    client.patch(
        f"/providers/{provider_id}", json={"status": "disabled"}, headers=headers
    )
    monkeypatch.setattr(OpenAIAdapter, "probe_models", fake_probe)
    client.post(f"/providers/{provider_id}/probe", headers=headers)
    status = client.get(f"/providers/{provider_id}", headers=headers).json()[
        "status"
    ]
    assert status == "disabled"
