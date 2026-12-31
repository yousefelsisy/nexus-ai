"""Sweep 2026-12-31 07:54 backend regressions.

1. A restricted filesystem grant on /proc/self (or a full grant)
   could read /proc/<pid>/environ, leaking the server process
   environment; /sys and /dev (raw disks) were equally open.
2. MCP PATCH could switch http->stdio without a command (or blank
   a stdio command), storing a server that only failed at
   discover time; create had the same blank-command hole.
3. Visual memory accepted truncated images (8-byte PNG header,
   3-byte JPEG) on magic bytes alone, storing broken images.
4. Intervening in a draft/completed meeting then running it
   overwrote the transcript and lost the owner's turns.
5. Provider status inactive/disabled was accepted but never
   checked: tasks/chat/meetings kept spending through a
   "disabled" provider.
"""

import base64
import uuid

PNG_1X1 = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8Xw8AAwMCAO+ip1sAAAAASUVORK5CYII="
)


def _auth(client, tag="sweep0754"):
    email = f"{tag}-{uuid.uuid4().hex[:8]}@example.com"
    client.post("/auth/register", json={"email": email, "password": "password123"})
    login = client.post(
        "/auth/login", data={"username": email, "password": "password123"}
    )
    return {"Authorization": f"Bearer {login.json()['access_token']}"}


def _company_employee(client, headers):
    company_id = client.post(
        "/companies", json={"name": "Sweep Co"}, headers=headers
    ).json()["id"]
    employee_id = client.post(
        f"/employees?company_id={company_id}",
        json={"name": "Alice", "role": "dev"},
        headers=headers,
    ).json()["id"]
    return company_id, employee_id


# --- 1. /proc, /sys, /dev filesystem access ------------------------------


def test_proc_sys_dev_grants_refused_and_execute_blocked(client):
    headers = _auth(client)
    company_id, employee_id = _company_employee(client, headers)
    for path in ("/proc", "/proc/self", "/sys", "/dev", "/dev/null"):
        r = client.post(
            f"/tools/grants?company_id={company_id}",
            json={
                "employee_id": employee_id,
                "tool_name": "filesystem.read",
                "constraints": {"access": "restricted", "paths": [path]},
            },
            headers=headers,
        )
        assert r.status_code == 422, (path, r.text)
    # Even a full grant must not read process environ / raw devices.
    r = client.post(
        f"/tools/grants?company_id={company_id}",
        json={
            "employee_id": employee_id,
            "tool_name": "filesystem.read",
            "constraints": {"access": "full"},
        },
        headers=headers,
    )
    assert r.status_code == 201, r.text
    for path in ("/proc/self/environ", "/proc/self/cmdline", "/sys/kernel/hostname", "/dev/null"):
        r = client.post(
            f"/tools/execute?company_id={company_id}",
            json={
                "employee_id": employee_id,
                "tool_name": "filesystem.read",
                "args": {"path": path},
            },
            headers=headers,
        )
        assert r.status_code == 403, (path, r.text)


def test_sandbox_blocked_paths_include_proc_sys_dev():
    from app.tools.sandbox import _blocked_paths

    dirs = _blocked_paths()["dirs"]
    for path in ("/proc", "/sys", "/dev"):
        assert path in dirs


# --- 2. MCP stdio command required on create and patch -------------------


def test_mcp_patch_stdio_requires_command(client):
    headers = _auth(client)  # first user = instance admin
    company_id, _ = _company_employee(client, headers)
    created = client.post(
        f"/tools/mcp-servers?company_id={company_id}",
        json={"name": "m1", "transport": "http", "url": "https://example.com/mcp"},
        headers=headers,
    )
    assert created.status_code == 201, created.text
    server_id = created.json()["id"]
    r = client.patch(
        f"/tools/mcp-servers/{server_id}?company_id={company_id}",
        json={"transport": "stdio"},
        headers=headers,
    )
    assert r.status_code == 422, r.text
    r = client.patch(
        f"/tools/mcp-servers/{server_id}?company_id={company_id}",
        json={"transport": "stdio", "command": "echo"},
        headers=headers,
    )
    assert r.status_code == 200, r.text
    for blank in ("", "   "):
        r = client.patch(
            f"/tools/mcp-servers/{server_id}?company_id={company_id}",
            json={"command": blank},
            headers=headers,
        )
        assert r.status_code == 422, (blank, r.text)
    r = client.post(
        f"/tools/mcp-servers?company_id={company_id}",
        json={"name": "m2", "transport": "stdio", "command": "   "},
        headers=headers,
    )
    assert r.status_code == 422, r.text


# --- 3. Visual memory structural validation ------------------------------


def test_visual_memory_truncated_images_refused(client):
    headers = _auth(client)
    company_id, _ = _company_employee(client, headers)
    truncated = [
        b"\x89PNG\r\n\x1a\n",
        b"\x89PNG\r\n\x1a\nGARBAGEGARBAGE",
        PNG_1X1[:-12],  # valid PNG minus IEND
        b"\xff\xd8\xff",
        b"GIF89a",
        b"RIFF\x04\x00\x00\x00WEBP",
    ]
    for data in truncated:
        r = client.post(
            f"/companies/{company_id}/visual-memories",
            json={
                "caption": "x",
                "content_base64": base64.b64encode(data).decode(),
            },
            headers=headers,
        )
        assert r.status_code == 422, (data[:12], r.text)
    r = client.post(
        f"/companies/{company_id}/visual-memories",
        json={
            "caption": "ok",
            "content_base64": base64.b64encode(PNG_1X1).decode(),
        },
        headers=headers,
    )
    assert r.status_code == 201, r.text


# --- 4. Meeting intervention preserved across run ------------------------


def test_meeting_intervention_survives_run_and_rerun(client):
    headers = _auth(client)
    company_id, employee_id = _company_employee(client, headers)
    meeting = client.post(
        f"/companies/{company_id}/meetings",
        json={"title": "Sync", "agenda": "plan", "participant_ids": [employee_id]},
        headers=headers,
    ).json()
    r = client.post(
        f"/companies/{company_id}/meetings/{meeting['id']}/intervene",
        json={"message": "OWNER-NOTE-XYZ"},
        headers=headers,
    )
    assert r.status_code == 200, r.text
    for _ in range(2):  # run, then sequential rerun
        r = client.post(
            f"/companies/{company_id}/meetings/{meeting['id']}/run",
            json={},
            headers=headers,
        )
        assert r.status_code == 200, r.text
        user_turns = [
            t for t in r.json()["transcript"] if t.get("kind") == "user"
        ]
        assert len(user_turns) == 1, r.json()["transcript"]
        assert "OWNER-NOTE-XYZ" in user_turns[0]["content"]


# --- 5. Disabled/inactive provider does not execute ----------------------


def test_disabled_provider_task_fails_at_gate(client):
    headers = _auth(client)
    company_id = client.post(
        "/companies", json={"name": "Sweep Co"}, headers=headers
    ).json()["id"]
    provider_id = client.post(
        "/providers",
        json={"name": "P", "base_url": "https://example.com/v1", "secret": "k"},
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
    for status_value in ("disabled", "inactive"):
        r = client.patch(
            f"/providers/{provider_id}",
            json={"status": status_value},
            headers=headers,
        )
        assert r.status_code == 200, r.text
        task = client.post(
            f"/tasks?company_id={company_id}",
            json={"title": "T", "prompt": "hi", "employee_id": employee_id},
            headers=headers,
        ).json()
        r = client.post(
            f"/tasks/{task['id']}/run?company_id={company_id}",
            json={},
            headers=headers,
        )
        assert r.status_code == 200, r.text
        assert r.json()["status"] == "failed", r.text
        assert "disabled" in (r.json().get("error") or ""), r.text
    # Chat falls back to the no-provider apology, no provider call.
    thread = client.get(
        f"/chat/threads/{employee_id}?company_id={company_id}", headers=headers
    ).json()
    r = client.post(
        f"/chat/threads/{thread['id']}/messages?company_id={company_id}",
        json={"content": "hi"},
        headers=headers,
    )
    assert r.status_code == 200, r.text
    assert "no provider is connected" in r.json()["content"], r.text
