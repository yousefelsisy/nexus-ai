"""Regressions from the 2026-12-29 14:54 real-use backend sweep.

1. Manager cycle race: two concurrent PATCHes (A's manager := B and
   B's manager := A) each passed the sequential cycle check against
   the pre-write state and both committed, persisting a manager
   cycle. Employee PATCHes are now serialized in-process so the
   second check re-reads the first write.
2. A UTF-8 BOM before SKILL.md frontmatter (Windows editors) silently
   dropped the skill name/description, importing it as generic
   "skill" and colliding with the next such import.
3. Provider /models probe returned duplicate model ids and ids longer
   than the 255-char employee model cap (unassignable), verbatim.
"""

import io
import asyncio
import time
import zipfile
import httpx

from app.main import app
from app.skills.service import parse_skill_md


def _setup(client):
    email = f"sweep1454_{time.time_ns()}@example.com"
    client.post("/auth/register", json={"email": email, "password": "password123"})
    login = client.post("/auth/login", data={"username": email, "password": "password123"})
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
    company_id = client.post(
        "/companies", json={"name": "Sweep 1454 Co"}, headers=headers
    ).json()["id"]
    return headers, company_id


def _employee(client, headers, company_id, name):
    resp = client.post(
        f"/employees?company_id={company_id}",
        json={"name": name, "role": "Dev"},
        headers=headers,
    )
    assert resp.status_code == 201, resp.text
    return resp.json()["id"]


def test_manager_cycle_sequential_still_rejected(client):
    headers, company_id = _setup(client)
    e1 = _employee(client, headers, company_id, "E1")
    e2 = _employee(client, headers, company_id, "E2")
    ok = client.patch(
        f"/employees/{e2}?company_id={company_id}",
        json={"manager_id": e1},
        headers=headers,
    )
    assert ok.status_code == 200
    cycle = client.patch(
        f"/employees/{e1}?company_id={company_id}",
        json={"manager_id": e2},
        headers=headers,
    )
    assert cycle.status_code == 422


def test_manager_cycle_concurrent_exactly_one_wins(client):
    headers, company_id = _setup(client)
    e1 = _employee(client, headers, company_id, "C1")
    e2 = _employee(client, headers, company_id, "C2")

    async def run():
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(
            transport=transport, base_url="http://127.0.0.1"
        ) as ac:
            return await asyncio.gather(
                ac.patch(
                    f"/employees/{e1}?company_id={company_id}",
                    json={"manager_id": e2},
                    headers=headers,
                ),
                ac.patch(
                    f"/employees/{e2}?company_id={company_id}",
                    json={"manager_id": e1},
                    headers=headers,
                ),
            )

    codes = sorted(r.status_code for r in asyncio.run(run()))
    assert codes == [200, 422], codes
    g1 = client.get(f"/employees/{e1}?company_id={company_id}", headers=headers).json()
    g2 = client.get(f"/employees/{e2}?company_id={company_id}", headers=headers).json()
    assert not (g1["manager_id"] == e2 and g2["manager_id"] == e1)


def test_parse_skill_md_bom_frontmatter():
    slug, display, desc, body = parse_skill_md(
        "﻿---\nname: bom-skill\ndescription: from windows\n---\nDo it.\n"
    )
    assert slug == "bom-skill"
    assert display == "bom-skill"
    assert desc == "from windows"
    assert body == "Do it."


def test_import_zip_bom_skill_keeps_name(client):
    headers, company_id = _setup(client)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr(
            "SKILL.md",
            "﻿---\nname: bom-zip-skill\ndescription: d\n---\nInstructions.\n",
        )
    resp = client.post(
        f"/skills/import-zip?company_id={company_id}",
        headers=headers,
        files={"file": ("s.zip", buf.getvalue(), "application/zip")},
    )
    assert resp.status_code == 201, resp.text
    assert resp.json()["name"] == "bom-zip-skill"


def test_probe_models_dedupes_and_drops_overlong_ids():
    import asyncio

    from app.adapters.openai import OpenAIAdapter, OpenAIConfig

    adapter = OpenAIAdapter(
        OpenAIConfig(base_url="http://127.0.0.1:9/v1")
    )

    class _Resp:
        content = b'{}'

        def raise_for_status(self):
            pass

        def json(self):
            return {
                "data": [
                    {"id": "dup"},
                    {"id": "dup"},
                    {"id": "m" * 5000},
                    {"id": "ok-model"},
                    {"id": 123},
                    {"id": ""},
                    "not-a-dict",
                ]
            }

    class _Client:
        async def get(self, path):
            return _Resp()

        async def aclose(self):
            pass

    async def fake_get_client(secret_value=None):
        return _Client()

    adapter.get_client = fake_get_client
    models = asyncio.run(adapter.probe_models("sk-test"))
    assert [m.id for m in models] == ["dup", "ok-model"]
