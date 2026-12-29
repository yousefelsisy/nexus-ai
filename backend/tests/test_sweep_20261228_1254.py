"""Regression: concurrent office layout saves with the same version.

Found live 2026-12-28 12:54 sweep: 3 of 8 parallel PUT /office/{id} with the
same version returned 200 (read-check-then-write race), silently overwriting
each other despite the optimistic-lock contract. Exactly one may succeed.
"""

import asyncio

import httpx

from app.main import app


def test_concurrent_layout_put_same_version_exactly_one_wins(client):
    client.post("/auth/register", json={"email": "race@example.com", "password": "password123"})
    login = client.post("/auth/login", data={"username": "race@example.com", "password": "password123"})
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
    cid = client.post("/companies", json={"name": "RaceCo"}, headers=headers).json()["id"]
    office = client.get(f"/office/{cid}", headers=headers).json()

    async def run():
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://127.0.0.1") as ac:
            async def put():
                r = await ac.put(
                    f"/office/{cid}",
                    json={"layout": office["layout"], "version": office["version"]},
                    headers=headers,
                )
                return r.status_code

            return await asyncio.gather(*(put() for _ in range(8)))

    codes = asyncio.run(run())
    assert codes.count(200) == 1, codes
    assert codes.count(409) == 7, codes
    after = client.get(f"/office/{cid}", headers=headers).json()
    assert after["version"] == office["version"] + 1
